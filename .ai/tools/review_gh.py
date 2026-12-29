"""Allowlisted GitHub review operations for the trusted review command (tasks 564 and 566).

The trusted review command never accepts an arbitrary command, repository, host
or endpoint. Every GitHub call is one fixed operation from the allowlist below.
The three App-JWT operations (``GET app``,
``GET repos/manicko/mkobi/installation`` and
``POST app/installations/{id}/access_tokens``) travel as one bounded HTTPS
request to ``api.github.com`` carrying ``Authorization: Bearer <jwt>``; every
installation-token operation runs in the approved ``gh`` CLI child whose only
credential is the ``GH_TOKEN`` variable of that child process. The operation's
installation token and the short-lived App JWT are never placed on argv, in
stdout/stderr, in a report or on disk.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import NoReturn, Protocol

REPO_OWNER = "manicko"
REPO_NAME = "mkobi"
REPO_FULL_NAME = f"{REPO_OWNER}/{REPO_NAME}"
CHECK_NAME = "agent-review"
CHECK_TITLE = "Independent agent review"
APP_ID = 6375994
GITHUB_ACTIONS_APP_ID = 15368
REQUIRED_CI_CONTEXTS = (
    "ci-static-and-frontend",
    "ci-backend-tests",
    "ci-postgresql18-parity",
    "ci-config",
    "ci-deployable-images",
    "ci-host-contracts",
    "ci-assurance-static",
    "ci-assurance-performance",
)
DEFAULT_GH_HOST = "github.com"
GITHUB_API_HOST = "api.github.com"
GITHUB_API_VERSION = "2022-11-28"
REVIEW_USER_AGENT = "mkobi-agent-review"
CHILD_TIMEOUT_SECONDS = 60.0
MAX_CHECK_RUN_PAGES = 10
CHECK_RUN_PAGE_SIZE = 100
_MAX_PATH_LENGTH = 200
_SHA40 = re.compile(r"[0-9a-f]{40}")


class AuthScheme(StrEnum):
    """Closed set of HTTP authorization schemes for the fixed review requests."""

    BEARER = "Bearer"
    TOKEN = "token"


_ALLOWED_PATHS: dict[str, tuple[re.Pattern[str], ...]] = {
    "GET": (
        re.compile(r"app"),
        re.compile(rf"repos/{REPO_FULL_NAME}/installation"),
        re.compile(r"installation/repositories"),
        re.compile(rf"repos/{REPO_FULL_NAME}/pulls/[1-9][0-9]*"),
        re.compile(rf"repos/{REPO_FULL_NAME}/git/ref/heads/main"),
        re.compile(
            rf"repos/{REPO_FULL_NAME}/compare/[0-9a-f]{{40}}\.\.\.[0-9a-f]{{40}}"
        ),
        re.compile(
            rf"repos/{REPO_FULL_NAME}/commits/[0-9a-f]{{40}}"
            rf"/check-runs\?per_page={CHECK_RUN_PAGE_SIZE}&page=[1-9][0-9]*"
        ),
    ),
    "POST": (
        re.compile(r"app/installations/[1-9][0-9]*/access_tokens"),
        re.compile(rf"repos/{REPO_FULL_NAME}/check-runs"),
    ),
}

#: The three fixed operations authenticated by the short-lived App 6375994 JWT.
_APP_JWT_PATHS: dict[str, tuple[re.Pattern[str], ...]] = {
    "GET": (
        re.compile(r"app"),
        re.compile(rf"repos/{REPO_FULL_NAME}/installation"),
    ),
    "POST": (re.compile(r"app/installations/[1-9][0-9]*/access_tokens"),),
}

_ALLOWED_ENVIRONMENT_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "HOME",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
)


class ReviewCommandError(Exception):
    """Base error for every fail-closed refusal of the review command."""


class MissingInputError(ReviewCommandError):
    """A required local input (credential, metadata or approved CLI) is absent."""


class OperationRefusedError(ReviewCommandError):
    """The operation was refused without publishing anything."""


class ForbiddenOperationError(OperationRefusedError):
    """A request is outside the fixed allowlist."""


class InvalidCredentialError(OperationRefusedError):
    """The GitHub API rejected or invalidated the installed credential."""


class ProtocolError(OperationRefusedError):
    """A GitHub response is empty, malformed or outside the expected shape."""


class CleanupError(ReviewCommandError):
    """Process or environment cleanup could not be proven."""


class ChildTimeoutError(ReviewCommandError):
    """The approved gh child exceeded its bounded timeout."""


class RequestTimeoutError(ReviewCommandError):
    """A fixed GitHub API request exceeded its bounded timeout."""


@dataclass(frozen=True)
class GhRequest:
    """One fixed allowlisted review operation and its authorization scheme."""

    method: str
    path: str
    payload: Mapping[str, object] | None = None
    auth: AuthScheme = AuthScheme.TOKEN


@dataclass(frozen=True)
class ChildResult:
    """Captured result of one approved review request."""

    returncode: int
    stdout: str
    stderr: str


class _GithubHttpsResponse(Protocol):
    status: int

    def read(self) -> bytes: ...

    def close(self) -> None: ...


class _GithubHttpsConnection(Protocol):
    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None: ...

    def getresponse(self) -> _GithubHttpsResponse: ...

    def close(self) -> None: ...


class GhTransport(Protocol):
    """The transport seam the review operations travel through."""

    def run(self, request: GhRequest, token: str) -> ChildResult: ...

    def assert_clean(self) -> None: ...

    def close(self) -> None: ...


def _env_value(environ: Mapping[str, str], key: str) -> str | None:
    """Return one environment value case-insensitively (Windows semantics)."""
    target = key.lower()
    for name, value in environ.items():
        if str(name).lower() == target:
            return str(value)
    return None


def base_child_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Return the minimal non-credential environment for a child process.

    Only platform and path variables survive; every ``GH_*``/``GITHUB_*`` value,
    token, host override and proxy identity from the parent is dropped so no
    ambient credential can leak into or substitute for the operation token.
    """
    result: dict[str, str] = {}
    for key in _ALLOWED_ENVIRONMENT_KEYS:
        value = _env_value(environ, key)
        if value is not None:
            result[key] = value
    return result


def _requires_app_jwt(method: str, path: str) -> bool:
    """Return whether one allowlisted request authenticates with the App JWT."""
    return any(pattern.fullmatch(path) for pattern in _APP_JWT_PATHS.get(method, ()))


def validate_request(request: GhRequest) -> None:
    """Refuse any request outside the fixed review allowlist."""
    method = request.method.upper()
    if method not in _ALLOWED_PATHS:
        raise ForbiddenOperationError(
            f"method {request.method!r} is not an allowed review operation"
        )
    path = request.path
    if (
        not path
        or len(path) > _MAX_PATH_LENGTH
        or "://" in path
        or path.startswith("/")
        or any(part in {".", ".."} for part in path.split("/"))
        or any(character.isspace() for character in path)
    ):
        raise ForbiddenOperationError("the requested GitHub path is not allowed")
    if not any(pattern.fullmatch(path) for pattern in _ALLOWED_PATHS[method]):
        raise ForbiddenOperationError(
            "the request is not in the fixed manicko/mkobi review allowlist"
        )
    if method == "GET" and request.payload is not None:
        raise ForbiddenOperationError("a read-only review request carries no body")
    if method == "POST" and not isinstance(request.payload, Mapping):
        raise ForbiddenOperationError("a review write requires a bounded JSON body")
    required = (
        AuthScheme.BEARER if _requires_app_jwt(method, path) else AuthScheme.TOKEN
    )
    if request.auth is not required:
        raise ForbiddenOperationError(
            f"the fixed review request {method} {path!r} requires the "
            f"{required.value} authorization scheme"
        )


def _raise_for_gh_failure(returncode: int, stderr: str) -> None:
    """Raise one sanitized failure without echoing stderr or any credential."""
    lowered = stderr.lower()
    if "http 401" in lowered or "bad credentials" in lowered:
        raise InvalidCredentialError(
            "the GitHub API rejected the installed credential (HTTP 401); "
            "no fallback credential is used"
        )
    if "http 403" in lowered:
        raise ForbiddenOperationError(
            "the GitHub API refused the operation (HTTP 403); "
            "no fallback credential is used"
        )
    raise OperationRefusedError(
        f"the approved gh child failed with exit code {returncode}"
    )


def _raise_for_http_status(status: int) -> NoReturn:
    """Raise one sanitized failure for a non-success GitHub API status."""
    if status == 401:
        raise InvalidCredentialError(
            "the GitHub API rejected the installed credential (HTTP 401); "
            "no fallback credential is used"
        )
    if status == 403:
        raise ForbiddenOperationError(
            "the GitHub API refused the operation (HTTP 403); "
            "no fallback credential is used"
        )
    raise OperationRefusedError(
        f"the GitHub API returned HTTP {status}; no fallback credential is used"
    )


class SubprocessGhTransport:
    """Deliver approved review requests through the approved credential transport.

    The three App-JWT operations travel as one fixed HTTPS request to
    ``api.github.com`` carrying ``Authorization: Bearer <jwt>``; every
    installation-token operation runs in one tracked, bounded ``gh`` child
    whose only credential is the ``GH_TOKEN`` variable of that child process.
    """

    def __init__(
        self,
        *,
        launcher: Sequence[str] | None = None,
        timeout_seconds: float = CHILD_TIMEOUT_SECONDS,
        environ: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        https_connection_factory: Callable[[], _GithubHttpsConnection] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("the child timeout must be positive")
        source_env = dict(os.environ if environ is None else environ)
        if launcher is None:
            executable = shutil.which("gh", path=_env_value(source_env, "PATH"))
            if not executable:
                raise MissingInputError("the approved 'gh' CLI was not found on PATH")
            launcher = self._launcher_for(Path(executable), source_env)
        self._launcher = tuple(launcher)
        self._base_environment = base_child_environment(source_env)
        self._timeout = timeout_seconds
        self._cwd = cwd
        self._https_connection_factory = https_connection_factory
        self._process: subprocess.Popen[str] | None = None

    @staticmethod
    def _launcher_for(executable: Path, environ: Mapping[str, str]) -> tuple[str, ...]:
        if executable.suffix.lower() in {".cmd", ".bat"}:
            comspec = _env_value(environ, "COMSPEC") or "cmd.exe"
            return (comspec, "/d", "/c", str(executable))
        return (str(executable),)

    def run(self, request: GhRequest, token: str) -> ChildResult:
        validate_request(request)
        if not token:
            raise InvalidCredentialError("an approved review request requires a token")
        if self._process is not None and self._process.poll() is None:
            raise CleanupError("a previous approved gh child is still running")
        if request.auth is AuthScheme.BEARER:
            return self._run_app_jwt(request, token)
        return self._run_gh_child(request, token)

    def _default_https_connection(self) -> http.client.HTTPSConnection:
        # ssl.create_default_context() enables TLS session key logging for an
        # inherited SSLKEYLOGFILE, so build the same verified client context
        # directly and never set a keylog filename.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT
        context.load_default_certs(ssl.Purpose.SERVER_AUTH)
        return http.client.HTTPSConnection(
            GITHUB_API_HOST,
            timeout=self._timeout,
            context=context,
        )

    def _run_app_jwt(self, request: GhRequest, jwt_token: str) -> ChildResult:
        headers: dict[str, str] = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
            "User-Agent": REVIEW_USER_AGENT,
            "Authorization": f"{AuthScheme.BEARER.value} {jwt_token}",
        }
        body: bytes | None = None
        if request.payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(
                request.payload, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        factory = (
            self._https_connection_factory
            if self._https_connection_factory is not None
            else self._default_https_connection
        )
        connection = factory()
        try:
            connection.request(
                request.method.upper(),
                f"/{request.path}",
                body=body,
                headers=headers,
            )
            response = connection.getresponse()
            status = response.status
            raw = response.read()
        except TimeoutError as exc:
            raise RequestTimeoutError(
                "the GitHub API request exceeded its bounded timeout; "
                "nothing was published"
            ) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise OperationRefusedError(
                "the GitHub API request could not be completed; "
                "no fallback credential is used"
            ) from exc
        finally:
            connection.close()
        if not 200 <= status < 300:
            _raise_for_http_status(status)
        return ChildResult(0, raw.decode("utf-8", errors="replace"), "")

    def _run_gh_child(self, request: GhRequest, token: str) -> ChildResult:
        method = request.method.upper()
        base_path, _, query = request.path.partition("?")
        argv = [*self._launcher, "api", "--method", method, base_path]
        if query:
            if method != "GET":
                raise ForbiddenOperationError(
                    "query parameters are allowed only on read-only review requests"
                )
            for pair in query.split("&"):
                argv.extend(["-f", pair])
        stdin_text: str | None = None
        if request.payload is not None:
            argv.extend(["--input", "-"])
            stdin_text = json.dumps(
                request.payload, sort_keys=True, separators=(",", ":")
            )
        child_environment = dict(self._base_environment)
        child_environment["GH_TOKEN"] = token
        child_environment["GH_HOST"] = DEFAULT_GH_HOST
        child_environment["GH_PROMPT_DISABLED"] = "1"
        child_environment["NO_COLOR"] = "1"
        # GH_REVIEW_TOKEN is deliberately absent from the child environment.
        process = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=self._cwd,
            env=child_environment,
        )
        self._process = process
        try:
            stdout, stderr = process.communicate(
                input=stdin_text, timeout=self._timeout
            )
        except subprocess.TimeoutExpired as exc:
            self._terminate(process)
            raise ChildTimeoutError(
                "the approved gh child exceeded its bounded timeout and was "
                "terminated; nothing was published"
            ) from exc
        if process.poll() is None:
            self._terminate(process)
            raise CleanupError("the approved gh child did not exit after returning")
        self._process = None
        if process.returncode != 0:
            _raise_for_gh_failure(process.returncode, stderr or "")
        return ChildResult(process.returncode, stdout or "", stderr or "")

    @staticmethod
    def _terminate(process: subprocess.Popen[str]) -> None:
        try:
            process.kill()
        except OSError:
            pass
        try:
            process.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        if process.poll() is None:
            raise CleanupError("failed to terminate the approved gh child")

    def assert_clean(self) -> None:
        if self._process is not None and self._process.poll() is None:
            raise CleanupError(
                "the approved gh child is still running; refusing to continue"
            )

    def close(self) -> None:
        process = self._process
        if process is not None and process.poll() is None:
            self._terminate(process)
        self._process = None


class ReviewGitHub:
    """The fixed set of review API reads and the one bounded publication write."""

    def __init__(self, transport: GhTransport) -> None:
        self._transport = transport

    def _json(
        self,
        method: str,
        path: str,
        token: str,
        payload: Mapping[str, object] | None = None,
        *,
        auth: AuthScheme = AuthScheme.TOKEN,
    ) -> dict[str, object]:
        request = GhRequest(method, path, payload, auth=auth)
        validate_request(request)
        result = self._transport.run(request, token)
        if result.returncode != 0:
            _raise_for_gh_failure(result.returncode, result.stderr)
        text = result.stdout.strip()
        if not text:
            raise ProtocolError("the GitHub API returned an empty response")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProtocolError("the GitHub API returned a non-JSON response") from exc
        if not isinstance(data, dict):
            raise ProtocolError("the GitHub API returned an unexpected JSON shape")
        return data

    def get_authenticated_app(self, jwt_token: str) -> dict[str, object]:
        return self._json("GET", "app", jwt_token, auth=AuthScheme.BEARER)

    def get_repository_installation(self, jwt_token: str) -> dict[str, object]:
        return self._json(
            "GET",
            f"repos/{REPO_FULL_NAME}/installation",
            jwt_token,
            auth=AuthScheme.BEARER,
        )

    def mint_installation_token(
        self, jwt_token: str, installation_id: int
    ) -> dict[str, object]:
        if not _positive_int(installation_id):
            raise ProtocolError("the installation id is not a positive integer")
        payload: dict[str, object] = {
            "repositories": [REPO_NAME],
            "permissions": {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
            },
        }
        return self._json(
            "POST",
            f"app/installations/{installation_id}/access_tokens",
            jwt_token,
            payload,
            auth=AuthScheme.BEARER,
        )

    def installation_repositories(self, token: str) -> dict[str, object]:
        return self._json("GET", "installation/repositories", token)

    def pull_request(self, token: str, number: int) -> dict[str, object]:
        if not _positive_int(number):
            raise ProtocolError("the pull request number is not a positive integer")
        return self._json("GET", f"repos/{REPO_FULL_NAME}/pulls/{number}", token)

    def main_branch_ref(self, token: str) -> dict[str, object]:
        return self._json("GET", f"repos/{REPO_FULL_NAME}/git/ref/heads/main", token)

    def compare_commits(
        self, token: str, base_sha: str, head_sha: str
    ) -> dict[str, object]:
        _require_sha(base_sha, "base")
        _require_sha(head_sha, "head")
        return self._json(
            "GET",
            f"repos/{REPO_FULL_NAME}/compare/{base_sha}...{head_sha}",
            token,
        )

    def check_runs_page(
        self, token: str, head_sha: str, page: int
    ) -> dict[str, object]:
        _require_sha(head_sha, "head")
        if not _positive_int(page) or page > MAX_CHECK_RUN_PAGES:
            raise ProtocolError("the check-run page is outside the bounded range")
        return self._json(
            "GET",
            f"repos/{REPO_FULL_NAME}/commits/{head_sha}/check-runs"
            f"?per_page={CHECK_RUN_PAGE_SIZE}&page={page}",
            token,
        )

    def list_check_runs(self, token: str, head_sha: str) -> list[dict[str, object]]:
        runs: list[dict[str, object]] = []
        total_count: int | None = None
        for page in range(1, MAX_CHECK_RUN_PAGES + 1):
            data = self.check_runs_page(token, head_sha, page)
            raw_runs = data.get("check_runs")
            if not isinstance(raw_runs, list):
                raise ProtocolError("the check-run list has no check_runs array")
            for item in raw_runs:
                if not isinstance(item, dict):
                    raise ProtocolError("a check-run entry is not an object")
                runs.append(item)
            raw_total = data.get("total_count")
            if not isinstance(raw_total, int) or isinstance(raw_total, bool):
                raise ProtocolError("the check-run list has no valid total_count")
            total_count = raw_total
            if len(runs) >= total_count:
                return runs
            if not raw_runs:
                break
        raise ProtocolError(
            "the check-run list exceeded the bounded page limit or ended early"
        )

    def create_check_run(
        self,
        token: str,
        *,
        head_sha: str,
        conclusion: str,
        summary: str,
    ) -> dict[str, object]:
        _require_sha(head_sha, "head")
        if conclusion not in {"success", "failure"}:
            raise ForbiddenOperationError(
                "only a success or failure conclusion may be published"
            )
        if not isinstance(summary, str) or not summary.strip():
            raise ForbiddenOperationError("the check-run summary is empty")
        payload: dict[str, object] = {
            "name": CHECK_NAME,
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": conclusion,
            "output": {"title": CHECK_TITLE, "summary": summary},
        }
        return self._json("POST", f"repos/{REPO_FULL_NAME}/check-runs", token, payload)

    def assert_clean(self) -> None:
        self._transport.assert_clean()

    def close(self) -> None:
        self._transport.close()


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _require_sha(value: str, label: str) -> None:
    if not isinstance(value, str) or _SHA40.fullmatch(value) is None:
        raise ProtocolError(f"the {label} SHA is not a 40-hex commit")
