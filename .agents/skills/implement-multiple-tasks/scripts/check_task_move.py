"""Verify a task move without writing to the worktree, index, or Git objects."""

import argparse
import hashlib
import logging
from pathlib import Path
import re
import subprocess
import sys

logger = logging.getLogger(__name__)


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True
    ).stdout


def task_paths(value: str) -> tuple[Path, Path]:
    original = Path(value)
    if (
        original.anchor
        or ".." in original.parts
        or original.parent.name != "todo"
        or original.suffix not in (".yaml", ".md")
        or original.stem.endswith("_DONE")
    ):
        raise ValueError("Use a repository-relative todo task path ending in .yaml or .md.")
    if not original.resolve().is_relative_to(Path.cwd()):
        raise ValueError("The task path must stay inside the repository.")
    done = original.parent.with_name("done") / f"{original.stem}_DONE{original.suffix}"
    if not done.resolve().is_relative_to(Path.cwd()):
        raise ValueError("The done path must stay inside the repository.")
    return original, done


def digest(path: Path) -> str:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular task file: {path}")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify(original: Path, done: Path, expected: str, commit: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Expected a full SHA-256 digest from snapshot.")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit):
        raise ValueError("Expected a full Git commit hash.")
    git("rev-parse", "--verify", f"{commit}^{{commit}}")
    if original.exists() or original.is_symlink():
        raise ValueError(f"The original task still exists: {original}")
    if digest(done) != expected:
        raise ValueError(f"The task contents changed: {done}")
    paths = git(
        "--literal-pathspecs", "ls-tree", "-z", "--name-only", commit, "--",
        original.as_posix(), done.as_posix(),
    )
    if paths != done.as_posix().encode() + b"\0":
        raise ValueError("The commit must contain the done path and omit the todo path.")
    committed = git("rev-parse", "--verify", f"{commit}:{done.as_posix()}")
    local = git("hash-object", f"--path={done.as_posix()}", "--", done.as_posix())
    if committed != local:
        raise ValueError("The committed task differs from the verified working file.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot").add_argument("task")
    verify_args = commands.add_parser("verify")
    for argument in ("task", "digest", "commit"):
        verify_args.add_argument(argument)
    args = parser.parse_args()
    try:
        original, done = task_paths(args.task)
        if args.command == "snapshot":
            if done.exists() or done.is_symlink():
                raise ValueError(f"The done path already exists: {done}")
            sys.stdout.write(f"{digest(original)}\n")
        else:
            verify(original, done, args.digest, args.commit)
            logger.info("Verified task move in %s", args.commit)
    except subprocess.CalledProcessError as error:
        logger.error("%s", error.stderr.decode(errors="replace").strip() or error)
        return 1
    except (OSError, ValueError) as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
