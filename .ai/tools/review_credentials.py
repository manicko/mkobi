"""On-demand GitHub App 6375994 review credential issuer (task 564).

One protected credential store for both normal local clients: the current-user
Windows DPAPI files ``%USERPROFILE%\\.mkobot\\review-app-key.dpapi`` and
``review-app.json`` (names and format only; contents are never printed, logged,
committed or copied).  The existing verified issuer is reused when present;
otherwise the owner runs one-time enrollment (``review_command.py enroll``),
which reads the App private key from standard input and stores it through the
current-user DPAPI platform API.  App JWTs are signed with the established
``python-jose`` RS256 library API; a fresh installation access token is minted
on demand for ``manicko/mkobi`` only, checked for App attribution, effective
scope, repository scope and expiry before use, and never cached on disk.
"""

from __future__ import annotations

import base64
import binascii
import ctypes
import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from jose import jwt
from review_gh import (
    APP_ID,
    REPO_FULL_NAME,
    InvalidCredentialError,
    MissingInputError,
    ProtocolError,
    ReviewCommandError,
)

STORE_DIR_NAME = ".mkobot"
APP_KEY_FILENAME = "review-app-key.dpapi"
APP_METADATA_FILENAME = "review-app.json"
ENROLLED_STORE_LABEL = "windows-dpapi-current-user"
TOKEN_MIN_LIFETIME = timedelta(seconds=60)
JWT_IAT_SKEW = timedelta(seconds=60)
JWT_LIFETIME = timedelta(seconds=480)
REQUESTED_PERMISSIONS: dict[str, str] = {
    "checks": "write",
    "contents": "read",
    "pull_requests": "read",
}
REQUIRED_EFFECTIVE_PERMISSIONS: dict[str, str] = {
    "checks": "write",
    "contents": "read",
    "pull_requests": "read",
}
_ALLOWED_READ_SCOPES = frozenset({"read", "none"})


class CredentialStoreError(ReviewCommandError):
    """The protected credential store or an issued credential is unusable."""


class WrongAppError(CredentialStoreError):
    """The credential is not attributed to GitHub App 6375994."""


class ScopeRefusedError(CredentialStoreError):
    """An issued token does not carry the exact required effective scope."""


class RepoScopeError(CredentialStoreError):
    """The issuer or installation exposes repositories other than manicko/mkobi."""


class EnrollmentError(CredentialStoreError):
    """One-time owner enrollment input is invalid."""


class EnrollmentRefusedError(EnrollmentError):
    """An App 6375994 signing credential is already enrolled."""


class DpapiUnavailableError(CredentialStoreError):
    """Windows current-user DPAPI is unavailable or failed."""


class SecretString:
    """A secret value whose repr and string form never reveal the content."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError("a secret value must be a non-empty string")
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "SecretString(<redacted>)"

    def __str__(self) -> str:
        return "SecretString(<redacted>)"


class SecretProtector(Protocol):
    def protect(self, plaintext: str) -> bytes: ...

    def unprotect(self, blob: bytes) -> str: ...


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


class WindowsDpapiProtector:
    """Current-user Windows DPAPI (CryptProtectData/CryptUnprotectData)."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise DpapiUnavailableError(
                "the current-user Windows DPAPI store is available only on Windows"
            )

    def _crypt32(self) -> ctypes.cdll.LibraryLoader:
        if os.name != "nt":
            raise DpapiUnavailableError(
                "the current-user Windows DPAPI store is available only on Windows"
            )
        return ctypes.windll.crypt32  # type: ignore[attr-defined]

    @staticmethod
    def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
        buffer = ctypes.create_string_buffer(data, max(len(data), 1))
        return _DataBlob(
            len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))
        ), buffer

    def protect(self, plaintext: str) -> bytes:
        data = plaintext.encode("utf-16-le")
        in_blob, _buffer = self._blob(data)
        out_blob = _DataBlob()
        crypt32 = self._crypt32()
        if not crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            raise DpapiUnavailableError("Windows current-user DPAPI protection failed")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]

    def unprotect(self, blob: bytes) -> str:
        if not blob:
            raise DpapiUnavailableError("the protected DPAPI blob is empty")
        in_blob, _buffer = self._blob(blob)
        out_blob = _DataBlob()
        crypt32 = self._crypt32()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            raise DpapiUnavailableError("Windows current-user DPAPI decryption failed")
        try:
            raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]
        try:
            return raw.decode("utf-16-le")
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="strict")


def default_store_root() -> Path:
    """Return the one current-user store shared by both normal clients."""
    profile = os.environ.get("USERPROFILE")
    base = Path(profile) if profile else Path.home()
    return base / STORE_DIR_NAME


@dataclass(frozen=True)
class AppSigningCredential:
    """One loaded App 6375994 signing credential (never printed)."""

    app_id: int
    private_key_pem: SecretString
    source: str


@dataclass(frozen=True)
class IssuedToken:
    """One fresh repository-scoped installation token (never printed)."""

    token: SecretString
    expires_at: datetime
    permissions: Mapping[str, str]
    repositories: tuple[str, ...]
    installation_id: int
    app_id: int


class SecureCredentialStore:
    """The protected current-user credential store for App 6375994."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        protector: SecretProtector | None = None,
    ) -> None:
        self._root = Path(root) if root is not None else default_store_root()
        self._protector = protector

    @property
    def root(self) -> Path:
        return self._root

    @property
    def key_path(self) -> Path:
        return self._root / APP_KEY_FILENAME

    @property
    def metadata_path(self) -> Path:
        return self._root / APP_METADATA_FILENAME

    def _protector_instance(self) -> SecretProtector:
        if self._protector is None:
            self._protector = WindowsDpapiProtector()
        return self._protector

    def load(self) -> AppSigningCredential:
        """Reuse the existing enrolled issuer or refuse with the missing input."""
        key_path = self.key_path
        metadata_path = self.metadata_path
        key_exists = key_path.is_file()
        metadata_exists = metadata_path.is_file()
        if not key_exists:
            if metadata_exists:
                raise MissingInputError(
                    f"the enrolled App metadata exists at {metadata_path} but the "
                    f"signing key {key_path.name} is missing; the owner must re-enroll "
                    f"the GitHub App {APP_ID} signing credential"
                )
            raise MissingInputError(
                f"no verified GitHub App {APP_ID} signing credential is enrolled "
                f"under {self._root}; the owner must run the one-time enrollment "
                "(review_command.py enroll)"
            )
        if not metadata_exists:
            raise CredentialStoreError(
                f"the enrolled App metadata is missing at {metadata_path}; "
                "no credential is used"
            )
        metadata = self._read_metadata(metadata_path)
        app_id = metadata.get("app_id")
        if not _is_app_id(app_id):
            raise WrongAppError(
                f"the enrolled signing credential names App {app_id!r}, not the "
                f"required GitHub App {APP_ID}; no credential is used"
            )
        plaintext = self._unprotect(key_path.read_bytes())
        pem = plaintext.rstrip("\x00")
        if not pem.strip():
            raise CredentialStoreError(
                "the enrolled signing key did not decrypt to a key; no credential is used"
            )
        self._require_private_key(pem, CredentialStoreError)
        return AppSigningCredential(
            app_id=APP_ID,
            private_key_pem=SecretString(pem),
            source=ENROLLED_STORE_LABEL,
        )

    def enroll(self, private_key_pem: str) -> Path:
        """One-time owner enrollment of the App signing key from standard input."""
        pem = (private_key_pem or "").rstrip("\x00")
        if not pem.strip():
            raise EnrollmentError(
                "the enrollment input is empty; supply the GitHub App private key "
                "PEM on standard input"
            )
        self._require_private_key(pem, EnrollmentError)
        if self.metadata_path.is_file():
            metadata = self._read_metadata(self.metadata_path)
            app_id = metadata.get("app_id")
            if not _is_app_id(app_id):
                raise WrongAppError(
                    f"the existing App metadata names App {app_id!r}, not the "
                    f"required GitHub App {APP_ID}; enrollment refused"
                )
            if self.key_path.is_file():
                raise EnrollmentRefusedError(
                    f"a GitHub App {APP_ID} signing credential is already enrolled "
                    f"under {self._root}; reuse it, enrollment is one-time"
                )
        blob = self._protector_instance().protect(pem)
        self._root.mkdir(parents=True, exist_ok=True)
        self._write_atomic(self.key_path, (blob.hex() + "\n").encode("utf-8"))
        metadata = {
            "app_id": APP_ID,
            "key_file": APP_KEY_FILENAME,
            "store": ENROLLED_STORE_LABEL,
        }
        self._write_atomic(
            self.metadata_path,
            (json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        return self.metadata_path

    @staticmethod
    def _write_atomic(path: Path, data: bytes) -> None:
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_bytes(data)
        try:
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _read_metadata(path: Path) -> dict[str, object]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CredentialStoreError(
                f"the enrolled App metadata at {path} is unreadable; no credential is used"
            ) from exc
        if not isinstance(data, dict):
            raise CredentialStoreError(
                f"the enrolled App metadata at {path} is not an object; no credential is used"
            )
        return data

    def _unprotect(self, raw: bytes) -> str:
        protector = self._protector_instance()
        candidates: list[bytes] = []
        text = raw.decode("utf-8", errors="ignore").strip()
        compact = "".join(text.split())
        if compact:
            try:
                candidates.append(bytes.fromhex(compact))
            except ValueError:
                pass
            try:
                candidates.append(base64.b64decode(compact, validate=True))
            except (binascii.Error, ValueError):
                pass
        candidates.append(raw)
        last_error: Exception | None = None
        seen: set[bytes] = set()
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                return protector.unprotect(candidate)
            except Exception as exc:  # noqa: BLE001 - each convention is tried
                last_error = exc
        raise CredentialStoreError(
            "the enrolled signing key could not be decrypted with the current-user "
            "Windows store; no credential is used"
        ) from last_error

    @staticmethod
    def _require_private_key(pem: str, error_type: type[CredentialStoreError]) -> None:
        try:
            jwt.encode(
                {"iss": str(APP_ID), "iat": 0, "exp": 60},
                pem,
                algorithm="RS256",
            )
        except Exception as exc:  # noqa: BLE001 - library error wording is not echoed
            raise error_type(
                "the signing key is not a valid RSA private key PEM; "
                "nothing was used or stored"
            ) from exc


class AppIssuer:
    """Mint one fresh, scoped App 6375994 installation token per operation."""

    def __init__(
        self,
        store: SecureCredentialStore,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        now = self._clock()
        return now if now.tzinfo is not None else now.replace(tzinfo=UTC)

    def _sign_app_jwt(self, credential: AppSigningCredential, now: datetime) -> str:
        claims = {
            "iat": int((now - JWT_IAT_SKEW).timestamp()),
            "exp": int((now + JWT_LIFETIME).timestamp()),
            "iss": str(APP_ID),
        }
        try:
            return jwt.encode(
                claims, credential.private_key_pem.reveal(), algorithm="RS256"
            )
        except Exception as exc:  # noqa: BLE001 - key error wording is not echoed
            raise CredentialStoreError(
                "the enrolled GitHub App signing key could not sign the App JWT; "
                "run one-time enrollment with a valid profile key"
            ) from exc

    def acquire(self, github: object) -> IssuedToken:
        """Verify App attribution, mint a fresh token and verify its scope."""
        credential = self._store.load()
        if credential.app_id != APP_ID:
            raise WrongAppError(
                f"the enrollment is not attributed to GitHub App {APP_ID}"
            )
        now = self._now()
        jwt_token = self._sign_app_jwt(credential, now)
        try:
            app = github.get_authenticated_app(jwt_token)  # type: ignore[attr-defined]
            _verify_app(app)
            installation = github.get_repository_installation(jwt_token)  # type: ignore[attr-defined]
            installation_id = _verify_installation(installation)
            minted = github.mint_installation_token(jwt_token, installation_id)  # type: ignore[attr-defined]
            return _verify_minted(minted, installation_id, now)
        finally:
            jwt_token = ""


def _is_app_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == APP_ID


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _verify_app(app: Mapping[str, object]) -> None:
    app_id = app.get("id")
    if not _is_app_id(app_id):
        raise WrongAppError(
            f"the signing credential belongs to App {app_id!r}, not the required "
            f"GitHub App {APP_ID}; no token is minted"
        )


def _verify_installation(installation: Mapping[str, object]) -> int:
    app_id = installation.get("app_id")
    if not _is_app_id(app_id):
        raise WrongAppError(
            f"the repository installation belongs to App {app_id!r}, not the "
            f"required GitHub App {APP_ID}; no token is minted"
        )
    installation_id = installation.get("id")
    if not _positive_int(installation_id):
        raise ProtocolError("the repository installation response has no valid id")
    assert isinstance(installation_id, int)
    return installation_id


def _parse_expiry(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise InvalidCredentialError(
            "the installation token response carried no valid expiry"
        )
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidCredentialError(
            "the installation token response carried an invalid expiry"
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _verify_minted(
    minted: Mapping[str, object], installation_id: int, now: datetime
) -> IssuedToken:
    raw_token = minted.get("token")
    if not isinstance(raw_token, str) or not raw_token.strip():
        raise CredentialStoreError("the installation token response carried no token")
    expires_at = _parse_expiry(minted.get("expires_at"))
    if expires_at <= now + TOKEN_MIN_LIFETIME:
        raise InvalidCredentialError(
            "the freshly issued installation token is expired or too short-lived; "
            "refusing to use it"
        )
    permissions = _verify_effective_scope(minted.get("permissions"))
    repositories = _verify_repository_scope(minted)
    return IssuedToken(
        token=SecretString(raw_token),
        expires_at=expires_at,
        permissions=permissions,
        repositories=repositories,
        installation_id=installation_id,
        app_id=APP_ID,
    )


def _verify_effective_scope(raw: object) -> dict[str, str]:
    if not isinstance(raw, Mapping) or not raw:
        raise ScopeRefusedError(
            "the installation token response carried no effective permission set"
        )
    permissions: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ScopeRefusedError(
                "the installation token permission set is malformed"
            )
        permissions[key] = value
    if permissions.get("checks") != "write":
        raise ScopeRefusedError(
            "the issued token lacks the required checks: write scope "
            f"(effective: checks:{permissions.get('checks', 'absent')})"
        )
    for key, value in permissions.items():
        if key == "checks":
            continue
        if value not in _ALLOWED_READ_SCOPES:
            raise ScopeRefusedError(
                f"the issued token carries {key}:{value}; only checks: write is "
                "allowed and every other scope must be read or none"
            )
    for key, required in REQUIRED_EFFECTIVE_PERMISSIONS.items():
        if permissions.get(key) != required:
            raise ScopeRefusedError(
                f"the issued token lacks the required {key}: {required} scope "
                f"(effective: {key}:{permissions.get(key, 'absent')})"
            )
    return permissions


def _verify_repository_scope(minted: Mapping[str, object]) -> tuple[str, ...]:
    selection = minted.get("repository_selection")
    if selection != "selected":
        raise RepoScopeError(
            "the issued token is not scoped to selected repositories "
            f"(repository_selection {selection!r})"
        )
    raw_repositories = minted.get("repositories")
    if not isinstance(raw_repositories, list) or not raw_repositories:
        raise RepoScopeError("the issued token did not name its selected repository")
    names: list[str] = []
    for item in raw_repositories:
        if not isinstance(item, Mapping):
            raise RepoScopeError("the issued token repository entry is malformed")
        full_name = item.get("full_name")
        if not isinstance(full_name, str):
            raise RepoScopeError("the issued token repository entry has no full_name")
        names.append(full_name)
    if tuple(names) != (REPO_FULL_NAME,):
        raise RepoScopeError(
            f"the issued token is scoped to {names!r}, not only "
            f"{REPO_FULL_NAME!r} (manicko/mkobi)"
        )
    return tuple(names)


def verify_installation_repositories(data: Mapping[str, object]) -> tuple[str, ...]:
    """Prove the installed token opens only the approved repository."""
    repositories = data.get("repositories")
    total = data.get("total_count")
    if not isinstance(repositories, list) or not repositories:
        raise RepoScopeError("the installation token exposes no repository")
    if (
        not isinstance(total, int)
        or isinstance(total, bool)
        or total != len(repositories)
    ):
        raise RepoScopeError(
            "the installation repository list is incomplete or inconsistent"
        )
    names: list[str] = []
    for item in repositories:
        if not isinstance(item, Mapping):
            raise RepoScopeError("the installation repository entry is malformed")
        full_name = item.get("full_name")
        if not isinstance(full_name, str):
            raise RepoScopeError("the installation repository entry has no full_name")
        names.append(full_name)
    if tuple(names) != (REPO_FULL_NAME,):
        raise RepoScopeError(
            f"the installation token exposes {names!r}, not only "
            f"{REPO_FULL_NAME!r} (manicko/mkobi)"
        )
    return tuple(names)


def verify_token_fresh(issued: IssuedToken, now: datetime) -> None:
    """Refuse an already expired or nearly expired operation token."""
    if issued.expires_at <= now + TOKEN_MIN_LIFETIME:
        raise InvalidCredentialError(
            "the operation's installation token is expired or too short-lived; "
            "refusing to continue"
        )
