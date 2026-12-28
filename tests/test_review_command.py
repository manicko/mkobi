"""Focused offline controls for the trusted review command (tasks 564, 565 and 566).

Covers the trust boundary (verified-main command path and revision before any
credential), the allowlisted review operations, the ``Authorization: Bearer``
transport for the App-JWT requests and the approved ``gh`` child for the
installation-token requests, operation-local credential presence and cleanup,
read-only preflight, the mandatory reviewed head SHA binding of publication,
and the preserved 560 publication checks with mocked GitHub responses.  Every
credential is fake and every assertion is sanitized: no real token, App key,
``.mkobot`` secret or network call participates.  The end-to-end CLI test runs
a mocked ``gh`` child and a mocked HTTPS connection on the Windows host and
skips elsewhere.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import shutil
import ssl
import subprocess
import sys
import types
from collections.abc import Mapping, MutableMapping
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
FAKE_JWT = "eyJfake566header.eyJfake566payload.fake566signature"
HEAD_SHA = "a" * 40
MOVED_SHA = "c" * 40
REVIEWED_SHA = "d" * 40
MAIN_SHA = "b" * 40
PR_NUMBER = 12
INSTALLATION_ID = 4242
COMMIT_MAIN = "refs/heads/main"
TRUSTED_MODULES = ("review_command.py", "review_gh.py", "review_credentials.py")


def _load(name: str, filename: str) -> types.ModuleType:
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
review_command = _load("review_command", "review_command.py")

pytestmark = pytest.mark.skipif(
    not (_TOOLS / "review_command.py").is_file(),
    reason="review_command.py is delivered by task 564",
)


@pytest.fixture(scope="module")
def fake_pem() -> str:
    _, private = rsa.newkeys(1024)
    return private.save_pkcs1().decode("ascii")


class FakeProtector:
    def protect(self, plaintext: str) -> bytes:
        return b"FAKEDPAPI1:" + plaintext.encode("utf-8")

    def unprotect(self, blob: bytes) -> str:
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
    """Scripted GitHub transport with ordered event and cleanup controls."""

    def __init__(self, resolver: Any, *, clean_error: Exception | None = None) -> None:
        self._resolver = resolver
        self._clean_error = clean_error
        self.calls: list[ApiCall] = []
        self.events: list[tuple[str, ...]] = []
        self.clean_calls = 0
        self.closed = False
        self.close_calls = 0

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
        self.events.append(("run", request.method, request.path))
        response = self._resolver(request, token)
        if isinstance(response, BaseException):
            raise response
        if response is None:
            raise AssertionError(f"unexpected request {request.method} {request.path}")
        return review_gh.ChildResult(0, json.dumps(response), "")

    def assert_clean(self) -> None:
        self.clean_calls += 1
        self.events.append(("assert_clean",))
        if self._clean_error is not None:
            raise self._clean_error

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True
        self.events.append(("close",))


def issued_token(expires_at: datetime | None = None) -> Any:
    return review_credentials.IssuedToken(
        token=review_credentials.SecretString(FAKE_TOKEN),
        expires_at=expires_at or (NOW + timedelta(hours=1)),
        permissions={
            "checks": "write",
            "contents": "read",
            "pull_requests": "read",
            "metadata": "read",
        },
        repositories=(review_gh.REPO_FULL_NAME,),
        installation_id=INSTALLATION_ID,
        app_id=review_gh.APP_ID,
    )


class FakeIssuer:
    """Mocked issuer: records whether credentials were requested before trust."""

    def __init__(
        self,
        *,
        issued: Any | None = None,
        error: Exception | None = None,
    ) -> None:
        self.acquire_calls = 0
        self._issued = issued or issued_token()
        self._error = error

    def acquire(self, github: Any) -> Any:
        self.acquire_calls += 1
        if self._error is not None:
            raise self._error
        return self._issued


def default_pull(
    *,
    number: int = PR_NUMBER,
    head_sha: str = HEAD_SHA,
    state: str = "open",
    merged: bool = False,
    base_ref: str = "main",
    base_repo: str = "manicko/mkobi",
    head_repo: str = "manicko/mkobi",
) -> dict[str, object]:
    return {
        "number": number,
        "state": state,
        "merged": merged,
        "merged_at": None,
        "draft": False,
        "head": {"sha": head_sha, "repo": {"full_name": head_repo}},
        "base": {"ref": base_ref, "repo": {"full_name": base_repo}, "sha": MAIN_SHA},
    }


def default_repositories() -> dict[str, object]:
    return {
        "total_count": 1,
        "repositories": [{"full_name": "manicko/mkobi", "id": 99}],
    }


def default_main_ref() -> dict[str, object]:
    return {"ref": COMMIT_MAIN, "object": {"sha": MAIN_SHA, "type": "commit"}}


def default_compare() -> dict[str, object]:
    return {
        "status": "ahead",
        "base_commit": {"sha": MAIN_SHA},
        "merge_base_commit": {"sha": MAIN_SHA},
    }


def default_check_runs(head_sha: str = HEAD_SHA) -> dict[str, object]:
    runs = [
        {
            "id": 1000 + index,
            "name": name,
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": "success",
            "started_at": "2026-12-27T11:00:00Z",
            "app": {"id": review_gh.GITHUB_ACTIONS_APP_ID},
        }
        for index, name in enumerate(review_gh.REQUIRED_CI_CONTEXTS)
    ]
    return {"total_count": len(runs), "check_runs": runs}


def default_created(payload: Mapping[str, object] | None) -> dict[str, object]:
    conclusion = payload.get("conclusion") if payload else "success"
    return {
        "id": 7001,
        "name": review_gh.CHECK_NAME,
        "head_sha": HEAD_SHA,
        "status": "completed",
        "conclusion": conclusion,
        "app": {"id": review_gh.APP_ID},
    }


def scenario(**overrides: Any) -> FakeTransport:
    """Build a mocked GitHub transport from happy-path defaults plus overrides."""
    pull_responses = overrides.pop("pull_responses", None)
    errors: Mapping[str, BaseException] = overrides.pop("errors", {})
    state = {"pull_calls": 0}

    def resolver(request: Any, token: str) -> Any:
        method, path = request.method, request.path
        for prefix, error in errors.items():
            if path.startswith(prefix):
                raise error
        if method == "GET" and path == "app":
            return overrides.get(
                "app", {"id": review_gh.APP_ID, "slug": "mkobot-review"}
            )
        if method == "GET" and path == "installation/repositories":
            return overrides.get("repositories", default_repositories())
        if method == "GET" and path.startswith(
            f"repos/{review_gh.REPO_FULL_NAME}/pulls/"
        ):
            if pull_responses is not None:
                index = min(state["pull_calls"], len(pull_responses) - 1)
                state["pull_calls"] += 1
                return pull_responses[index]
            return overrides.get("pull", default_pull())
        if (
            method == "GET"
            and path == f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main"
        ):
            return overrides.get("main_ref", default_main_ref())
        if method == "GET" and path.startswith(
            f"repos/{review_gh.REPO_FULL_NAME}/compare/"
        ):
            return overrides.get("compare", default_compare())
        if method == "GET" and path.startswith(
            f"repos/{review_gh.REPO_FULL_NAME}/commits/"
        ):
            return overrides.get("check_runs", default_check_runs())
        if method == "POST" and path == f"repos/{review_gh.REPO_FULL_NAME}/check-runs":
            created = overrides.get("created", default_created)
            return created(request.payload) if callable(created) else created
        return None

    return FakeTransport(resolver, clean_error=overrides.get("clean_error"))


@dataclass(frozen=True)
class HttpsCall:
    method: str
    url: str
    headers: Mapping[str, str]
    body: bytes | None


class FakeHttpsResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body

    def close(self) -> None:
        return None


class FakeHttpsConnection:
    """Admit no network: record the request headers and replay one script."""

    def __init__(self, endpoint: FakeHttpsEndpoint) -> None:
        self._endpoint = endpoint
        self._pending: FakeHttpsResponse | None = None

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        call = HttpsCall(method, url, dict(headers or {}), body)
        self._endpoint.calls.append(call)
        outcome = self._endpoint.resolver(call)
        if isinstance(outcome, BaseException):
            raise outcome
        status, payload = outcome
        self._pending = FakeHttpsResponse(status, payload)

    def getresponse(self) -> FakeHttpsResponse:
        assert self._pending is not None
        return self._pending

    def close(self) -> None:
        self._endpoint.close_calls += 1


class FakeHttpsEndpoint:
    """Offline stand-in for the fixed stdlib HTTPS connection factory."""

    def __init__(self, resolver: Any) -> None:
        self.resolver = resolver
        self.calls: list[HttpsCall] = []
        self.close_calls = 0

    def connection(self) -> FakeHttpsConnection:
        return FakeHttpsConnection(self)


def app_jwt_responses() -> dict[tuple[str, str], tuple[int, bytes]]:
    token_response = {
        "token": FAKE_TOKEN,
        "expires_at": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "permissions": {
            "checks": "write",
            "contents": "read",
            "pull_requests": "read",
            "metadata": "read",
        },
        "repository_selection": "selected",
        "repositories": [{"full_name": review_gh.REPO_FULL_NAME, "id": 99}],
    }
    return {
        ("GET", "/app"): (
            200,
            json.dumps({"id": review_gh.APP_ID, "slug": "mkobot-review"}).encode(
                "utf-8"
            ),
        ),
        ("GET", f"/repos/{review_gh.REPO_FULL_NAME}/installation"): (
            200,
            json.dumps({
                "id": INSTALLATION_ID,
                "app_id": review_gh.APP_ID,
                "repository_selection": "selected",
            }).encode("utf-8"),
        ),
        ("POST", f"/app/installations/{INSTALLATION_ID}/access_tokens"): (
            201,
            json.dumps(token_response).encode("utf-8"),
        ),
    }


def app_jwt_endpoint(
    overrides: Mapping[tuple[str, str], object] | None = None,
) -> FakeHttpsEndpoint:
    responses: dict[tuple[str, str], object] = dict(app_jwt_responses())
    if overrides:
        responses.update(overrides)

    def resolver(call: HttpsCall) -> object:
        return responses.get(
            (call.method, call.url),
            (404, b'{"message": "unexpected mocked https request"}'),
        )

    return FakeHttpsEndpoint(resolver)


def app_jwt_transport(endpoint: FakeHttpsEndpoint) -> Any:
    """Build the approved transport with the Bearer path wired to the fake."""
    return review_gh.SubprocessGhTransport(
        launcher=(sys.executable, "-c", "import sys; sys.exit(97)"),
        timeout_seconds=5.0,
        environ={"PATH": ""},
        https_connection_factory=endpoint.connection,
    )


def _jwt_claims(token: str) -> dict[str, Any]:
    parts = token.split(".")
    assert len(parts) == 3
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


def make_repo(tmp_path: Path) -> Path:
    """Create a throwaway main checkout carrying the trusted command modules."""
    repo = tmp_path / "repo"
    tools = repo / ".ai" / "tools"
    tools.mkdir(parents=True)
    for name in TRUSTED_MODULES:
        shutil.copy2(_TOOLS / name, tools / name)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "review-test@example.invalid")
    _git(repo, "config", "user.name", "Review Test")
    _git(repo, "add", "--", *(f".ai/tools/{name}" for name in TRUSTED_MODULES))
    _git(repo, "commit", "-m", "trusted review command fixture")
    return repo


def trusted_for(repo: Path) -> Any:
    return review_command.resolve_trusted_command(
        command_path=repo / ".ai" / "tools" / "review_command.py",
        main_checkout=repo,
        working_directory=repo,
    )


# ---------------------------------------------------------------------------
# Trust boundary: verified main command path and revision before credentials
# ---------------------------------------------------------------------------


class TestTrustedCommandResolution:
    def test_clean_main_checkout_pins_the_revision(self, tmp_path: Path) -> None:
        repo = make_repo(tmp_path)
        trusted = trusted_for(repo)
        assert trusted.verified_revision == _git(repo, "rev-parse", "HEAD")
        assert (
            trusted.command_path
            == (repo / ".ai" / "tools" / "review_command.py").resolve()
        )
        assert trusted.main_checkout == repo.resolve()

    def test_modified_command_code_refuses_before_credentials(
        self, tmp_path: Path
    ) -> None:
        repo = make_repo(tmp_path)
        (repo / ".ai" / "tools" / "review_command.py").write_text(
            "# tampered command code\n", encoding="utf-8"
        )
        issuer = FakeIssuer()
        transport = scenario()
        with pytest.raises(review_command.UnsafeCheckoutError) as caught:
            review_command.run_preflight(
                PR_NUMBER,
                github=review_gh.ReviewGitHub(transport),
                issuer=issuer,
                environ={},
                clock=lambda: NOW,
                command_path=repo / ".ai" / "tools" / "review_command.py",
                working_directory=repo,
            )
        assert "differs from verified main revision" in str(caught.value)
        assert issuer.acquire_calls == 0
        assert transport.calls == []

    def test_linked_worktree_execution_and_cwd_refuse_before_credentials(
        self, tmp_path: Path
    ) -> None:
        repo = make_repo(tmp_path)
        worktree = tmp_path / "pr-worktree"
        _git(repo, "worktree", "add", "-b", "feature/pr", str(worktree))
        # Executing the command copy inside a linked worktree is refused.
        with pytest.raises(review_command.UnsafeCheckoutError):
            review_command.resolve_trusted_command(
                command_path=worktree / ".ai" / "tools" / "review_command.py",
                main_checkout=worktree,
                working_directory=worktree,
            )
        # Running the verified main copy from a PR worktree cwd is refused.
        with pytest.raises(review_command.UnsafeCheckoutError) as caught:
            review_command.resolve_trusted_command(
                command_path=repo / ".ai" / "tools" / "review_command.py",
                main_checkout=repo,
                working_directory=worktree,
            )
        assert "another checkout" in str(caught.value)

    def test_main_checkout_on_another_branch_refuses(self, tmp_path: Path) -> None:
        repo = make_repo(tmp_path)
        _git(repo, "checkout", "-b", "feature/not-main")
        with pytest.raises(review_command.UnsafeCheckoutError):
            trusted_for(repo)

    def test_executing_copy_outside_the_main_command_path_refuses(
        self, tmp_path: Path
    ) -> None:
        repo = make_repo(tmp_path)
        foreign = tmp_path / "foreign" / "review_command.py"
        foreign.parent.mkdir()
        shutil.copy2(repo / ".ai" / "tools" / "review_command.py", foreign)
        with pytest.raises(review_command.UnsafeCheckoutError):
            review_command.resolve_trusted_command(
                command_path=foreign,
                main_checkout=repo,
                working_directory=repo,
            )

    def test_modified_transport_module_refuses_before_credentials(
        self, tmp_path: Path
    ) -> None:
        repo = make_repo(tmp_path)
        with (repo / ".ai" / "tools" / "review_gh.py").open(
            "a", encoding="utf-8"
        ) as handle:
            handle.write("# tampered transport module\n")
        issuer = FakeIssuer()
        transport = scenario()
        with pytest.raises(review_command.UnsafeCheckoutError) as caught:
            review_command.run_preflight(
                PR_NUMBER,
                github=review_gh.ReviewGitHub(transport),
                issuer=issuer,
                environ={},
                clock=lambda: NOW,
                command_path=repo / ".ai" / "tools" / "review_command.py",
                working_directory=repo,
            )
        assert "differs from verified main revision" in str(caught.value)
        assert issuer.acquire_calls == 0
        assert transport.calls == []


# ---------------------------------------------------------------------------
# Allowlist and no arbitrary command/repo/endpoint forwarding
# ---------------------------------------------------------------------------


class TestAllowlistedOperations:
    def test_allowlist_accepts_only_fixed_review_operations(self) -> None:
        bearer = review_gh.AuthScheme.BEARER
        token = review_gh.AuthScheme.TOKEN
        allowed = [
            ("GET", "app", bearer),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/installation", bearer),
            ("POST", f"app/installations/{INSTALLATION_ID}/access_tokens", bearer),
            ("GET", "installation/repositories", token),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}", token),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main", token),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/compare/{MAIN_SHA}...{HEAD_SHA}",
                token,
            ),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/commits/{HEAD_SHA}"
                "/check-runs?per_page=100&page=1",
                token,
            ),
            ("POST", f"repos/{review_gh.REPO_FULL_NAME}/check-runs", token),
        ]
        for method, path, scheme in allowed:
            payload = {} if method == "POST" else None
            review_gh.validate_request(
                review_gh.GhRequest(method, path, payload, auth=scheme)
            )

    @pytest.mark.parametrize(
        "method, path, payload, scheme",
        [
            ("GET", "user", None, review_gh.AuthScheme.TOKEN),
            ("GET", "repos/manicko/other/pulls/12", None, review_gh.AuthScheme.TOKEN),
            (
                "GET",
                "https://evil.example/repos/manicko/mkobi",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            ("GET", "/repos/manicko/mkobi/pulls/12", None, review_gh.AuthScheme.TOKEN),
            ("GET", "repos/manicko/mkobi/pulls/0", None, review_gh.AuthScheme.TOKEN),
            (
                "GET",
                "../repos/manicko/mkobi/pulls/12",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "DELETE",
                "repos/manicko/mkobi/check-runs/1",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "PATCH",
                "repos/manicko/mkobi/check-runs/1",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "PUT",
                "repos/manicko/mkobi/pulls/12/merge",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "POST",
                "repos/manicko/mkobi/pulls/12/reviews",
                {},
                review_gh.AuthScheme.TOKEN,
            ),
            ("GET", "repos/manicko/mkobi/check-runs", None, review_gh.AuthScheme.TOKEN),
            ("GET", "app", {"unexpected": "payload"}, review_gh.AuthScheme.BEARER),
            (
                "POST",
                "repos/manicko/mkobi/check-runs",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "GET",
                "repos/manicko/mkobi/pulls/12?x=1",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
        ],
    )
    def test_allowlist_refuses_any_other_command_repo_or_endpoint(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None,
        scheme: object,
    ) -> None:
        with pytest.raises(review_gh.ForbiddenOperationError):
            review_gh.validate_request(
                review_gh.GhRequest(method, path, payload, auth=scheme)  # type: ignore[arg-type]
            )

    @pytest.mark.parametrize(
        "method, path, payload, scheme",
        [
            ("GET", "app", None, review_gh.AuthScheme.TOKEN),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/installation",
                None,
                review_gh.AuthScheme.TOKEN,
            ),
            (
                "POST",
                f"app/installations/{INSTALLATION_ID}/access_tokens",
                {},
                review_gh.AuthScheme.TOKEN,
            ),
            ("GET", "installation/repositories", None, review_gh.AuthScheme.BEARER),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}",
                None,
                review_gh.AuthScheme.BEARER,
            ),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main",
                None,
                review_gh.AuthScheme.BEARER,
            ),
            (
                "POST",
                f"repos/{review_gh.REPO_FULL_NAME}/check-runs",
                {},
                review_gh.AuthScheme.BEARER,
            ),
        ],
    )
    def test_review_allowlist_binds_each_path_to_its_authorization_scheme(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None,
        scheme: object,
    ) -> None:
        with pytest.raises(review_gh.ForbiddenOperationError):
            review_gh.validate_request(
                review_gh.GhRequest(method, path, payload, auth=scheme)  # type: ignore[arg-type]
            )

    def test_review_github_uses_only_fixed_allowlisted_paths(self) -> None:
        transport = scenario()
        github = review_gh.ReviewGitHub(transport)
        assert github.get_authenticated_app("jwt")["id"] == review_gh.APP_ID
        github.installation_repositories("token")
        github.pull_request("token", PR_NUMBER)
        github.main_branch_ref("token")
        github.compare_commits("token", MAIN_SHA, HEAD_SHA)
        runs = github.check_runs_page("token", HEAD_SHA, 1)
        github.create_check_run(
            "token", head_sha=HEAD_SHA, conclusion="success", summary="bounded"
        )
        assert all(
            call.path != "user" and "other" not in call.path for call in transport.calls
        )
        assert runs["total_count"] == len(review_gh.REQUIRED_CI_CONTEXTS)
        post_paths = [call.path for call in transport.calls if call.method == "POST"]
        assert post_paths == [f"repos/{review_gh.REPO_FULL_NAME}/check-runs"]
        bearer = review_gh.AuthScheme.BEARER
        token = review_gh.AuthScheme.TOKEN
        assert [(call.method, call.path, call.scheme) for call in transport.calls] == [
            ("GET", "app", bearer),
            ("GET", "installation/repositories", token),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}", token),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main", token),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/compare/{MAIN_SHA}...{HEAD_SHA}",
                token,
            ),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/commits/{HEAD_SHA}"
                "/check-runs?per_page=100&page=1",
                token,
            ),
            ("POST", f"repos/{review_gh.REPO_FULL_NAME}/check-runs", token),
        ]
        assert transport.calls[0].token == "jwt"
        assert all(call.token == "token" for call in transport.calls[1:])

    @pytest.mark.parametrize(
        "argv",
        [
            ["preflight", "--pr", "12", "--repo", "other/repo"],
            ["preflight", "--pr", "12", "--endpoint", "https://evil.example"],
            ["preflight", "--pr", "12", "--gh", "malicious-gh"],
            ["preflight", "--pr", "12", "--command", "whoami"],
            ["preflight", "--pr", "12", "--token", "ghp_forwarded"],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                HEAD_SHA,
                "--conclusion",
                "success",
                "--summary",
                "x",
                "--host",
                "evil",
            ],
            ["preflight", "--pr", "0"],
            ["preflight", "--pr", "abc"],
            ["enroll", "--app-id", "1"],
            ["unknown"],
        ],
    )
    def test_cli_accepts_no_arbitrary_command_repo_or_endpoint_arguments(
        self, argv: list[str]
    ) -> None:
        issuer = FakeIssuer()
        transport = scenario()
        code = review_command.main(
            argv,
            github=review_gh.ReviewGitHub(transport),
            issuer=issuer,
            environ={},
            clock=lambda: NOW,
        )
        assert code == 2
        assert issuer.acquire_calls == 0
        assert transport.calls == []

    @pytest.mark.parametrize(
        "argv",
        [
            ["publish", "--pr", "12", "--conclusion", "success", "--summary", "x"],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "",
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "abc",
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "a" * 39,
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "a" * 41,
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "g" * 40,
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
            [
                "publish",
                "--pr",
                "12",
                "--head-sha",
                "A" * 40,
                "--conclusion",
                "success",
                "--summary",
                "x",
            ],
        ],
    )
    def test_cli_refuses_a_missing_or_malformed_head_sha_before_credentials(
        self, argv: list[str]
    ) -> None:
        issuer = FakeIssuer()
        transport = scenario()
        code = review_command.main(
            argv,
            github=review_gh.ReviewGitHub(transport),
            issuer=issuer,
            environ={},
            clock=lambda: NOW,
        )
        assert code == 2
        assert issuer.acquire_calls == 0
        assert transport.calls == []


# ---------------------------------------------------------------------------
# Operation-local credential presence and cleanup
# ---------------------------------------------------------------------------


class FailingCleanupEnvironment(dict[str, str]):
    """Environment mapping whose credential cleanup always fails."""

    def pop(self, key: str, default: Any = None) -> str:
        if key == "GH_REVIEW_TOKEN":
            raise review_gh.CleanupError("credential environment cleanup failed")
        return super().pop(key, default)


class TestCredentialBoundary:
    def test_review_token_is_operation_local_and_absent_afterward(self) -> None:
        environ: MutableMapping[str, str] = {
            "GH_REVIEW_TOKEN": "ghp_ambient_review",
            "GH_TOKEN": "ghp_ambient",
            "GITHUB_TOKEN": "ghp_ambient_github",
            "KEEP": "value",
        }
        with review_command.CredentialBoundary(environ) as boundary:
            assert "GH_REVIEW_TOKEN" not in environ
            assert "GH_TOKEN" not in environ
            assert "GITHUB_TOKEN" not in environ
            boundary.bind(review_credentials.SecretString(FAKE_TOKEN))
            assert environ["GH_REVIEW_TOKEN"] == FAKE_TOKEN
            assert "GH_TOKEN" not in environ
            assert "GITHUB_TOKEN" not in environ
            assert boundary.review_token_present is True
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ
        assert "GITHUB_TOKEN" not in environ
        assert environ["KEEP"] == "value"

    def test_review_token_is_removed_when_the_operation_raises(self) -> None:
        environ: MutableMapping[str, str] = {}
        with pytest.raises(RuntimeError):
            with review_command.CredentialBoundary(environ) as boundary:
                boundary.bind(review_credentials.SecretString(FAKE_TOKEN))
                raise RuntimeError("operation failed")
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ

    def test_bind_outside_the_operation_refuses(self) -> None:
        boundary = review_command.CredentialBoundary({})
        with pytest.raises(review_gh.OperationRefusedError):
            boundary.bind(review_credentials.SecretString(FAKE_TOKEN))

    def test_environment_cleanup_failure_refuses_before_credentials(self) -> None:
        environ: MutableMapping[str, str] = FailingCleanupEnvironment(
            GH_REVIEW_TOKEN="ghp_ambient"
        )
        issuer = FakeIssuer()
        transport = scenario()
        with pytest.raises(review_gh.CleanupError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=issuer,
                environ=environ,
                clock=lambda: NOW,
                trusted=review_command.TrustedCommand(
                    command_path=Path("review_command.py"),
                    main_checkout=Path("."),
                    verified_revision="0" * 40,
                ),
            )
        assert issuer.acquire_calls == 0
        assert transport.calls == []


# ---------------------------------------------------------------------------
# Preflight (read-only) controls
# ---------------------------------------------------------------------------


def trusted_placeholder() -> Any:
    return review_command.TrustedCommand(
        command_path=Path("review_command.py"),
        main_checkout=Path("."),
        verified_revision="0" * 40,
    )


class TestPreflight:
    def test_preflight_positive_control_is_sanitized_and_read_only(self) -> None:
        transport = scenario()
        issuer = FakeIssuer()
        environ: MutableMapping[str, str] = {
            "GH_REVIEW_TOKEN": "ghp_ambient_review",
            "GH_TOKEN": "ghp_ambient",
        }
        report = review_command.run_preflight(
            PR_NUMBER,
            github=review_gh.ReviewGitHub(transport),
            issuer=issuer,
            environ=environ,
            clock=lambda: NOW,
            trusted=trusted_placeholder(),
        )
        assert issuer.acquire_calls == 1
        assert report["ready"] is True
        assert report["writes_performed"] is False
        assert report["app"]["id"] == review_gh.APP_ID
        assert report["repository"]["installation_repositories"] == ["manicko/mkobi"]
        assert report["pull_request"]["number"] == PR_NUMBER
        assert report["pull_request"]["head_sha"] == HEAD_SHA
        assert report["credential"]["token_present_in_operation"] is True
        assert report["credential"]["expires_at"].endswith("Z")
        serialized = json.dumps(report, sort_keys=True)
        assert FAKE_TOKEN not in serialized
        assert "ghp_" not in serialized
        assert all(call.method == "GET" for call in transport.calls)
        assert all(call.path != "user" for call in transport.calls)
        assert [call.path for call in transport.calls] == [
            "installation/repositories",
            f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}",
        ]
        assert all(call.token == FAKE_TOKEN for call in transport.calls)
        assert transport.clean_calls >= 1
        assert transport.closed is True
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ

    def test_preflight_unauthorized_target_reports_not_ready_without_write(
        self,
    ) -> None:
        transport = scenario(pull=default_pull(head_repo="fork/mkobi"))
        environ: MutableMapping[str, str] = {}
        report = review_command.run_preflight(
            PR_NUMBER,
            github=review_gh.ReviewGitHub(transport),
            issuer=FakeIssuer(),
            environ=environ,
            clock=lambda: NOW,
            trusted=trusted_placeholder(),
        )
        assert report["ready"] is False
        assert report["pull_request"]["target_authorized"] is False
        assert report["writes_performed"] is False
        assert "GH_REVIEW_TOKEN" not in environ

    def test_preflight_wrong_repository_scope_refuses(self) -> None:
        transport = scenario(
            repositories={
                "total_count": 2,
                "repositories": [
                    {"full_name": "manicko/mkobi"},
                    {"full_name": "manicko/other"},
                ],
            }
        )
        with pytest.raises(review_credentials.RepoScopeError):
            review_command.run_preflight(
                PR_NUMBER,
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any("/pulls/" in call.path for call in transport.calls)

    def test_preflight_invalid_token_refuses_without_fallback(self) -> None:
        transport = scenario(
            errors={
                "installation/repositories": review_gh.InvalidCredentialError(
                    "the GitHub API rejected the installed credential (HTTP 401)"
                )
            }
        )
        environ: MutableMapping[str, str] = {"GH_TOKEN": "ghp_ambient"}
        with pytest.raises(review_gh.InvalidCredentialError):
            review_command.run_preflight(
                PR_NUMBER,
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert all(call.token == FAKE_TOKEN for call in transport.calls)
        assert "ghp_ambient" not in {call.token for call in transport.calls}
        assert "GH_TOKEN" not in environ

    def test_preflight_missing_credential_names_missing_input(
        self, tmp_path: Path
    ) -> None:
        store = review_credentials.SecureCredentialStore(
            tmp_path / "empty", protector=FakeProtector()
        )
        transport = scenario()
        with pytest.raises(review_credentials.MissingInputError):
            review_command.run_preflight(
                PR_NUMBER,
                github=review_gh.ReviewGitHub(transport),
                issuer=review_credentials.AppIssuer(store, clock=lambda: NOW),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert transport.calls == []


# ---------------------------------------------------------------------------
# Publication (560 checks preserved) controls
# ---------------------------------------------------------------------------


class TestPublish:
    def test_publish_success_positive_control_preserves_publication_checks(
        self,
    ) -> None:
        transport = scenario()
        environ: MutableMapping[str, str] = {"GH_TOKEN": "ghp_ambient"}
        result = review_command.run_publish(
            PR_NUMBER,
            HEAD_SHA,
            "success",
            "Verdict: approve. Required CI is green on " + HEAD_SHA,
            github=review_gh.ReviewGitHub(transport),
            issuer=FakeIssuer(),
            environ=environ,
            clock=lambda: NOW,
            trusted=trusted_placeholder(),
        )
        assert result["published"] is True
        assert result["app_id"] == review_gh.APP_ID
        assert result["name"] == review_gh.CHECK_NAME == "agent-review"
        assert result["head_sha"] == HEAD_SHA
        assert result["conclusion"] == "success"
        assert result["writes_performed"] is True
        serialized = json.dumps(result, sort_keys=True)
        assert FAKE_TOKEN not in serialized
        paths = [(call.method, call.path) for call in transport.calls]
        assert paths == [
            ("GET", "installation/repositories"),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}"),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main"),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/compare/{MAIN_SHA}...{HEAD_SHA}",
            ),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/commits/{HEAD_SHA}"
                "/check-runs?per_page=100&page=1",
            ),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}"),
            ("POST", f"repos/{review_gh.REPO_FULL_NAME}/check-runs"),
        ]
        body = transport.calls[-1].payload
        assert body == {
            "name": "agent-review",
            "head_sha": HEAD_SHA,
            "status": "completed",
            "conclusion": "success",
            "output": {
                "title": review_command.CHECK_TITLE,
                "summary": "Verdict: approve. Required CI is green on " + HEAD_SHA,
            },
        }
        # Process cleanup was asserted before the only write, and the child was closed.
        last_post_index = max(
            index
            for index, event in enumerate(transport.events)
            if event[:1] == ("run",) and event[1] == "POST"
        )
        assert any(
            event == ("assert_clean",) for event in transport.events[:last_post_index]
        )
        assert transport.closed is True
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ

    def test_publish_failure_conclusion_positive_control(self) -> None:
        transport = scenario()
        result = review_command.run_publish(
            PR_NUMBER,
            HEAD_SHA,
            "failure",
            "Blocking finding: required CI failed.",
            github=review_gh.ReviewGitHub(transport),
            issuer=FakeIssuer(),
            environ={},
            clock=lambda: NOW,
            trusted=trusted_placeholder(),
        )
        assert result["published"] is True
        assert result["conclusion"] == "failure"
        body = transport.calls[-1].payload
        assert body is not None and body["conclusion"] == "failure"

    def test_publish_refuses_moved_head_without_publishing(self) -> None:
        transport = scenario(
            pull_responses=[
                default_pull(head_sha=HEAD_SHA),
                default_pull(head_sha=MOVED_SHA),
            ]
        )
        environ: MutableMapping[str, str] = {}
        with pytest.raises(review_command.HeadMovedError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )
        assert "GH_REVIEW_TOKEN" not in environ

    @pytest.mark.parametrize(
        "mutation",
        [
            lambda payload: _drop_context(payload, "ci-config"),
            lambda payload: _set_context(payload, "ci-config", conclusion="failure"),
            lambda payload: _set_context(payload, "ci-config", status="in_progress"),
            lambda payload: _set_context(payload, "ci-config", conclusion="skipped"),
            lambda payload: _set_context(payload, "ci-config", conclusion="cancelled"),
            lambda payload: _set_context(payload, "ci-config", head_sha=MOVED_SHA),
            lambda payload: _set_context(payload, "ci-config", app_id=999),
            lambda payload: _set_context(payload, "ci-config", app_id=None),
            lambda payload: _append_latest_failure(payload, "ci-config"),
        ],
    )
    def test_publish_refuses_failed_or_missing_required_ci(self, mutation: Any) -> None:
        payload = default_check_runs()
        mutation(payload)
        transport = scenario(check_runs=payload)
        with pytest.raises(review_command.RequiredCheckError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any(
            call.path.endswith("/check-runs") and call.method == "POST"
            for call in transport.calls
        )

    @pytest.mark.parametrize(
        "pull",
        [
            default_pull(base_ref="develop"),
            default_pull(base_repo="other/repo"),
            default_pull(head_repo="fork/mkobi"),
            default_pull(state="closed"),
            default_pull(merged=True),
            default_pull(head_sha="not-a-sha"),
            default_pull(number=99),
        ],
    )
    def test_publish_refuses_unauthorized_target(self, pull: dict[str, object]) -> None:
        transport = scenario(pull=pull)
        with pytest.raises((
            review_command.UnauthorizedTargetError,
            review_gh.ProtocolError,
        )):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )

    @pytest.mark.parametrize(
        "comparison",
        [
            {
                "status": "diverged",
                "base_commit": {"sha": MAIN_SHA},
                "merge_base_commit": {"sha": MAIN_SHA},
            },
            {
                "status": "behind",
                "base_commit": {"sha": MAIN_SHA},
                "merge_base_commit": {"sha": MAIN_SHA},
            },
            {
                "status": "identical",
                "base_commit": {"sha": MAIN_SHA},
                "merge_base_commit": {"sha": MAIN_SHA},
            },
            {
                "status": "ahead",
                "base_commit": {"sha": MAIN_SHA},
                "merge_base_commit": {"sha": MOVED_SHA},
            },
        ],
    )
    def test_publish_refuses_branch_that_is_not_up_to_date(
        self, comparison: dict[str, object]
    ) -> None:
        transport = scenario(compare=comparison)
        with pytest.raises(review_command.UpToDateError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )

    @pytest.mark.parametrize(
        "created",
        [
            {
                "id": 1,
                "name": "agent-review",
                "head_sha": HEAD_SHA,
                "status": "completed",
                "conclusion": "success",
                "app": {"id": 999},
            },
            {
                "id": 1,
                "name": "other-check",
                "head_sha": HEAD_SHA,
                "status": "completed",
                "conclusion": "success",
                "app": {"id": 6375994},
            },
            {
                "id": 1,
                "name": "agent-review",
                "head_sha": MOVED_SHA,
                "status": "completed",
                "conclusion": "success",
                "app": {"id": 6375994},
            },
            {
                "id": 1,
                "name": "agent-review",
                "head_sha": HEAD_SHA,
                "status": "completed",
                "conclusion": "failure",
                "app": {"id": 6375994},
            },
            {
                "id": 1,
                "name": "agent-review",
                "head_sha": HEAD_SHA,
                "status": "queued",
                "conclusion": None,
                "app": {"id": 6375994},
            },
        ],
    )
    def test_publish_refuses_a_result_without_app_name_and_sha_proof(
        self, created: dict[str, object]
    ) -> None:
        transport = scenario(created=created)
        with pytest.raises(review_command.PublicationVerificationError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ={},
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )

    def test_publish_refuses_an_expired_token_before_publishing(self) -> None:
        transport = scenario()
        issuer = FakeIssuer(issued=issued_token(expires_at=NOW + timedelta(seconds=10)))
        environ: MutableMapping[str, str] = {}
        with pytest.raises(review_gh.InvalidCredentialError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=issuer,
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert transport.calls == []
        assert "GH_REVIEW_TOKEN" not in environ

    def test_publish_refuses_failed_cleanup_before_publishing(self) -> None:
        transport = scenario(
            clean_error=review_gh.CleanupError("the approved gh child is still running")
        )
        environ: MutableMapping[str, str] = {}
        with pytest.raises(review_gh.CleanupError):
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )
        assert "GH_REVIEW_TOKEN" not in environ
        assert transport.closed is True

    def test_publish_refuses_summary_containing_the_operation_token(self) -> None:
        transport = scenario()
        environ: MutableMapping[str, str] = {}
        with pytest.raises(review_gh.OperationRefusedError) as caught:
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                f"summary leaked {FAKE_TOKEN}",
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert FAKE_TOKEN not in str(caught.value)
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )
        assert "GH_REVIEW_TOKEN" not in environ

    def test_publish_refuses_unbounded_or_missing_summary_before_credentials(
        self,
    ) -> None:
        for summary in ("", "   ", "x" * (review_command.MAX_SUMMARY_LENGTH + 1)):
            issuer = FakeIssuer()
            transport = scenario()
            with pytest.raises(review_command.UsageError):
                review_command.run_publish(
                    PR_NUMBER,
                    HEAD_SHA,
                    "success",
                    summary,
                    github=review_gh.ReviewGitHub(transport),
                    issuer=issuer,
                    environ={},
                    clock=lambda: NOW,
                    trusted=trusted_placeholder(),
                )
            assert issuer.acquire_calls == 0
            assert transport.calls == []

    def test_publish_binds_the_verdict_to_the_reviewed_head_sha(self) -> None:
        transport = scenario(
            pull=default_pull(head_sha=REVIEWED_SHA),
            check_runs=default_check_runs(head_sha=REVIEWED_SHA),
            created=lambda payload: {
                "id": 7002,
                "name": review_gh.CHECK_NAME,
                "head_sha": REVIEWED_SHA,
                "status": "completed",
                "conclusion": payload.get("conclusion") if payload else "success",
                "app": {"id": review_gh.APP_ID},
            },
        )
        environ: MutableMapping[str, str] = {"GH_TOKEN": "ghp_ambient"}
        result = review_command.run_publish(
            PR_NUMBER,
            REVIEWED_SHA,
            "success",
            "Verdict: approve. Required CI is green on " + REVIEWED_SHA,
            github=review_gh.ReviewGitHub(transport),
            issuer=FakeIssuer(),
            environ=environ,
            clock=lambda: NOW,
            trusted=trusted_placeholder(),
        )
        assert result["published"] is True
        assert result["head_sha"] == REVIEWED_SHA
        assert result["conclusion"] == "success"
        assert result["writes_performed"] is True
        paths = [(call.method, call.path) for call in transport.calls]
        assert paths == [
            ("GET", "installation/repositories"),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}"),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/git/ref/heads/main"),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/compare/{MAIN_SHA}...{REVIEWED_SHA}",
            ),
            (
                "GET",
                f"repos/{review_gh.REPO_FULL_NAME}/commits/{REVIEWED_SHA}"
                "/check-runs?per_page=100&page=1",
            ),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}"),
            ("POST", f"repos/{review_gh.REPO_FULL_NAME}/check-runs"),
        ]
        body = transport.calls[-1].payload
        assert body is not None and body["head_sha"] == REVIEWED_SHA
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ

    @pytest.mark.parametrize(
        "head_sha",
        ["", "   ", "abc", "a" * 39, "a" * 41, "A" * 40, "g" * 40, "a" * 40 + "\n"],
    )
    def test_publish_refuses_a_missing_or_malformed_head_sha_before_credentials(
        self, head_sha: str
    ) -> None:
        issuer = FakeIssuer()
        transport = scenario()
        environ: MutableMapping[str, str] = {"GH_TOKEN": "ghp_ambient"}
        with pytest.raises(review_command.UsageError) as caught:
            review_command.run_publish(
                PR_NUMBER,
                head_sha,
                "success",
                "bounded summary",
                github=review_gh.ReviewGitHub(transport),
                issuer=issuer,
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        assert "head-sha" in str(caught.value)
        assert issuer.acquire_calls == 0
        assert transport.calls == []
        assert "GH_REVIEW_TOKEN" not in environ

    def test_publish_refuses_a_head_sha_that_differs_from_the_pull_request_head(
        self,
    ) -> None:
        transport = scenario()
        environ: MutableMapping[str, str] = {"GH_TOKEN": "ghp_ambient"}
        with pytest.raises(review_command.HeadShaMismatchError) as caught:
            review_command.run_publish(
                PR_NUMBER,
                REVIEWED_SHA,
                "success",
                "Verdict: approve for " + REVIEWED_SHA,
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        message = str(caught.value)
        assert REVIEWED_SHA in message
        assert HEAD_SHA in message
        assert [call.path for call in transport.calls] == [
            "installation/repositories",
            f"repos/{review_gh.REPO_FULL_NAME}/pulls/{PR_NUMBER}",
        ]
        assert not any(
            call.method == "POST" and call.path.endswith("/check-runs")
            for call in transport.calls
        )
        assert "GH_REVIEW_TOKEN" not in environ
        assert "GH_TOKEN" not in environ

    def test_publish_refuses_a_reviewed_sha_the_pull_request_head_moved_past(
        self,
    ) -> None:
        transport = scenario(pull=default_pull(head_sha=MOVED_SHA))
        environ: MutableMapping[str, str] = {}
        with pytest.raises(review_command.HeadShaMismatchError) as caught:
            review_command.run_publish(
                PR_NUMBER,
                HEAD_SHA,
                "success",
                "Verdict: approve. Required CI is green on " + HEAD_SHA,
                github=review_gh.ReviewGitHub(transport),
                issuer=FakeIssuer(),
                environ=environ,
                clock=lambda: NOW,
                trusted=trusted_placeholder(),
            )
        message = str(caught.value)
        assert HEAD_SHA in message
        assert MOVED_SHA in message
        assert all(call.method == "GET" for call in transport.calls)
        assert not any(call.path.endswith("/check-runs") for call in transport.calls)
        assert "GH_REVIEW_TOKEN" not in environ


class TestEnrollmentCommand:
    def test_enroll_writes_sanitized_result_without_the_key(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        store = review_credentials.SecureCredentialStore(
            tmp_path / "store", protector=FakeProtector()
        )
        result = review_command.run_enroll(
            fake_pem, store=store, trusted=trusted_placeholder()
        )
        assert result["enrolled"] is True
        assert result["app_id"] == review_gh.APP_ID
        assert result["key_printed"] is False
        serialized = json.dumps(result, sort_keys=True)
        assert "BEGIN" not in serialized
        assert fake_pem not in serialized
        assert store.load().private_key_pem.reveal() == fake_pem
        with pytest.raises(review_credentials.EnrollmentRefusedError):
            review_command.run_enroll(
                fake_pem, store=store, trusted=trusted_placeholder()
            )


# ---------------------------------------------------------------------------
# Real subprocess child: gh token env isolation and failure handling
# ---------------------------------------------------------------------------


def _child_shim(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "stub_gh.py"
    script.write_text(body, encoding="utf-8")
    return script


class TestSubprocessGhTransport:
    def test_gh_child_gets_only_operation_gh_token_and_no_secret_in_argv(
        self, tmp_path: Path
    ) -> None:
        shim = _child_shim(
            tmp_path,
            """
import json, os, sys
argv = sys.argv[1:]
token = os.environ.get("GH_TOKEN", "")
stdin_text = sys.stdin.read() if "--input" in argv else ""
probe = {
    "argv": argv,
    "token_match": token == json.loads(open(sys.argv[0] + ".cfg", encoding="utf-8").read())["token"],
    "gh_review_present": "GH_REVIEW_TOKEN" in os.environ,
    "github_present": "GITHUB_TOKEN" in os.environ,
    "token_in_argv": bool(token) and any(token in arg for arg in argv),
    "gh_host": os.environ.get("GH_HOST"),
    "stdin": stdin_text,
}
print(json.dumps(probe))
""",
        )
        (Path(str(shim) + ".cfg")).write_text(
            json.dumps({"token": FAKE_TOKEN}), encoding="utf-8"
        )
        endpoint = app_jwt_endpoint()
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, str(shim)),
            timeout_seconds=20,
            environ={
                "PATH": os.environ.get("PATH", ""),
                "GH_TOKEN": "ghp_ambient",
                "GH_REVIEW_TOKEN": "ghp_ambient_review",
                "GITHUB_TOKEN": "ghp_ambient_github",
            },
            https_connection_factory=endpoint.connection,
        )
        result = transport.run(
            review_gh.GhRequest(
                "POST", "repos/manicko/mkobi/check-runs", {"name": "agent-review"}
            ),
            FAKE_TOKEN,
        )
        probe = json.loads(result.stdout)
        assert probe["token_match"] is True
        assert probe["gh_review_present"] is False
        assert probe["github_present"] is False
        assert probe["token_in_argv"] is False
        assert probe["gh_host"] == "github.com"
        assert "--method" in probe["argv"]
        assert "POST" in probe["argv"]
        assert "repos/manicko/mkobi/check-runs" in probe["argv"]
        assert json.loads(probe["stdin"]) == {"name": "agent-review"}
        assert FAKE_TOKEN not in json.dumps(result.stdout).replace(
            '"token_match": true', ""
        )
        assert endpoint.calls == []
        transport.assert_clean()
        transport.close()

    def test_gh_child_http_401_is_an_invalid_credential_without_fallback(
        self, tmp_path: Path
    ) -> None:
        shim = _child_shim(
            tmp_path,
            """
import sys
sys.stderr.write("gh: Bad credentials (HTTP 401)\\n")
sys.exit(1)
""",
        )
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, str(shim)),
            timeout_seconds=20,
            environ={"PATH": os.environ.get("PATH", ""), "GH_TOKEN": "ghp_ambient"},
        )
        with pytest.raises(review_gh.InvalidCredentialError) as caught:
            transport.run(
                review_gh.GhRequest("GET", "installation/repositories"), FAKE_TOKEN
            )
        assert FAKE_TOKEN not in str(caught.value)
        transport.close()

    def test_gh_child_timeout_is_killed_and_fails_closed(self, tmp_path: Path) -> None:
        shim = _child_shim(
            tmp_path,
            """
import time
time.sleep(15)
""",
        )
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, str(shim)),
            timeout_seconds=1.0,
            environ={"PATH": os.environ.get("PATH", "")},
        )
        with pytest.raises(review_gh.ChildTimeoutError):
            transport.run(
                review_gh.GhRequest("GET", "installation/repositories"), FAKE_TOKEN
            )
        transport.assert_clean()
        transport.close()


class TestAppJwtBearerTransport:
    def test_bearer_transport_sends_bearer_authorization_header_to_the_fixed_host(
        self,
    ) -> None:
        endpoint = app_jwt_endpoint()
        transport = app_jwt_transport(endpoint)
        github = review_gh.ReviewGitHub(transport)
        assert github.get_authenticated_app(FAKE_JWT)["id"] == review_gh.APP_ID
        installation = github.get_repository_installation(FAKE_JWT)
        assert installation["id"] == INSTALLATION_ID
        minted = github.mint_installation_token(FAKE_JWT, INSTALLATION_ID)
        assert minted["token"] == FAKE_TOKEN
        assert [(call.method, call.url) for call in endpoint.calls] == [
            ("GET", "/app"),
            ("GET", f"/repos/{review_gh.REPO_FULL_NAME}/installation"),
            ("POST", f"/app/installations/{INSTALLATION_ID}/access_tokens"),
        ]
        for call in endpoint.calls:
            assert call.headers["Authorization"] == f"Bearer {FAKE_JWT}"
            assert not call.headers["Authorization"].startswith("token ")
            assert call.headers["Accept"] == "application/vnd.github+json"
            assert call.headers["X-GitHub-Api-Version"] == "2022-11-28"
            assert call.headers["User-Agent"] == "mkobi-agent-review"
        assert "Content-Type" not in endpoint.calls[0].headers
        assert "Content-Type" not in endpoint.calls[1].headers
        assert endpoint.calls[0].body is None
        assert endpoint.calls[1].body is None
        assert endpoint.calls[2].headers["Content-Type"] == "application/json"
        assert json.loads((endpoint.calls[2].body or b"").decode("utf-8")) == {
            "repositories": ["mkobi"],
            "permissions": {
                "checks": "write",
                "contents": "read",
                "pull_requests": "read",
            },
        }
        assert endpoint.close_calls == 3
        transport.assert_clean()
        transport.close()

    def test_default_https_connection_context_disables_key_logging_with_verification(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        negative_path = tmp_path / "tls-keylog-567-negative.log"
        transport_path = tmp_path / "tls-keylog-567-transport.log"
        monkeypatch.setenv("SSLKEYLOGFILE", str(negative_path))
        # Negative control: under an inherited SSLKEYLOGFILE the stdlib default
        # context enables TLS session key logging and writes to that file.
        default_context = ssl.create_default_context()
        assert default_context.keylog_filename == str(negative_path)
        assert negative_path.exists()
        monkeypatch.setenv("SSLKEYLOGFILE", str(transport_path))
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, "-c", "import sys; sys.exit(97)"),
            timeout_seconds=5.0,
            environ={"PATH": ""},
        )
        connection = transport._default_https_connection()
        try:
            context = connection._context
            assert context.keylog_filename is None
            assert context.verify_mode == ssl.CERT_REQUIRED
            assert context.check_hostname is True
            assert context.get_ca_certs()
            assert context.verify_mode == default_context.verify_mode
            assert context.check_hostname == default_context.check_hostname
            # The production context carries the same-interpreter stdlib default
            # verify flags plus the two stricter X.509 flags (Python 3.13 adds
            # them to create_default_context(), 3.12 does not).
            expected_flags = (
                default_context.verify_flags
                | ssl.VERIFY_X509_PARTIAL_CHAIN
                | ssl.VERIFY_X509_STRICT
            )
            assert context.verify_flags == expected_flags
            # Meaningful on both interpreters: a context missing either
            # stricter flag fails the same comparison.
            bare_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            assert bare_context.verify_flags != expected_flags
            for stricter_flag in (
                ssl.VERIFY_X509_PARTIAL_CHAIN,
                ssl.VERIFY_X509_STRICT,
            ):
                lacking = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                lacking.verify_flags = expected_flags & ~stricter_flag
                assert lacking.verify_flags != expected_flags
            assert context.options == default_context.options
            assert context.get_ciphers() == default_context.get_ciphers()
            assert len(context.get_ca_certs()) == len(default_context.get_ca_certs())
            assert connection.host == "api.github.com"
            assert connection.timeout == 5.0
        finally:
            connection.close()
        assert not transport_path.exists()
        transport.close()

    def test_app_jwt_transport_builds_its_tls_context_without_key_logging(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        negative_path = tmp_path / "tls-keylog-567-negative.log"
        transport_path = tmp_path / "tls-keylog-567-transport.log"
        monkeypatch.setenv("SSLKEYLOGFILE", str(negative_path))
        default_context = ssl.create_default_context()
        assert default_context.keylog_filename == str(negative_path)
        assert negative_path.exists()
        monkeypatch.setenv("SSLKEYLOGFILE", str(transport_path))
        captured: list[Any] = []

        class CaptureHttpsConnection:
            def __init__(
                self,
                host: str,
                *,
                timeout: float | None = None,
                context: ssl.SSLContext | None = None,
                **_kwargs: object,
            ) -> None:
                self.host = host
                self.timeout = timeout
                self.context = context
                self.requests: list[
                    tuple[str, str, Mapping[str, str], bytes | None]
                ] = []
                self.closed = False
                self._response: FakeHttpsResponse | None = None
                captured.append(self)

            def request(
                self,
                method: str,
                url: str,
                body: bytes | None = None,
                headers: Mapping[str, str] | None = None,
            ) -> None:
                self.requests.append((method, url, dict(headers or {}), body))
                self._response = FakeHttpsResponse(
                    200,
                    json.dumps({
                        "id": review_gh.APP_ID,
                        "slug": "mkobot-review",
                    }).encode("utf-8"),
                )

            def getresponse(self) -> FakeHttpsResponse:
                assert self._response is not None
                return self._response

            def close(self) -> None:
                self.closed = True

        monkeypatch.setattr(
            review_gh.http.client, "HTTPSConnection", CaptureHttpsConnection
        )
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, "-c", "import sys; sys.exit(97)"),
            timeout_seconds=5.0,
            environ={"PATH": ""},
        )
        github = review_gh.ReviewGitHub(transport)
        assert github.get_authenticated_app(FAKE_JWT)["id"] == review_gh.APP_ID
        assert len(captured) == 1
        connection = captured[0]
        assert connection.host == "api.github.com"
        assert connection.timeout == 5.0
        context = connection.context
        assert isinstance(context, ssl.SSLContext)
        assert context.keylog_filename is None
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True
        assert context.get_ca_certs()
        assert connection.requests == [
            (
                "GET",
                "/app",
                {
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "mkobi-agent-review",
                    "Authorization": f"Bearer {FAKE_JWT}",
                },
                None,
            )
        ]
        assert connection.closed is True
        assert not transport_path.exists()
        transport.close()

    def test_issuer_acquire_sends_bearer_app_jwt_on_all_three_requests(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        endpoint = app_jwt_endpoint()
        transport = app_jwt_transport(endpoint)
        github = review_gh.ReviewGitHub(transport)
        store = review_credentials.SecureCredentialStore(
            tmp_path / "store", protector=FakeProtector()
        )
        store.enroll(fake_pem)
        issued = review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(github)
        assert issued.token.reveal() == FAKE_TOKEN
        assert [(call.method, call.url) for call in endpoint.calls] == [
            ("GET", "/app"),
            ("GET", f"/repos/{review_gh.REPO_FULL_NAME}/installation"),
            ("POST", f"/app/installations/{INSTALLATION_ID}/access_tokens"),
        ]
        headers = [call.headers["Authorization"] for call in endpoint.calls]
        assert all(header.startswith("Bearer ") for header in headers)
        assert not any(header.startswith("token ") for header in headers)
        assert all(FAKE_TOKEN not in header for header in headers)
        tokens = [header.split(" ", 1)[1] for header in headers]
        assert len(set(tokens)) == 1
        jwt_token = tokens[0]
        assert jwt_token.count(".") == 2
        assert jwt_token != FAKE_TOKEN
        claims = _jwt_claims(jwt_token)
        assert claims["iss"] == "6375994"
        assert 0 < int(claims["exp"]) - int(claims["iat"]) <= 600
        assert jwt_token not in repr(issued)
        assert jwt_token not in str(issued)
        assert json.dumps(issued.permissions, sort_keys=True).count(".") == 0
        assert endpoint.close_calls == 3
        transport.close()

    def test_app_jwt_401_on_first_app_read_fails_closed_without_fallback(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        endpoint = app_jwt_endpoint({
            ("GET", "/app"): (401, b'{"message": "Bad credentials"}')
        })
        transport = app_jwt_transport(endpoint)
        github = review_gh.ReviewGitHub(transport)
        store = review_credentials.SecureCredentialStore(
            tmp_path / "store", protector=FakeProtector()
        )
        store.enroll(fake_pem)
        with pytest.raises(review_gh.InvalidCredentialError) as caught:
            review_credentials.AppIssuer(store, clock=lambda: NOW).acquire(github)
        message = str(caught.value)
        assert "HTTP 401" in message
        assert "no fallback" in message
        assert "Bad credentials" not in message
        assert [(call.method, call.url) for call in endpoint.calls] == [("GET", "/app")]
        header = endpoint.calls[0].headers["Authorization"]
        assert header.startswith("Bearer ")
        assert header.split(" ", 1)[1] != FAKE_TOKEN
        assert endpoint.close_calls == 1
        transport.close()

    @pytest.mark.parametrize(
        "status, error_type",
        [
            (403, review_gh.ForbiddenOperationError),
            (404, review_gh.OperationRefusedError),
            (500, review_gh.OperationRefusedError),
        ],
    )
    def test_app_jwt_http_failure_is_a_sanitized_typed_refusal(
        self, status: int, error_type: type[Exception]
    ) -> None:
        marker = "body-marker-566-never-echo"
        endpoint = app_jwt_endpoint({
            ("GET", "/app"): (status, json.dumps({"message": marker}).encode("utf-8"))
        })
        transport = app_jwt_transport(endpoint)
        with pytest.raises(error_type) as caught:
            review_gh.ReviewGitHub(transport).get_authenticated_app(FAKE_JWT)
        message = str(caught.value)
        assert marker not in message
        assert FAKE_JWT not in message
        assert "no fallback" in message
        assert endpoint.close_calls == 1

    def test_app_jwt_timeout_is_bounded_and_fails_closed(self) -> None:
        endpoint = app_jwt_endpoint({("GET", "/app"): TimeoutError("timed out")})
        transport = app_jwt_transport(endpoint)
        with pytest.raises(review_gh.RequestTimeoutError) as caught:
            review_gh.ReviewGitHub(transport).get_authenticated_app(FAKE_JWT)
        message = str(caught.value)
        assert "bounded timeout" in message
        assert FAKE_JWT not in message
        assert endpoint.calls[0].url == "/app"
        assert endpoint.close_calls == 1

    def test_app_jwt_connection_failure_is_a_sanitized_refusal(self) -> None:
        endpoint = app_jwt_endpoint({("GET", "/app"): OSError("socket-boom-marker")})
        transport = app_jwt_transport(endpoint)
        with pytest.raises(review_gh.OperationRefusedError) as caught:
            review_gh.ReviewGitHub(transport).get_authenticated_app(FAKE_JWT)
        message = str(caught.value)
        assert "socket-boom-marker" not in message
        assert FAKE_JWT not in message
        assert endpoint.close_calls == 1

    @pytest.mark.parametrize("body", [b"", b"not-json", b"[]"])
    def test_app_jwt_empty_or_non_object_response_is_a_protocol_error(
        self, body: bytes
    ) -> None:
        endpoint = app_jwt_endpoint({("GET", "/app"): (200, body)})
        transport = app_jwt_transport(endpoint)
        with pytest.raises(review_gh.ProtocolError):
            review_gh.ReviewGitHub(transport).get_authenticated_app(FAKE_JWT)

    def test_bearer_request_outside_the_allowlist_or_without_token_is_refused(
        self,
    ) -> None:
        endpoint = app_jwt_endpoint()
        transport = app_jwt_transport(endpoint)
        with pytest.raises(review_gh.ForbiddenOperationError):
            transport.run(
                review_gh.GhRequest("GET", "user", auth=review_gh.AuthScheme.BEARER),
                FAKE_JWT,
            )
        with pytest.raises(review_gh.ForbiddenOperationError):
            transport.run(review_gh.GhRequest("GET", "app"), FAKE_JWT)
        with pytest.raises(review_gh.ForbiddenOperationError):
            transport.run(
                review_gh.GhRequest(
                    "POST",
                    f"repos/{review_gh.REPO_FULL_NAME}/check-runs",
                    {"name": "agent-review"},
                    auth=review_gh.AuthScheme.BEARER,
                ),
                FAKE_JWT,
            )
        with pytest.raises(review_gh.InvalidCredentialError):
            transport.run(
                review_gh.GhRequest("GET", "app", auth=review_gh.AuthScheme.BEARER),
                "",
            )
        assert endpoint.calls == []
        assert endpoint.close_calls == 0


# ---------------------------------------------------------------------------
# Isolated Windows shell CLI end-to-end with a mocked gh child
# ---------------------------------------------------------------------------


STUB_GH_SOURCE = r"""
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
SCENARIO = json.loads((BASE / "scenario.json").read_text(encoding="utf-8"))
ARGV = sys.argv[1:]
METHOD = "GET"
PATH = ""
FIELDS = []
HAS_INPUT = False
index = 0
while index < len(ARGV):
    item = ARGV[index]
    if item == "api":
        index += 1
        continue
    if item == "--method":
        METHOD = ARGV[index + 1]
        index += 2
        continue
    if item == "--input":
        HAS_INPUT = True
        index += 2
        continue
    if item in {"-f", "--raw-field"}:
        FIELDS.append(ARGV[index + 1])
        index += 2
        continue
    PATH = item
    index += 1
if FIELDS:
    PATH = PATH + "?" + "&".join(FIELDS)

PAYLOAD = None
if HAS_INPUT:
    raw = sys.stdin.read()
    PAYLOAD = json.loads(raw) if raw.strip() else None

TOKEN = os.environ.get("GH_TOKEN", "")
EXPECTED = SCENARIO.get("installation_token", "")
AMBIENT = SCENARIO.get("ambient_token", "")

record = {
    "method": METHOD,
    "path": PATH,
    "payload": PAYLOAD,
    "gh_token_present": bool(TOKEN),
    "token_is_jwt": bool(TOKEN) and TOKEN.count(".") == 2,
    "token_matches_installation": TOKEN == EXPECTED,
    "gh_review_token_present": "GH_REVIEW_TOKEN" in os.environ,
    "github_token_present": "GITHUB_TOKEN" in os.environ,
    "ambient_token_used": bool(AMBIENT) and TOKEN == AMBIENT,
    "token_in_argv": bool(TOKEN) and any(TOKEN in arg for arg in ARGV),
    "gh_host": os.environ.get("GH_HOST"),
}
with (BASE / "calls.jsonl").open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(record, sort_keys=True) + "\n")

for rule in SCENARIO.get("fail", []):
    if rule.get("method", METHOD) == METHOD and PATH.startswith(rule["path_prefix"]):
        sys.stderr.write("gh: " + rule.get("message", "failure") + "\n")
        sys.exit(1)

for rule in SCENARIO.get("responses", []):
    if rule["method"] != METHOD:
        continue
    if rule.get("path") == PATH:
        sys.stdout.write(json.dumps(rule["response"]))
        sys.exit(0)
    if rule.get("prefix") and PATH.startswith(rule["prefix"]):
        sys.stdout.write(json.dumps(rule["response"]))
        sys.exit(0)

sys.stderr.write("gh: unexpected mocked request\n")
sys.exit(1)
"""


def _windows_cli_environment(
    tmp_path: Path, *, extra: Mapping[str, str] | None = None
) -> tuple[dict[str, str], Path]:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    stub = bin_dir / "stub_gh.py"
    stub.write_text(STUB_GH_SOURCE, encoding="utf-8")
    launcher = bin_dir / "gh.cmd"
    launcher.write_text(
        f'@echo off\r\n"{sys.executable}" "{stub}" %*\r\n@exit /b %ERRORLEVEL%\r\n',
        encoding="utf-8",
    )
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        if key.upper().startswith("GH_") or key.upper() in {
            "GITHUB_TOKEN",
            "GITHUB_HOST",
        }:
            continue
        env[key] = value
    env["USERPROFILE"] = str(home)
    env["HOME"] = str(home)
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    if extra:
        env.update(extra)
    return env, home


def _write_cli_scenario(bin_dir: Path, **overrides: Any) -> dict[str, Any]:
    live_expiry = datetime.now(UTC) + timedelta(hours=1)
    token_response = {
        "token": FAKE_TOKEN,
        "expires_at": live_expiry.isoformat().replace("+00:00", "Z"),
        "permissions": {
            "checks": "write",
            "contents": "read",
            "pull_requests": "read",
            "metadata": "read",
        },
        "repositories": [{"full_name": "manicko/mkobi", "id": 99}],
        "repository_selection": "selected",
    }
    responses = [
        {
            "method": "GET",
            "path": "installation/repositories",
            "response": default_repositories(),
        },
        {
            "method": "GET",
            "path": f"repos/manicko/mkobi/pulls/{PR_NUMBER}",
            "response": default_pull(),
        },
        {
            "method": "GET",
            "path": "repos/manicko/mkobi/git/ref/heads/main",
            "response": default_main_ref(),
        },
        {
            "method": "GET",
            "prefix": "repos/manicko/mkobi/compare/",
            "response": default_compare(),
        },
        {
            "method": "GET",
            "prefix": "repos/manicko/mkobi/commits/",
            "response": default_check_runs(),
        },
        {
            "method": "POST",
            "path": "repos/manicko/mkobi/check-runs",
            "response": default_created({"conclusion": "success"}),
        },
    ]
    https_responses = [
        {
            "method": "GET",
            "url": "/app",
            "status": 200,
            "response": {"id": 6375994, "slug": "mkobot-review"},
        },
        {
            "method": "GET",
            "url": "/repos/manicko/mkobi/installation",
            "status": 200,
            "response": {
                "id": INSTALLATION_ID,
                "app_id": 6375994,
                "repository_selection": "selected",
            },
        },
        {
            "method": "POST",
            "url": f"/app/installations/{INSTALLATION_ID}/access_tokens",
            "status": 201,
            "response": token_response,
        },
    ]
    scenario_data: dict[str, Any] = {
        "installation_token": FAKE_TOKEN,
        "ambient_token": "ghp_ambient_cli",
        "responses": responses,
        "https_responses": https_responses,
        "fail": [],
    }
    scenario_data.update(overrides)
    (bin_dir / "scenario.json").write_text(json.dumps(scenario_data), encoding="utf-8")
    return scenario_data


def _cli_calls(bin_dir: Path) -> list[dict[str, Any]]:
    path = bin_dir / "calls.jsonl"
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _https_calls(bin_dir: Path) -> list[dict[str, Any]]:
    path = bin_dir / "https_calls.jsonl"
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


WRAPPER_SOURCE = r"""
import json
import os
import sys
from pathlib import Path

TOOLS = Path(sys.argv[1])
BASE = Path(sys.argv[2])
sys.path.insert(0, str(TOOLS))
import review_command
import review_gh

SCENARIO = json.loads((BASE / "scenario.json").read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def close(self):
        return None


class FakeConnection:
    def __init__(self):
        self._pending = None

    def request(self, method, url, body=None, headers=None):
        headers = dict(headers or {})
        authorization = headers.get("Authorization", "")
        scheme, _, value = authorization.partition(" ")
        record = {
            "method": method,
            "url": url,
            "scheme": scheme,
            "authorization_present": bool(authorization),
            "bearer_prefix": authorization.startswith("Bearer "),
            "token_prefix": authorization.startswith("token "),
            "token_is_jwt": bool(value) and value.count(".") == 2,
            "token_matches_installation": value == SCENARIO.get("installation_token", ""),
            "token_in_argv": bool(value) and any(value in arg for arg in sys.argv),
            "content_type": headers.get("Content-Type"),
        }
        with (BASE / "https_calls.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        for rule in SCENARIO.get("https_responses", []):
            if rule["method"] == method and rule["url"] == url:
                self._pending = FakeResponse(
                    rule["status"], json.dumps(rule["response"]).encode("utf-8")
                )
                return
        self._pending = FakeResponse(
            404, b'{"message": "unexpected mocked https request"}'
        )

    def getresponse(self):
        return self._pending

    def close(self):
        return None


transport = review_gh.ReviewGitHub(
    review_gh.SubprocessGhTransport(
        environ=dict(os.environ),
        https_connection_factory=FakeConnection,
    )
)
raise SystemExit(review_command.main(sys.argv[3:], github=transport))
"""


def _write_cli_wrapper(bin_dir: Path) -> Path:
    wrapper = bin_dir / "review_cli.py"
    wrapper.write_text(WRAPPER_SOURCE, encoding="utf-8")
    return wrapper


def _cli_argv(repo: Path, wrapper: Path, bin_dir: Path, *args: str) -> list[str]:
    return [
        sys.executable,
        str(wrapper),
        str(repo / ".ai" / "tools"),
        str(bin_dir),
        *args,
    ]


def _assert_no_jwt_or_token_leak(*texts: str) -> None:
    for text in texts:
        assert "eyJ" not in text
        assert "Bearer " not in text
        assert FAKE_TOKEN not in text


APP_JWT_URLS = (
    "/app",
    "/repos/manicko/mkobi/installation",
    f"/app/installations/{INSTALLATION_ID}/access_tokens",
)


@pytest.mark.skipif(os.name != "nt", reason="the CLI proof uses a Windows gh.cmd child")
class TestWindowsCliEndToEnd:
    def test_enroll_preflight_and_publish_with_mocked_gh_child(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        repo = make_repo(tmp_path)
        revision = _git(repo, "rev-parse", "HEAD")
        env, home = _windows_cli_environment(tmp_path)
        bin_dir = tmp_path / "bin"
        _write_cli_scenario(bin_dir)
        wrapper = _write_cli_wrapper(bin_dir)
        script = repo / ".ai" / "tools" / "review_command.py"

        enrolled = subprocess.run(
            [sys.executable, str(script), "enroll"],
            cwd=repo,
            env=env,
            input=fake_pem,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert enrolled.returncode == 0, enrolled.stderr
        assert "BEGIN" not in enrolled.stdout
        store_dir = home / ".mkobot"
        assert sorted(p.name for p in store_dir.iterdir()) == [
            "review-app-key.dpapi",
            "review-app.json",
        ]
        assert "BEGIN" not in (store_dir / "review-app-key.dpapi").read_text(
            encoding="utf-8"
        )

        preflight = subprocess.run(
            _cli_argv(repo, wrapper, bin_dir, "preflight", "--pr", str(PR_NUMBER)),
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert preflight.returncode == 0, preflight.stderr
        report = json.loads(preflight.stdout)
        assert report["ready"] is True
        assert report["command"]["verified_revision"] == revision
        assert report["repository"]["installation_repositories"] == ["manicko/mkobi"]
        assert report["pull_request"]["head_sha"] == HEAD_SHA
        assert report["credential"]["token_present_in_operation"] is True
        assert report["writes_performed"] is False
        assert FAKE_TOKEN not in preflight.stdout

        published = subprocess.run(
            _cli_argv(
                repo,
                wrapper,
                bin_dir,
                "publish",
                "--pr",
                str(PR_NUMBER),
                "--head-sha",
                HEAD_SHA,
                "--conclusion",
                "success",
                "--summary",
                "Verdict: approve; required CI green on " + HEAD_SHA,
            ),
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert published.returncode == 0, published.stderr
        result = json.loads(published.stdout)
        assert result["published"] is True
        assert result["app_id"] == 6375994
        assert result["name"] == "agent-review"
        assert result["head_sha"] == HEAD_SHA
        assert FAKE_TOKEN not in published.stdout

        calls = _cli_calls(bin_dir)
        assert calls, "the mocked gh child must have been invoked"
        assert all(call["path"] != "user" for call in calls)
        assert all(call["gh_token_present"] for call in calls)
        assert all(not call["gh_review_token_present"] for call in calls)
        assert all(not call["github_token_present"] for call in calls)
        assert all(not call["token_in_argv"] for call in calls)
        assert all(call["gh_host"] == "github.com" for call in calls)
        assert all(not call["ambient_token_used"] for call in calls)
        app_jwt_paths = {
            "app",
            "repos/manicko/mkobi/installation",
            f"app/installations/{INSTALLATION_ID}/access_tokens",
        }
        assert all(call["path"] not in app_jwt_paths for call in calls)
        assert all(not call["token_is_jwt"] for call in calls)
        assert all(call["token_matches_installation"] for call in calls)
        posts = [
            c
            for c in calls
            if c["method"] == "POST" and c["path"] == "repos/manicko/mkobi/check-runs"
        ]
        assert len(posts) == 1
        assert posts[0]["payload"]["name"] == "agent-review"
        assert posts[0]["payload"]["head_sha"] == HEAD_SHA
        assert posts[0]["payload"]["conclusion"] == "success"
        assert FAKE_TOKEN not in json.dumps(calls)

        https_calls = _https_calls(bin_dir)
        assert [call["url"] for call in https_calls] == list(APP_JWT_URLS) * 2
        assert all(call["method"] in {"GET", "POST"} for call in https_calls)
        assert all(call["scheme"] == "Bearer" for call in https_calls)
        assert all(call["authorization_present"] for call in https_calls)
        assert all(call["bearer_prefix"] for call in https_calls)
        assert all(not call["token_prefix"] for call in https_calls)
        assert all(call["token_is_jwt"] for call in https_calls)
        assert all(not call["token_matches_installation"] for call in https_calls)
        assert all(not call["token_in_argv"] for call in https_calls)
        assert https_calls[0]["content_type"] is None
        assert https_calls[2]["content_type"] == "application/json"

        _assert_no_jwt_or_token_leak(
            enrolled.stdout,
            enrolled.stderr,
            preflight.stdout,
            preflight.stderr,
            published.stdout,
            published.stderr,
            (bin_dir / "calls.jsonl").read_text(encoding="utf-8"),
            (bin_dir / "https_calls.jsonl").read_text(encoding="utf-8"),
        )
        assert sorted(p.name for p in store_dir.iterdir()) == [
            "review-app-key.dpapi",
            "review-app.json",
        ]
        for stored in store_dir.iterdir():
            content = stored.read_text(encoding="utf-8")
            assert FAKE_TOKEN not in content
            assert "eyJ" not in content

    def test_publish_refuses_a_reviewed_head_mismatch_with_mocked_gh_child(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        repo = make_repo(tmp_path)
        env, home = _windows_cli_environment(tmp_path)
        bin_dir = tmp_path / "bin"
        data = _write_cli_scenario(bin_dir)
        wrapper = _write_cli_wrapper(bin_dir)
        pull_path = f"repos/manicko/mkobi/pulls/{PR_NUMBER}"
        for rule in data["responses"]:
            if rule["method"] == "GET" and rule.get("path") == pull_path:
                rule["response"] = default_pull(head_sha=MOVED_SHA)
        (bin_dir / "scenario.json").write_text(json.dumps(data), encoding="utf-8")
        script = repo / ".ai" / "tools" / "review_command.py"
        enrolled = subprocess.run(
            [sys.executable, str(script), "enroll"],
            cwd=repo,
            env=env,
            input=fake_pem,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert enrolled.returncode == 0, enrolled.stderr
        refused = subprocess.run(
            _cli_argv(
                repo,
                wrapper,
                bin_dir,
                "publish",
                "--pr",
                str(PR_NUMBER),
                "--head-sha",
                HEAD_SHA,
                "--conclusion",
                "success",
                "--summary",
                "Verdict: approve. Required CI is green on " + HEAD_SHA,
            ),
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert refused.returncode == 1
        assert "HeadShaMismatchError" in refused.stderr
        assert HEAD_SHA in refused.stderr
        assert MOVED_SHA in refused.stderr
        assert FAKE_TOKEN not in refused.stderr
        assert refused.stdout == ""
        https_calls = _https_calls(bin_dir)
        assert [call["url"] for call in https_calls] == list(APP_JWT_URLS)
        assert all(call["scheme"] == "Bearer" for call in https_calls)
        assert all(call["token_is_jwt"] for call in https_calls)
        calls = _cli_calls(bin_dir)
        assert [call["path"] for call in calls] == [
            "installation/repositories",
            pull_path,
        ]
        assert all(call["method"] == "GET" for call in calls)
        assert all(call["token_matches_installation"] for call in calls)
        assert all(not call["token_is_jwt"] for call in calls)
        assert not any(
            call["method"] == "POST" and call["path"].endswith("/check-runs")
            for call in calls
        )
        store_dir = home / ".mkobot"
        assert sorted(p.name for p in store_dir.iterdir()) == [
            "review-app-key.dpapi",
            "review-app.json",
        ]

    def test_missing_enrollment_and_linked_worktree_refuse_without_calling_gh(
        self, tmp_path: Path
    ) -> None:
        repo = make_repo(tmp_path)
        script = repo / ".ai" / "tools" / "review_command.py"
        # Missing enrollment: empty current-user store, no mocked gh child call.
        env, _home = _windows_cli_environment(tmp_path)
        bin_dir = tmp_path / "bin"
        _write_cli_scenario(bin_dir)
        missing = subprocess.run(
            [sys.executable, str(script), "preflight", "--pr", str(PR_NUMBER)],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert missing.returncode == 1
        assert "no verified GitHub App 6375994 signing credential" in missing.stderr
        assert _cli_calls(bin_dir) == []

        # Unsafe checkout: verified command running from a PR worktree cwd refuses.
        worktree = tmp_path / "pr-worktree"
        _git(repo, "worktree", "add", "-b", "feature/cli-pr", str(worktree))
        worktree_env, _home2 = _windows_cli_environment(tmp_path / "wt")
        blocked = subprocess.run(
            [sys.executable, str(script), "preflight", "--pr", str(PR_NUMBER)],
            cwd=worktree,
            env=worktree_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert blocked.returncode == 1
        assert "another checkout" in blocked.stderr
        assert _cli_calls(tmp_path / "wt" / "bin") == []

    def test_401_with_ambient_credentials_refuses_without_fallback(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        repo = make_repo(tmp_path)
        script = repo / ".ai" / "tools" / "review_command.py"
        env, home = _windows_cli_environment(
            tmp_path,
            extra={
                "GH_TOKEN": "ghp_ambient_cli",
                "GH_REVIEW_TOKEN": "ghp_ambient_review_cli",
            },
        )
        bin_dir = tmp_path / "bin"
        _write_cli_scenario(
            bin_dir,
            fail=[
                {
                    "method": "GET",
                    "path_prefix": "installation/repositories",
                    "message": "Bad credentials (HTTP 401)",
                }
            ],
        )
        wrapper = _write_cli_wrapper(bin_dir)
        enrolled = subprocess.run(
            [sys.executable, str(script), "enroll"],
            cwd=repo,
            env=env,
            input=fake_pem,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert enrolled.returncode == 0, enrolled.stderr
        assert (home / ".mkobot" / "review-app-key.dpapi").is_file()
        failed = subprocess.run(
            _cli_argv(repo, wrapper, bin_dir, "preflight", "--pr", str(PR_NUMBER)),
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert failed.returncode == 1
        assert "HTTP 401" in failed.stderr or "rejected" in failed.stderr
        calls = _cli_calls(bin_dir)
        repo_calls = [c for c in calls if c["path"] == "installation/repositories"]
        assert len(repo_calls) == 1
        assert repo_calls[0]["token_matches_installation"] is True
        assert repo_calls[0]["ambient_token_used"] is False
        assert all(not c["gh_review_token_present"] for c in calls)
        assert all(not c["ambient_token_used"] for c in calls)
        https_calls = _https_calls(bin_dir)
        assert [call["url"] for call in https_calls] == list(APP_JWT_URLS)
        assert all(call["scheme"] == "Bearer" for call in https_calls)
        assert all(call["token_is_jwt"] for call in https_calls)
        assert all(not call["token_matches_installation"] for call in https_calls)
        _assert_no_jwt_or_token_leak(
            enrolled.stdout,
            enrolled.stderr,
            failed.stdout,
            failed.stderr,
            (bin_dir / "calls.jsonl").read_text(encoding="utf-8"),
            (bin_dir / "https_calls.jsonl").read_text(encoding="utf-8"),
        )
        assert not (home / ".mkobot" / "review-token.dpapi").exists()


# ---------------------------------------------------------------------------
# Helper mutations for required CI controls
# ---------------------------------------------------------------------------


def _runs(payload: dict[str, object]) -> list[dict[str, object]]:
    runs = payload["check_runs"]
    assert isinstance(runs, list)
    return runs


def _drop_context(payload: dict[str, object], context: str) -> None:
    runs = _runs(payload)
    payload["check_runs"] = [run for run in runs if run["name"] != context]
    payload["total_count"] = len(payload["check_runs"])


def _context(payload: dict[str, object], context: str) -> dict[str, object]:
    for run in _runs(payload):
        if run["name"] == context:
            return run
    raise AssertionError(f"missing context {context}")


def _set_context(payload: dict[str, object], context: str, **changes: object) -> None:
    run = _context(payload, context)
    for key, value in changes.items():
        if key == "app_id":
            run["app"] = None if value is None else {"id": value}
        else:
            run[key] = value


def _append_latest_failure(payload: dict[str, object], context: str) -> None:
    runs = _runs(payload)
    latest = dict(_context(payload, context))
    latest["id"] = 9999
    latest["started_at"] = "2026-12-27T11:30:00Z"
    latest["conclusion"] = "failure"
    runs.append(latest)
    payload["total_count"] = len(runs)
