"""Focused offline controls for the on-demand review credential issuer (task 564).

The trusted review command mints a fresh GitHub App ``6375994`` installation token
on demand from one current-user Windows DPAPI credential store shared by the
normal Codex Desktop and OpenCode sessions.  These tests use fake credentials,
a fake DPAPI protector and a mocked GitHub transport, so no network, GitHub App
signing key, real token or operator ``.mkobot`` file is read, decrypted, printed
or stored.  The ``WindowsDpapiProtector`` test runs only on Windows and uses a
throwaway fake PEM in ``tmp_path``; it never touches the operator store.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import sys
import types
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import rsa

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"

NOW = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
FAKE_TOKEN = "ghs_fake_installation_token_564_never_real"
LEGACY_TOKEN_FILE = "review-token.dpapi"
INSTALLATION_ID = 4242


def _load(name: str, filename: str) -> types.ModuleType:
    """Load one tracked ``.ai/tools`` module the way its neighbours are loaded."""
    if name in sys.modules:
        return sys.modules[name]
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    path = _TOOLS / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


review_gh = _load("review_gh", "review_gh.py")
review_credentials = _load("review_credentials", "review_credentials.py")

pytestmark = pytest.mark.skipif(
    not (_TOOLS / "review_credentials.py").is_file(),
    reason="review_credentials.py is delivered by task 564",
)


@pytest.fixture(scope="module")
def fake_pem() -> str:
    """Return throwaway RSA private-key PEM used only to exercise the signer."""
    _, private = rsa.newkeys(1024)
    return private.save_pkcs1().decode("ascii")


class FakeProtector:
    """Reversible fake protector standing in for Windows DPAPI in offline tests."""

    def __init__(self) -> None:
        self.protected_values: list[str] = []
        self.unprotected_blobs: list[bytes] = []

    def protect(self, plaintext: str) -> bytes:
        self.protected_values.append(plaintext)
        return b"FAKEDPAPI1:" + plaintext.encode("utf-8")

    def unprotect(self, blob: bytes) -> str:
        self.unprotected_blobs.append(blob)
        prefix = b"FAKEDPAPI1:"
        if not blob.startswith(prefix):
            raise ValueError("not a fake-protected blob")
        return blob[len(prefix) :].decode("utf-8")


@dataclass(frozen=True)
class ApiCall:
    method: str
    path: str
    payload: Mapping[str, object] | None
    token: str
    scheme: object = None


class FakeTransport:
    """Scripted GitHub transport recording every allowlisted request."""

    def __init__(self, resolver: Any) -> None:
        self._resolver = resolver
        self.calls: list[ApiCall] = []

    def run(self, request: Any, token: str) -> Any:
        self.calls.append(
            ApiCall(
                request.method,
                request.path,
                request.payload,
                token,
                getattr(request, "auth", None),
            )
        )
        response = self._resolver(request, token)
        if isinstance(response, BaseException):
            raise response
        if response is None:
            raise AssertionError(f"unexpected request {request.method} {request.path}")
        return review_gh.ChildResult(0, json.dumps(response), "")

    def assert_clean(self) -> None:
        return None

    def close(self) -> None:
        return None


def install_store(root: Path, fake_pem: str, protector: FakeProtector) -> Any:
    """Create a store with one enrolled fake credential under ``root``."""
    store = review_credentials.SecureCredentialStore(root, protector=protector)
    store.enroll(fake_pem)
    return store


def app_response(app_id: object = review_gh.APP_ID) -> dict[str, object]:
    return {"id": app_id, "slug": "mkobot-review"}


def installation_response(
    app_id: object = review_gh.APP_ID,
    installation_id: object = INSTALLATION_ID,
) -> dict[str, object]:
    return {
        "id": installation_id,
        "app_id": app_id,
        "repository_selection": "selected",
    }


def token_response(
    *,
    token: object = FAKE_TOKEN,
    expires_at: object = (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    permissions: Mapping[str, object] | None = None,
    repositories: object = None,
    repository_selection: object = "selected",
) -> dict[str, object]:
    response: dict[str, object] = {
        "token": token,
        "expires_at": expires_at,
        "permissions": dict(
            permissions
            if permissions is not None
            else {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
                "metadata": "read",
            }
        ),
        "repository_selection": repository_selection,
    }
    if repositories is None:
        response["repositories"] = [
            {"full_name": review_gh.REPO_FULL_NAME, "id": 99},
        ]
    else:
        response["repositories"] = repositories
    return response


def issuer_transport(
    *,
    app: object = None,
    installation: object = None,
    minted: object = None,
) -> FakeTransport:
    responses = {
        ("GET", "app"): app if app is not None else app_response(),
        ("GET", f"repos/{review_gh.REPO_FULL_NAME}/installation"): (
            installation if installation is not None else installation_response()
        ),
        ("POST", f"app/installations/{INSTALLATION_ID}/access_tokens"): (
            minted if minted is not None else token_response()
        ),
    }

    def resolver(request: Any, token: str) -> Any:
        return responses.get((request.method, request.path))

    return FakeTransport(resolver)


class TestIssuerPositiveControls:
    def test_existing_store_mints_one_scoped_token_and_verifies_app(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        protector = FakeProtector()
        store = install_store(tmp_path / "store", fake_pem, protector)
        transport = issuer_transport()
        issuer = review_credentials.AppIssuer(store, clock=lambda: NOW)
        github = review_gh.ReviewGitHub(transport)

        issued = issuer.acquire(github)

        assert issued.app_id == review_gh.APP_ID == 6375994
        assert issued.installation_id == INSTALLATION_ID
        assert issued.token.reveal() == FAKE_TOKEN
        assert issued.expires_at == NOW + timedelta(hours=1)
        assert issued.repositories == (review_gh.REPO_FULL_NAME,)
        assert issued.permissions["checks"] == "write"
        assert issued.permissions["contents"] == "read"
        assert issued.permissions["pull_requests"] == "read"
        assert [call.method for call in transport.calls] == ["GET", "GET", "POST"]
        assert [call.path for call in transport.calls] == [
            "app",
            f"repos/{review_gh.REPO_FULL_NAME}/installation",
            f"app/installations/{INSTALLATION_ID}/access_tokens",
        ]
        # The App JWT is issued for App 6375994 and stays within GitHub's 10-minute cap.
        jwt_token = transport.calls[0].token
        assert jwt_token != FAKE_TOKEN
        assert jwt_token.count(".") == 2
        claims = _jwt_claims(jwt_token)
        assert claims["iss"] == "6375994"
        assert 0 < int(claims["exp"]) - int(claims["iat"]) <= 600
        # The installation token is never requested for any repository or endpoint other
        # than manicko/mkobi, and requests no contents or administration write.
        payload = transport.calls[2].payload
        assert payload == {
            "repositories": ["mkobi"],
            "permissions": {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
            },
        }
        # The App JWT never appears in the issued credential and is not retained.
        assert FAKE_TOKEN in issued.token.reveal()
        assert jwt_token not in repr(issued)
        assert jwt_token not in str(issued)

    def test_app_jwt_requests_use_bearer_and_installation_reads_use_the_token(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        responses: dict[tuple[str, str], object] = {
            ("GET", "app"): app_response(),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/installation"): (
                installation_response()
            ),
            ("POST", f"app/installations/{INSTALLATION_ID}/access_tokens"): (
                token_response()
            ),
            ("GET", "installation/repositories"): {
                "total_count": 1,
                "repositories": [{"full_name": review_gh.REPO_FULL_NAME, "id": 99}],
            },
        }
        transport = FakeTransport(
            lambda request, token: responses.get((request.method, request.path))
        )
        github = review_gh.ReviewGitHub(transport)
        issued = review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(github)
        repositories = github.installation_repositories(issued.token.reveal())
        assert review_credentials.verify_installation_repositories(repositories) == (
            review_gh.REPO_FULL_NAME,
        )
        calls = transport.calls
        bearer = review_gh.AuthScheme.BEARER
        token = review_gh.AuthScheme.TOKEN
        assert [(call.method, call.path, call.scheme) for call in calls] == [
            ("GET", "app", bearer),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/installation", bearer),
            ("POST", f"app/installations/{INSTALLATION_ID}/access_tokens", bearer),
            ("GET", "installation/repositories", token),
        ]
        jwt_token = calls[0].token
        assert jwt_token.count(".") == 2
        assert jwt_token != FAKE_TOKEN
        assert all(call.token == jwt_token for call in calls[:3])
        assert calls[3].token == issued.token.reveal() == FAKE_TOKEN
        assert calls[3].token != jwt_token

    def test_secret_token_redacts_repr_and_str(self) -> None:
        token = review_credentials.SecretString(FAKE_TOKEN)
        assert FAKE_TOKEN not in repr(token)
        assert FAKE_TOKEN not in str(token)
        assert token.reveal() == FAKE_TOKEN
        issued = review_credentials.IssuedToken(
            token=token,
            expires_at=NOW + timedelta(hours=1),
            permissions={"checks": "write"},
            repositories=(review_gh.REPO_FULL_NAME,),
            installation_id=INSTALLATION_ID,
            app_id=review_gh.APP_ID,
        )
        assert FAKE_TOKEN not in repr(issued)
        assert FAKE_TOKEN not in str(issued)


class TestCredentialNegativeControls:
    def test_missing_store_refuses_before_any_request(self, tmp_path: Path) -> None:
        store = review_credentials.SecureCredentialStore(
            tmp_path / "empty", protector=FakeProtector()
        )
        transport = issuer_transport()
        issuer = review_credentials.AppIssuer(store, clock=lambda: NOW)
        with pytest.raises(review_credentials.MissingInputError) as caught:
            issuer.acquire(review_gh.ReviewGitHub(transport))
        assert "no verified GitHub App 6375994 signing credential" in str(caught.value)
        assert transport.calls == []

    def test_legacy_token_file_is_not_a_credential_fallback(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "store"
        root.mkdir()
        (root / LEGACY_TOKEN_FILE).write_text("not-a-credential", encoding="utf-8")
        store = review_credentials.SecureCredentialStore(
            root, protector=FakeProtector()
        )
        transport = issuer_transport()
        with pytest.raises(review_credentials.MissingInputError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert transport.calls == []

    def test_wrong_enrolled_app_refuses_without_decrypting_the_key(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "store"
        root.mkdir()
        (root / "review-app.json").write_text(
            json.dumps({"app_id": 123456}), encoding="utf-8"
        )
        (root / "review-app-key.dpapi").write_text("not-used", encoding="utf-8")
        protector = FakeProtector()
        store = review_credentials.SecureCredentialStore(root, protector=protector)
        transport = issuer_transport()
        with pytest.raises(review_credentials.WrongAppError) as caught:
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert "6375994" in str(caught.value)
        assert protector.unprotected_blobs == []
        assert transport.calls == []

    def test_invalid_signing_key_refuses_before_any_request(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "store"
        root.mkdir()
        protector = FakeProtector()
        (root / "review-app.json").write_text(
            json.dumps({"app_id": 6375994}), encoding="utf-8"
        )
        (root / "review-app-key.dpapi").write_text(
            protector.protect("this-is-not-a-private-key").hex(), encoding="utf-8"
        )
        store = review_credentials.SecureCredentialStore(root, protector=protector)
        transport = issuer_transport()
        with pytest.raises(review_credentials.CredentialStoreError) as caught:
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert "this-is-not-a-private-key" not in str(caught.value)
        assert transport.calls == []

    def test_wrong_authenticated_app_refuses_before_token_mint(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(app=app_response(999))
        with pytest.raises(review_credentials.WrongAppError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert [(c.method, c.path) for c in transport.calls] == [("GET", "app")]

    def test_wrong_installation_app_refuses_before_token_mint(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(installation=installation_response(app_id=999))
        with pytest.raises(review_credentials.WrongAppError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert not any(c.method == "POST" for c in transport.calls)

    def test_rejected_app_jwt_issues_no_token_and_no_fallback(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        refusal = review_gh.InvalidCredentialError(
            "the GitHub API rejected the installed credential (HTTP 401); "
            "no fallback credential is used"
        )
        transport = issuer_transport(app=refusal)
        with pytest.raises(review_gh.InvalidCredentialError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )
        assert [(c.method, c.path, c.scheme) for c in transport.calls] == [
            ("GET", "app", review_gh.AuthScheme.BEARER),
        ]
        assert not any(c.method == "POST" for c in transport.calls)

    @pytest.mark.parametrize(
        "permissions",
        [
            {"contents": "read", "pull_requests": "read"},
            {"checks": "read", "contents": "read", "pull_requests": "read"},
            {"checks": "write", "contents": "write", "pull_requests": "read"},
            {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
                "administration": "write",
            },
            {"checks": "write", "contents": "read", "pull_requests": "write"},
            {"checks": "write", "administration": "read"},
        ],
    )
    def test_unsuccessful_or_wrong_scope_issuance_refuses(
        self,
        tmp_path: Path,
        fake_pem: str,
        permissions: dict[str, str],
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(minted=token_response(permissions=permissions))
        with pytest.raises(review_credentials.ScopeRefusedError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )

    @pytest.mark.parametrize(
        "repositories, selection",
        [
            ([{"full_name": "manicko/other"}], "selected"),
            (
                [
                    {"full_name": "manicko/mkobi"},
                    {"full_name": "manicko/other"},
                ],
                "selected",
            ),
            ([{"full_name": "manicko/mkobi"}], "all"),
            ([], "selected"),
        ],
    )
    def test_wrong_repository_scope_refuses(
        self,
        tmp_path: Path,
        fake_pem: str,
        repositories: list[dict[str, str]],
        selection: str,
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(
            minted=token_response(
                repositories=repositories, repository_selection=selection
            )
        )
        with pytest.raises(review_credentials.RepoScopeError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )

    def test_unsuccessful_issuance_without_a_token_refuses(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(minted=token_response(token=""))
        with pytest.raises(review_credentials.CredentialStoreError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )

    @pytest.mark.parametrize(
        "expires_at",
        [
            NOW.isoformat().replace("+00:00", "Z"),
            (NOW + timedelta(seconds=30)).isoformat().replace("+00:00", "Z"),
            "not-a-timestamp",
        ],
    )
    def test_expired_or_invalid_token_refuses(
        self,
        tmp_path: Path,
        fake_pem: str,
        expires_at: str,
    ) -> None:
        store = install_store(tmp_path / "store", fake_pem, FakeProtector())
        transport = issuer_transport(minted=token_response(expires_at=expires_at))
        with pytest.raises(review_credentials.InvalidCredentialError):
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(
                review_gh.ReviewGitHub(transport)
            )

    def test_installation_repositories_scope_verification(self) -> None:
        good = {
            "total_count": 1,
            "repositories": [{"full_name": "manicko/mkobi", "id": 99}],
        }
        assert review_credentials.verify_installation_repositories(good) == (
            "manicko/mkobi",
        )
        for bad in (
            {"total_count": 2, "repositories": good["repositories"]},
            {
                "total_count": 2,
                "repositories": [
                    {"full_name": "manicko/mkobi"},
                    {"full_name": "manicko/other"},
                ],
            },
            {"total_count": 1, "repositories": [{"full_name": "manicko/other"}]},
            {"total_count": 0, "repositories": []},
            {"repositories": good["repositories"]},
        ):
            with pytest.raises(review_credentials.RepoScopeError):
                review_credentials.verify_installation_repositories(bad)

    def test_token_freshness_check_refuses_an_expiring_token(self) -> None:
        fresh = review_credentials.IssuedToken(
            token=review_credentials.SecretString(FAKE_TOKEN),
            expires_at=NOW + timedelta(minutes=10),
            permissions={"checks": "write"},
            repositories=(review_gh.REPO_FULL_NAME,),
            installation_id=INSTALLATION_ID,
            app_id=review_gh.APP_ID,
        )
        review_credentials.verify_token_fresh(fresh, NOW)
        stale = review_credentials.IssuedToken(
            token=review_credentials.SecretString(FAKE_TOKEN),
            expires_at=NOW + timedelta(seconds=10),
            permissions={"checks": "write"},
            repositories=(review_gh.REPO_FULL_NAME,),
            installation_id=INSTALLATION_ID,
            app_id=review_gh.APP_ID,
        )
        with pytest.raises(review_credentials.InvalidCredentialError):
            review_credentials.verify_token_fresh(stale, NOW)


class TestEnrollmentAndStore:
    def test_enrollment_is_one_time_and_never_stores_clear_pem(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        protector = FakeProtector()
        store = review_credentials.SecureCredentialStore(
            tmp_path / "store", protector=protector
        )
        metadata_path = store.enroll(fake_pem)
        assert metadata_path == store.metadata_path
        assert store.key_path.is_file()
        key_text = store.key_path.read_text(encoding="utf-8")
        assert "BEGIN" not in key_text
        assert fake_pem not in key_text
        metadata = json.loads(store.metadata_path.read_text(encoding="utf-8"))
        assert metadata["app_id"] == review_gh.APP_ID
        loaded = store.load()
        assert loaded.app_id == review_gh.APP_ID
        assert loaded.private_key_pem.reveal() == fake_pem
        assert fake_pem not in repr(loaded)
        with pytest.raises(review_credentials.EnrollmentRefusedError):
            store.enroll(fake_pem)

    def test_enrollment_rejects_wrong_existing_app_and_invalid_key(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        root = tmp_path / "store"
        root.mkdir()
        (root / "review-app.json").write_text(
            json.dumps({"app_id": 999}), encoding="utf-8"
        )
        store = review_credentials.SecureCredentialStore(
            root, protector=FakeProtector()
        )
        with pytest.raises(review_credentials.WrongAppError):
            store.enroll(fake_pem)
        assert not store.key_path.exists()
        empty = review_credentials.SecureCredentialStore(
            tmp_path / "empty", protector=FakeProtector()
        )
        with pytest.raises(review_credentials.EnrollmentError):
            empty.enroll("   ")
        with pytest.raises(review_credentials.EnrollmentError):
            empty.enroll("not a private key")
        assert not empty.key_path.exists()
        assert not empty.metadata_path.exists()

    @pytest.mark.parametrize("encoding", ["hex", "base64", "raw"])
    def test_store_reads_existing_dpapi_blob_conventions(
        self, tmp_path: Path, fake_pem: str, encoding: str
    ) -> None:
        root = tmp_path / "store"
        root.mkdir()
        protector = FakeProtector()
        blob = protector.protect(fake_pem)
        (root / "review-app.json").write_text(
            json.dumps({"app_id": review_gh.APP_ID}), encoding="utf-8"
        )
        key_path = root / "review-app-key.dpapi"
        if encoding == "hex":
            key_path.write_text(blob.hex() + "\n", encoding="utf-8")
        elif encoding == "base64":
            key_path.write_text(
                base64.b64encode(blob).decode("ascii"), encoding="utf-8"
            )
        else:
            key_path.write_bytes(blob)
        store = review_credentials.SecureCredentialStore(root, protector=protector)
        loaded = store.load()
        assert loaded.private_key_pem.reveal() == fake_pem


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI is Windows-only")
class TestWindowsDpapiProtector:
    def test_current_user_dpapi_roundtrip_and_store_enrollment(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        protector = review_credentials.WindowsDpapiProtector()
        blob = protector.protect("focused-dpapi-probe")
        assert b"focused-dpapi-probe" not in blob
        assert protector.unprotect(blob) == "focused-dpapi-probe"
        store = review_credentials.SecureCredentialStore(tmp_path / "store")
        store.enroll(fake_pem)
        key_text = store.key_path.read_text(encoding="utf-8")
        assert "BEGIN" not in key_text
        assert fake_pem not in key_text
        loaded = store.load()
        assert loaded.private_key_pem.reveal() == fake_pem


def _jwt_claims(token: str) -> dict[str, Any]:
    """Decode one JWT payload without verifying it (offline test helper)."""
    parts = token.split(".")
    assert len(parts) == 3
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
