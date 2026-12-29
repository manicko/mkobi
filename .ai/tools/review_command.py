"""Trusted local review command for normal Codex Desktop and OpenCode sessions (task 564).

A plain "Review PR #N" request reaches this one command in the verified main
checkout.  It resolves its own trusted path and pins the main revision *before*
acquiring any credential, then mints a fresh repository-scoped GitHub App
6375994 installation token through the one current-user Windows DPAPI store
shared by both normal clients.  The credentialed path executes no pull-request
code, accepts no arbitrary command, repository, host or endpoint and keeps the
credential operation-local.  Preflight is read-only; publication binds the
verdict to the reviewed head SHA, preserves the 560 SHA-pinned ``agent-review``
checks and is proven offline with mocked GitHub responses.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import review_credentials
import review_gh

TRUSTED_MODULES = (
    "review_command.py",
    "review_gh.py",
    "review_credentials.py",
)
MAX_SUMMARY_LENGTH = 2000
CHECK_TITLE = review_gh.CHECK_TITLE
GIT_TIMEOUT_SECONDS = 30.0
_TOKEN_ENVIRONMENT_KEYS = ("GH_REVIEW_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
_SHA40 = re.compile(r"[0-9a-f]{40}")
_FORBIDDEN_SUMMARY_CONTROLS = frozenset(
    chr(code) for code in range(32) if chr(code) not in "\n\r\t"
)


class TrustError(review_gh.ReviewCommandError):
    """The trusted command path or revision could not be verified."""


class UnsafeCheckoutError(TrustError):
    """The command is not running from the verified main checkout."""


class UsageError(review_gh.ReviewCommandError):
    """The command arguments are outside the fixed contract."""


class UnauthorizedTargetError(review_gh.OperationRefusedError):
    """The pull request is not an authorized manicko/mkobi main target."""


class HeadMovedError(review_gh.OperationRefusedError):
    """The pull request head moved between verification and publication."""


class HeadShaMismatchError(review_gh.OperationRefusedError):
    """The reviewed head SHA differs from the pull request head."""


class RequiredCheckError(review_gh.OperationRefusedError):
    """A required CI context is missing or not successful on the exact SHA."""


class UpToDateError(review_gh.OperationRefusedError):
    """The branch does not prove the strict up-to-date condition."""


class PublicationVerificationError(review_gh.ProtocolError):
    """The created check run does not carry App, name and SHA proof."""


@dataclass(frozen=True)
class TrustedCommand:
    """The pinned trusted command path and verified main revision."""

    command_path: Path
    main_checkout: Path
    verified_revision: str


@dataclass(frozen=True)
class PublicationTarget:
    """The authorized pull request identity pinned for publication."""

    number: int
    head_sha: str
    base_ref: str
    base_repo: str
    head_repo: str


def _now(clock: Callable[[], datetime] | None) -> datetime:
    value = clock() if clock is not None else datetime.now(UTC)
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _format_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


# ---------------------------------------------------------------------------
# Trusted path and revision verification (always before credentials)
# ---------------------------------------------------------------------------


def _run_git(args: Sequence[str], *, cwd: Path) -> subprocess.CompletedProcess[bytes]:
    executable = shutil.which("git")
    if not executable:
        raise TrustError("git is not available to verify the trusted review command")
    environment = review_gh.base_child_environment(os.environ)
    environment["GIT_TERMINAL_PROMPT"] = "0"
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        return subprocess.run(
            [executable, *args],
            cwd=cwd,
            env=environment,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TrustError("git could not verify the trusted review command") from exc


def _git_text(args: Sequence[str], *, cwd: Path) -> str:
    completed = _run_git(args, cwd=cwd)
    if completed.returncode != 0:
        raise TrustError("git could not verify the trusted review command")
    return completed.stdout.decode("utf-8", errors="replace").strip()


def _git_optional_text(args: Sequence[str], *, cwd: Path) -> str | None:
    completed = _run_git(args, cwd=cwd)
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace").strip()


def _primary_worktree(root: Path) -> Path:
    output = _git_text(["worktree", "list", "--porcelain"], cwd=root)
    for line in output.splitlines():
        if line.startswith("worktree "):
            return Path(line[len("worktree ") :]).resolve()
    raise TrustError("git did not list the primary worktree of the main checkout")


def resolve_trusted_command(
    command_path: Path | None = None,
    *,
    main_checkout: Path | None = None,
    working_directory: Path | None = None,
) -> TrustedCommand:
    """Resolve the trusted main-checkout command path and pin its revision.

    Refuses a linked-worktree or foreign copy, a working directory inside
    another checkout, a main checkout not on ``main`` and any command code that
    differs from the committed ``main`` revision.  No credential is read before
    this returns.
    """
    script = Path(
        command_path if command_path is not None else Path(__file__)
    ).resolve()
    root = Path(
        main_checkout if main_checkout is not None else script.parents[2]
    ).resolve()
    expected = root / ".ai" / "tools" / "review_command.py"
    if script != expected:
        raise UnsafeCheckoutError(
            f"the review command must run from the verified main checkout path "
            f"{expected}; the executing copy is {script}"
        )
    cwd = Path(
        working_directory if working_directory is not None else Path.cwd()
    ).resolve()
    cwd_top = _git_optional_text(["rev-parse", "--show-toplevel"], cwd=cwd)
    if cwd_top:
        top = Path(cwd_top).resolve()
        if top != root:
            raise UnsafeCheckoutError(
                f"the current directory is inside another checkout ({top}); run "
                f"the trusted review command from the verified main checkout {root}"
            )
    primary = _primary_worktree(root)
    if primary != root:
        raise UnsafeCheckoutError(
            f"the review command is running from a linked worktree ({root}); run "
            f"the verified main-checkout command at "
            f"{primary / '.ai' / 'tools' / 'review_command.py'}"
        )
    branch = _git_text(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root)
    if branch != "main":
        raise UnsafeCheckoutError(
            f"the main checkout is on {branch!r}, not 'main'; the trusted review "
            "command is pinned to the verified main revision"
        )
    revision = _git_text(
        ["rev-parse", "--verify", "refs/heads/main^{commit}"], cwd=root
    )
    if _SHA40.fullmatch(revision) is None:
        raise TrustError("the verified main revision is not a 40-hex commit")
    head = _git_text(["rev-parse", "HEAD"], cwd=root)
    if head != revision:
        raise UnsafeCheckoutError(
            f"the main checkout HEAD {head} differs from the verified main "
            f"revision {revision}"
        )
    paths: list[str] = []
    for name in TRUSTED_MODULES:
        relative = f".ai/tools/{name}"
        if not (root / ".ai" / "tools" / name).is_file():
            raise UnsafeCheckoutError(
                f"trusted command module {relative} is missing from the main checkout"
            )
        paths.append(relative)
    diff = _run_git(["diff", "--quiet", revision, "--", *paths], cwd=root)
    if diff.returncode == 1:
        raise UnsafeCheckoutError(
            f"the trusted command code differs from verified main revision "
            f"{revision}; refusing to acquire credentials"
        )
    if diff.returncode != 0:
        raise TrustError("git could not compare the trusted command code with main")
    return TrustedCommand(
        command_path=script,
        main_checkout=root,
        verified_revision=revision,
    )


# ---------------------------------------------------------------------------
# Operation-local credential boundary
# ---------------------------------------------------------------------------


class CredentialBoundary:
    """Keep ``GH_REVIEW_TOKEN`` in this process only while the operation runs.

    Any ambient ``GH_REVIEW_TOKEN``/``GH_TOKEN``/``GITHUB_TOKEN`` is dropped on
    entry and never used as a fallback.  The freshly minted token is bound only
    inside the active operation and every credential variable is removed in
    ``__exit__``, including when the operation raises.
    """

    def __init__(self, environ: MutableMapping[str, str]) -> None:
        self._environ = environ
        self._active = False

    def __enter__(self) -> CredentialBoundary:
        self._clear()
        self._active = True
        return self

    def bind(self, token: review_credentials.SecretString) -> None:
        if not self._active:
            raise review_gh.OperationRefusedError(
                "credential use outside the authorized operation"
            )
        if not isinstance(token, review_credentials.SecretString):
            raise review_gh.OperationRefusedError(
                "the authorized operation accepts only a SecretString token"
            )
        self._environ["GH_REVIEW_TOKEN"] = token.reveal()

    @property
    def review_token_present(self) -> bool:
        return "GH_REVIEW_TOKEN" in self._environ

    def _clear(self) -> None:
        for key in _TOKEN_ENVIRONMENT_KEYS:
            try:
                self._environ.pop(key, None)
            except review_gh.CleanupError:
                raise
            except Exception as exc:  # noqa: BLE001 - any cleanup failure refuses
                raise review_gh.CleanupError(
                    "credential environment cleanup failed"
                ) from exc
        for key in _TOKEN_ENVIRONMENT_KEYS:
            if key in self._environ:
                raise review_gh.CleanupError("credential environment cleanup failed")

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool:
        self._active = False
        try:
            self._clear()
        except review_gh.CleanupError:
            if exc_type is None:
                raise
        return False


# ---------------------------------------------------------------------------
# Pull-request target, CI and publication verification
# ---------------------------------------------------------------------------


def _nested(mapping: Mapping[str, object], *keys: str) -> object:
    current: object = mapping
    for key in keys:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def _pull_fields(pr_data: Mapping[str, object], pr_number: int) -> dict[str, object]:
    number = pr_data.get("number")
    if not _positive_int(number) or number != pr_number:
        raise review_gh.ProtocolError(
            "the pull request response does not match the requested PR number"
        )
    head = pr_data.get("head")
    base = pr_data.get("base")
    if not isinstance(head, Mapping) or not isinstance(base, Mapping):
        raise review_gh.ProtocolError("the pull request response has no head/base")
    head_sha = head.get("sha")
    if not isinstance(head_sha, str) or _SHA40.fullmatch(head_sha) is None:
        raise review_gh.ProtocolError(
            "the pull request head SHA is not a 40-hex commit"
        )
    base_ref = base.get("ref")
    base_repo = _nested(base, "repo", "full_name")
    head_repo = _nested(head, "repo", "full_name")
    return {
        "number": number,
        "head_sha": head_sha,
        "state": pr_data.get("state"),
        "merged": pr_data.get("merged"),
        "merged_at": pr_data.get("merged_at"),
        "base_ref": base_ref if isinstance(base_ref, str) else None,
        "base_repo": base_repo if isinstance(base_repo, str) else None,
        "head_repo": head_repo if isinstance(head_repo, str) else None,
    }


def _target_problem(fields: Mapping[str, object]) -> str | None:
    if fields["state"] != "open":
        return f"pull request state is {fields['state']!r}, not open"
    if fields["merged"] is True or fields["merged_at"] is not None:
        return "pull request is already merged"
    if fields["base_repo"] != review_gh.REPO_FULL_NAME:
        return "pull request base repository is not manicko/mkobi"
    if fields["base_ref"] != "main":
        return "pull request base ref is not main"
    if fields["head_repo"] != review_gh.REPO_FULL_NAME:
        return "pull request head repository is not manicko/mkobi"
    return None


def _publication_target(
    pr_data: Mapping[str, object], pr_number: int
) -> PublicationTarget:
    fields = _pull_fields(pr_data, pr_number)
    problem = _target_problem(fields)
    if problem is not None:
        raise UnauthorizedTargetError(
            f"{problem}; refusing to publish the agent-review check run"
        )
    return PublicationTarget(
        number=int(fields["number"]),  # type: ignore[arg-type]
        head_sha=str(fields["head_sha"]),
        base_ref=str(fields["base_ref"]),
        base_repo=str(fields["base_repo"]),
        head_repo=str(fields["head_repo"]),
    )


def _verify_reviewed_head(pull_head_sha: str, reviewed_head_sha: str) -> None:
    if pull_head_sha != reviewed_head_sha:
        raise HeadShaMismatchError(
            f"the reviewed head SHA {reviewed_head_sha} differs from the pull "
            f"request head {pull_head_sha}; restart the review on the current "
            "head and publish nothing"
        )


def _main_ref_sha(data: Mapping[str, object]) -> str:
    ref = data.get("ref")
    if isinstance(ref, str) and ref != "refs/heads/main":
        raise review_gh.ProtocolError(
            "the main branch reference is not refs/heads/main"
        )
    sha = _nested(data, "object", "sha")
    if not isinstance(sha, str) or _SHA40.fullmatch(sha) is None:
        raise review_gh.ProtocolError("the main branch reference has no 40-hex SHA")
    return sha


def _verify_up_to_date(comparison: Mapping[str, object], main_sha: str) -> None:
    status = comparison.get("status")
    if status != "ahead":
        raise UpToDateError(
            f"the pull request branch is not up to date with main (compare "
            f"status {status!r}); refusing to publish"
        )
    base_sha = _nested(comparison, "base_commit", "sha")
    merge_base_sha = _nested(comparison, "merge_base_commit", "sha")
    if base_sha != main_sha or merge_base_sha != main_sha:
        raise UpToDateError(
            "the compare response does not prove main is the merge base of the "
            "exact head SHA; refusing to publish"
        )


def _check_run_order(run: Mapping[str, object]) -> tuple[str, int]:
    started = str(run.get("started_at") or "")
    identifier = run.get("id")
    order_id = identifier if _positive_int(identifier) else 0
    return (started, int(order_id))


def _verify_required_checks(
    runs: Sequence[Mapping[str, object]], head_sha: str
) -> None:
    for context in review_gh.REQUIRED_CI_CONTEXTS:
        candidates = [
            run
            for run in runs
            if run.get("name") == context and run.get("head_sha") == head_sha
        ]
        if not candidates:
            raise RequiredCheckError(
                f"required check {context!r} is missing on the exact head SHA {head_sha}"
            )
        latest = max(candidates, key=_check_run_order)
        if latest.get("status") != "completed":
            raise RequiredCheckError(
                f"required check {context!r} status is {latest.get('status')!r}, "
                "not completed"
            )
        if latest.get("conclusion") != "success":
            raise RequiredCheckError(
                f"required check {context!r} concluded "
                f"{latest.get('conclusion')!r}, not success"
            )
        app = latest.get("app")
        app_id = app.get("id") if isinstance(app, Mapping) else None
        if app_id != review_gh.GITHUB_ACTIONS_APP_ID:
            raise RequiredCheckError(
                f"required check {context!r} is not pinned to GitHub Actions "
                f"integration_id 15368 (app.id {app_id!r})"
            )


def _verify_created_check_run(
    created: Mapping[str, object], head_sha: str, conclusion: str
) -> None:
    app = created.get("app")
    app_id = app.get("id") if isinstance(app, Mapping) else None
    if app_id != review_gh.APP_ID:
        raise PublicationVerificationError(
            f"the created check run is attributed to app {app_id!r}, not GitHub App "
            "6375994; the verdict is not valid"
        )
    if created.get("name") != review_gh.CHECK_NAME:
        raise PublicationVerificationError(
            "the created check run name is not agent-review; the verdict is not valid"
        )
    if created.get("head_sha") != head_sha:
        raise PublicationVerificationError(
            "the created check run head SHA differs from the verified head; "
            "the verdict is not valid"
        )
    if created.get("status") != "completed":
        raise PublicationVerificationError(
            "the created check run is not completed; the verdict is not valid"
        )
    if created.get("conclusion") != conclusion:
        raise PublicationVerificationError(
            "the created check run conclusion differs from the verdict; "
            "the verdict is not valid"
        )


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------


def run_preflight(
    pr: int,
    *,
    github: review_gh.ReviewGitHub,
    issuer: review_credentials.AppIssuer,
    environ: MutableMapping[str, str],
    clock: Callable[[], datetime] | None = None,
    trusted: TrustedCommand | None = None,
    command_path: Path | None = None,
    working_directory: Path | None = None,
) -> dict[str, object]:
    """Read-only readiness and sanitized identity report."""
    if not _positive_int(pr):
        raise UsageError("--pr must be a positive pull request number")
    resolved = (
        trusted
        if trusted is not None
        else resolve_trusted_command(command_path, working_directory=working_directory)
    )
    with CredentialBoundary(environ) as boundary:
        try:
            issued = issuer.acquire(github)
            review_credentials.verify_token_fresh(issued, _now(clock))
            boundary.bind(issued.token)
            token = issued.token.reveal()
            repositories = review_credentials.verify_installation_repositories(
                github.installation_repositories(token)
            )
            fields = _pull_fields(github.pull_request(token, pr), pr)
            problem = _target_problem(fields)
            github.assert_clean()
            return {
                "command": {
                    "path": str(resolved.command_path),
                    "main_checkout": str(resolved.main_checkout),
                    "verified_revision": resolved.verified_revision,
                },
                "app": {
                    "id": issued.app_id,
                    "attribution_verified": issued.app_id == review_gh.APP_ID,
                },
                "credential": {
                    "source": "current-user-dpapi-store",
                    "operation_local": True,
                    "token_present_in_operation": True,
                    "permissions": dict(issued.permissions),
                    "repositories": list(issued.repositories),
                    "expires_at": _format_utc(issued.expires_at),
                },
                "repository": {
                    "full_name": review_gh.REPO_FULL_NAME,
                    "installation_repositories": list(repositories),
                },
                "pull_request": {
                    "number": fields["number"],
                    "head_sha": fields["head_sha"],
                    "state": fields["state"],
                    "base_ref": fields["base_ref"],
                    "base_repo": fields["base_repo"],
                    "head_repo": fields["head_repo"],
                    "target_authorized": problem is None,
                },
                "ready": problem is None,
                "writes_performed": False,
            }
        finally:
            github.close()


def _validate_publish_inputs(
    pr: int, head_sha: str, conclusion: str, summary: str
) -> None:
    if not _positive_int(pr):
        raise UsageError("--pr must be a positive pull request number")
    if not isinstance(head_sha, str) or _SHA40.fullmatch(head_sha) is None:
        raise UsageError(
            "--head-sha must be the exact 40-hex commit SHA the reviewer reviewed"
        )
    if conclusion not in {"success", "failure"}:
        raise UsageError("--conclusion must be success or failure")
    if not isinstance(summary, str) or not summary.strip():
        raise UsageError("a non-empty bounded summary is required")
    if len(summary) > MAX_SUMMARY_LENGTH:
        raise UsageError(
            f"the summary exceeds the bounded {MAX_SUMMARY_LENGTH} characters"
        )
    if any(character in _FORBIDDEN_SUMMARY_CONTROLS for character in summary):
        raise UsageError("the summary contains forbidden control characters")


def run_publish(
    pr: int,
    head_sha: str,
    conclusion: str,
    summary: str,
    *,
    github: review_gh.ReviewGitHub,
    issuer: review_credentials.AppIssuer,
    environ: MutableMapping[str, str],
    clock: Callable[[], datetime] | None = None,
    trusted: TrustedCommand | None = None,
    command_path: Path | None = None,
    working_directory: Path | None = None,
) -> dict[str, object]:
    """Bind the reviewed head SHA, verify the 560 checks and publish the verdict."""
    _validate_publish_inputs(pr, head_sha, conclusion, summary)
    resolved = (
        trusted
        if trusted is not None
        else resolve_trusted_command(command_path, working_directory=working_directory)
    )
    del resolved  # trust is proven before the credential is read; path is not echoed
    with CredentialBoundary(environ) as boundary:
        try:
            issued = issuer.acquire(github)
            review_credentials.verify_token_fresh(issued, _now(clock))
            boundary.bind(issued.token)
            token = issued.token.reveal()
            if token in summary:
                raise review_gh.OperationRefusedError(
                    "the publication summary contains the operation credential; "
                    "refusing to publish"
                )
            review_credentials.verify_installation_repositories(
                github.installation_repositories(token)
            )
            target = _publication_target(github.pull_request(token, pr), pr)
            _verify_reviewed_head(target.head_sha, head_sha)
            main_sha = _main_ref_sha(github.main_branch_ref(token))
            _verify_up_to_date(
                github.compare_commits(token, main_sha, head_sha), main_sha
            )
            _verify_required_checks(github.list_check_runs(token, head_sha), head_sha)
            rechecked = _publication_target(github.pull_request(token, pr), pr)
            if rechecked.head_sha != head_sha:
                raise HeadMovedError(
                    f"the pull request head moved from {head_sha} to "
                    f"{rechecked.head_sha}; restart the review and publish nothing"
                )
            github.assert_clean()
            review_credentials.verify_token_fresh(issued, _now(clock))
            if token in summary:
                raise review_gh.OperationRefusedError(
                    "the publication summary contains the operation credential; "
                    "refusing to publish"
                )
            created = github.create_check_run(
                token,
                head_sha=head_sha,
                conclusion=conclusion,
                summary=summary,
            )
            _verify_created_check_run(created, head_sha, conclusion)
            github.assert_clean()
            return {
                "published": True,
                "check_run_id": (
                    created.get("id") if _positive_int(created.get("id")) else None
                ),
                "app_id": review_gh.APP_ID,
                "name": review_gh.CHECK_NAME,
                "head_sha": head_sha,
                "conclusion": conclusion,
                "writes_performed": True,
            }
        finally:
            github.close()


def run_enroll(
    private_key_pem: str,
    *,
    store: review_credentials.SecureCredentialStore,
    trusted: TrustedCommand | None = None,
    command_path: Path | None = None,
    working_directory: Path | None = None,
) -> dict[str, object]:
    """One-time owner enrollment of the App 6375994 signing credential."""
    resolved = (
        trusted
        if trusted is not None
        else resolve_trusted_command(command_path, working_directory=working_directory)
    )
    metadata_path = store.enroll(private_key_pem)
    return {
        "enrolled": True,
        "app_id": review_gh.APP_ID,
        "store": str(store.root),
        "metadata_file": metadata_path.name,
        "key_printed": False,
        "trusted_revision": resolved.verified_revision,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _pr_argument(value: str) -> int:
    if re.fullmatch(r"[1-9][0-9]*", value or "") is None:
        raise argparse.ArgumentTypeError("--pr must be a positive pull request number")
    return int(value)


def _head_sha_argument(value: str) -> str:
    if not isinstance(value, str) or _SHA40.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(
            "--head-sha must be the exact 40-hex commit SHA the reviewer reviewed"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="review_command.py",
        description=(
            "Trusted local review command for GitHub App 6375994 preflight and "
            "agent-review publication in manicko/mkobi."
        ),
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    preflight = subcommands.add_parser(
        "preflight",
        help="Read-only credential readiness and sanitized PR identity report",
    )
    preflight.add_argument("--pr", type=_pr_argument, required=True)
    publish = subcommands.add_parser(
        "publish",
        help="Verify required CI and publish the bounded agent-review check run",
    )
    publish.add_argument("--pr", type=_pr_argument, required=True)
    publish.add_argument("--head-sha", type=_head_sha_argument, required=True)
    publish.add_argument("--conclusion", choices=("success", "failure"), required=True)
    publish.add_argument("--summary", required=True)
    subcommands.add_parser(
        "enroll",
        help="One-time owner enrollment of the App 6375994 signing key from stdin",
    )
    return parser


def _print_json(payload: Mapping[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def main(
    argv: Sequence[str] | None = None,
    *,
    github: review_gh.ReviewGitHub | None = None,
    issuer: review_credentials.AppIssuer | None = None,
    store: review_credentials.SecureCredentialStore | None = None,
    environ: MutableMapping[str, str] | None = None,
    clock: Callable[[], datetime] | None = None,
    command_path: Path | None = None,
    working_directory: Path | None = None,
) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    environment = os.environ if environ is None else environ
    try:
        resolved_trust = resolve_trusted_command(
            command_path, working_directory=working_directory
        )
        if args.command == "preflight":
            resolved_github = (
                github
                if github is not None
                else review_gh.ReviewGitHub(
                    review_gh.SubprocessGhTransport(environ=environment)
                )
            )
            resolved_issuer = (
                issuer
                if issuer is not None
                else review_credentials.AppIssuer(
                    review_credentials.SecureCredentialStore(), clock=clock
                )
            )
            report = run_preflight(
                args.pr,
                github=resolved_github,
                issuer=resolved_issuer,
                environ=environment,
                clock=clock,
                trusted=resolved_trust,
            )
            _print_json(report)
            return 0
        if args.command == "publish":
            resolved_github = (
                github
                if github is not None
                else review_gh.ReviewGitHub(
                    review_gh.SubprocessGhTransport(environ=environment)
                )
            )
            resolved_issuer = (
                issuer
                if issuer is not None
                else review_credentials.AppIssuer(
                    review_credentials.SecureCredentialStore(), clock=clock
                )
            )
            result = run_publish(
                args.pr,
                args.head_sha,
                args.conclusion,
                args.summary,
                github=resolved_github,
                issuer=resolved_issuer,
                environ=environment,
                clock=clock,
                trusted=resolved_trust,
            )
            _print_json(result)
            return 0
        if args.command == "enroll":
            resolved_store = (
                store
                if store is not None
                else review_credentials.SecureCredentialStore()
            )
            result = run_enroll(
                sys.stdin.read(),
                store=resolved_store,
                trusted=resolved_trust,
            )
            _print_json(result)
            return 0
    except review_gh.ReviewCommandError as exc:
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
