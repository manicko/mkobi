"""Focused offline controls for the trusted review command (tasks 564 and 565).

Covers the trust boundary (verified-main command path and revision before any
credential), the allowlisted review operations, operation-local credential
presence and cleanup, read-only preflight, the mandatory reviewed head SHA
binding of publication, and the preserved 560 publication checks with mocked
GitHub responses.  Every credential is fake and every assertion is sanitized:
no real token, App key, ``.mkobot`` secret or network call participates.  The
end-to-end CLI test runs a mocked ``gh`` child on the Windows host and skips
elsewhere.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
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
        self.calls.append(ApiCall(request.method, request.path, request.payload, token))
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


# ---------------------------------------------------------------------------
# Allowlist and no arbitrary command/repo/endpoint forwarding
# ---------------------------------------------------------------------------


class TestAllowlistedOperations:
    def test_allowlist_accepts_only_fixed_review_operations(self) -> None:
        allowed = [
            ("GET", "app"),
            ("GET", f"repos/{review_gh.REPO_FULL_NAME}/installation"),
            ("POST", f"app/installations/{INSTALLATION_ID}/access_tokens"),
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
            ("POST", f"repos/{review_gh.REPO_FULL_NAME}/check-runs"),
        ]
        for method, path in allowed:
            payload = {} if method == "POST" else None
            review_gh.validate_request(review_gh.GhRequest(method, path, payload))

    @pytest.mark.parametrize(
        "method, path, payload",
        [
            ("GET", "user", None),
            ("GET", "repos/manicko/other/pulls/12", None),
            ("GET", "https://evil.example/repos/manicko/mkobi", None),
            ("GET", "/repos/manicko/mkobi/pulls/12", None),
            ("GET", "repos/manicko/mkobi/pulls/0", None),
            ("GET", "../repos/manicko/mkobi/pulls/12", None),
            ("DELETE", "repos/manicko/mkobi/check-runs/1", None),
            ("PATCH", "repos/manicko/mkobi/check-runs/1", None),
            ("PUT", "repos/manicko/mkobi/pulls/12/merge", None),
            ("POST", "repos/manicko/mkobi/pulls/12/reviews", {}),
            ("GET", "repos/manicko/mkobi/check-runs", None),
            ("GET", "app", {"unexpected": "payload"}),
            ("POST", "repos/manicko/mkobi/check-runs", None),
            ("GET", "repos/manicko/mkobi/pulls/12?x=1", None),
        ],
    )
    def test_allowlist_refuses_any_other_command_repo_or_endpoint(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None,
    ) -> None:
        with pytest.raises(review_gh.ForbiddenOperationError):
            review_gh.validate_request(review_gh.GhRequest(method, path, payload))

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
        transport = review_gh.SubprocessGhTransport(
            launcher=(sys.executable, str(shim)),
            timeout_seconds=20,
            environ={
                "PATH": os.environ.get("PATH", ""),
                "GH_TOKEN": "ghp_ambient",
                "GH_REVIEW_TOKEN": "ghp_ambient_review",
                "GITHUB_TOKEN": "ghp_ambient_github",
            },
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
            transport.run(review_gh.GhRequest("GET", "app", None), FAKE_TOKEN)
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
            transport.run(review_gh.GhRequest("GET", "app", None), FAKE_TOKEN)
        transport.assert_clean()
        transport.close()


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
            "path": "app",
            "response": {"id": 6375994, "slug": "mkobot-review"},
        },
        {
            "method": "GET",
            "path": "repos/manicko/mkobi/installation",
            "response": {
                "id": INSTALLATION_ID,
                "app_id": 6375994,
                "repository_selection": "selected",
            },
        },
        {
            "method": "POST",
            "path": f"app/installations/{INSTALLATION_ID}/access_tokens",
            "response": token_response,
        },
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
    scenario_data: dict[str, Any] = {
        "installation_token": FAKE_TOKEN,
        "ambient_token": "ghp_ambient_cli",
        "responses": responses,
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
            [sys.executable, str(script), "preflight", "--pr", str(PR_NUMBER)],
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
            [
                sys.executable,
                str(script),
                "publish",
                "--pr",
                str(PR_NUMBER),
                "--head-sha",
                HEAD_SHA,
                "--conclusion",
                "success",
                "--summary",
                "Verdict: approve; required CI green on " + HEAD_SHA,
            ],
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
        jwt_calls = [
            c
            for c in calls
            if c["path"] in {"app", "repos/manicko/mkobi/installation"}
            or c["path"].endswith("/access_tokens")
        ]
        assert jwt_calls and all(call["token_is_jwt"] for call in jwt_calls)
        token_calls = [
            c
            for c in calls
            if c["path"].startswith("installation/")
            or c["path"].startswith("repos/manicko/mkobi/pulls/")
        ]
        assert token_calls and all(
            call["token_matches_installation"] for call in token_calls
        )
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
        assert sorted(p.name for p in store_dir.iterdir()) == [
            "review-app-key.dpapi",
            "review-app.json",
        ]
        assert FAKE_TOKEN not in (store_dir / "review-app.json").read_text(
            encoding="utf-8"
        )

    def test_publish_refuses_a_reviewed_head_mismatch_with_mocked_gh_child(
        self, tmp_path: Path, fake_pem: str
    ) -> None:
        repo = make_repo(tmp_path)
        env, home = _windows_cli_environment(tmp_path)
        bin_dir = tmp_path / "bin"
        data = _write_cli_scenario(bin_dir)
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
            [
                sys.executable,
                str(script),
                "publish",
                "--pr",
                str(PR_NUMBER),
                "--head-sha",
                HEAD_SHA,
                "--conclusion",
                "success",
                "--summary",
                "Verdict: approve. Required CI is green on " + HEAD_SHA,
            ],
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
        calls = _cli_calls(bin_dir)
        assert [call["path"] for call in calls] == [
            "app",
            "repos/manicko/mkobi/installation",
            f"app/installations/{INSTALLATION_ID}/access_tokens",
            "installation/repositories",
            pull_path,
        ]
        assert all(call["method"] == "GET" for call in calls[3:])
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
            [sys.executable, str(script), "preflight", "--pr", str(PR_NUMBER)],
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
