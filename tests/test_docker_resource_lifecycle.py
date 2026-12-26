"""Behavior tests for the generic Docker resource lifecycle mechanism.

The module under test is ``.ai/tools/docker_resource_lifecycle.ps1`` driven by
the declarative MKOBI policy ``docker/resource-lifecycle.json``. Tests run the
shipping PowerShell functions through small harness scripts with recording fake
``docker``/``opencode`` wrappers, real scratch Git repositories and a synthetic
native OpenCode SQLite store. No test starts a real container or mutates the
host's Docker state.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ENGINE = _REPO_ROOT / ".ai" / "tools" / "docker_resource_lifecycle.ps1"
_CONFIG = _REPO_ROOT / "docker" / "resource-lifecycle.json"
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_ENV_TEMPLATE = _REPO_ROOT / ".env.example"

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None or shutil.which("git") is None,
    reason="pwsh and git are required to exercise the lifecycle mechanism",
)


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _clean_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("MKOBI_STACK_")
    }


def _load_config() -> dict[str, Any]:
    return json.loads(_CONFIG.read_text(encoding="utf-8"))


def _write_config(path: Path, config: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path


def _test_config(
    tmp_path: Path, overrides: dict[str, Any] | None = None
) -> dict[str, Any]:
    config = _load_config()
    config["native_tools"]["python"] = sys.executable
    config["native_tools"]["worktrunk"] = [sys.executable, "-c", "print('[]')"]
    if overrides:
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(config.get(key), dict):
                config[key] = {**config[key], **value}
            else:
                config[key] = value
    return config


def _fake_docker_script() -> str:
    return r"""import json
import os
import re
import subprocess
import sys


def _load():
    with open(os.environ["FAKE_DOCKER_STATE"], encoding="utf-8") as handle:
        return json.load(handle)


def _save(state):
    with open(os.environ["FAKE_DOCKER_STATE"], "w", encoding="utf-8") as handle:
        json.dump(state, handle)


def _fail(message, code=1):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def _labels_text(labels):
    if isinstance(labels, str):
        return labels
    if not labels:
        return ""
    return ",".join(f"{key}={value}" for key, value in labels.items())


def _labels_dict(labels):
    if isinstance(labels, dict):
        return labels
    result = {}
    for part in (labels or "").split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            result[key] = value
    return result


def _filters(args):
    result = []
    for index, item in enumerate(args):
        if item == "--filter" and index + 1 < len(args):
            raw = args[index + 1]
            if raw.startswith("label="):
                expression = raw[len("label="):]
                if "=" in expression:
                    key, value = expression.split("=", 1)
                    result.append(("label", key, value))
                else:
                    result.append(("label", expression, None))
            elif raw.startswith("ancestor="):
                result.append(("ancestor", raw.split("=", 1)[1], None))
            elif raw.startswith("name="):
                result.append(("name", raw.split("=", 1)[1], None))
    return result


def _match_labels(filters, labels):
    for kind, key, value in filters:
        if kind != "label":
            continue
        if value is None:
            if key not in labels:
                return False
        elif labels.get(key) != value:
            return False
    return True


def _find_image(state, identifier):
    for image in state.get("images", []):
        if identifier == image.get("ID"):
            return image
        if identifier.startswith("sha256:") and image.get("ID") == identifier:
            return image
        if identifier in image.get("Refs", []):
            return image
    for image in state.get("images", []):
        full = image.get("ID", "")
        short_full = full[7:] if full.startswith("sha256:") else full
        if full.startswith(identifier) or short_full.startswith(identifier):
            return image
    return None


def _image_config(image):
    config = dict(image.get("Config", {}) or {})
    config["Labels"] = image.get("Labels", {})
    return config


def _image_in_use(state, image):
    refs = set(image.get("Refs", []))
    refs.add(image.get("ID"))
    short_id = image.get("ID", "")
    if short_id.startswith("sha256:"):
        short_id = short_id[7:]
    for container in state.get("containers", []):
        image_ref = container.get("Image")
        if image_ref in refs or image_ref == short_id or image_ref == image.get("ID"):
            return True
        if image_ref and any(ref == image_ref for ref in refs):
            return True
    return False


args = sys.argv[1:]
state = _load()
entry = {
    "argv": args,
    "env": {
        key: os.environ.get(key)
        for key in ("COMPOSE_PROFILES", "COMPOSE_ENV_FILES")
    },
}
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(entry) + "\n")

if args and args[0] == "compose":
    project = None
    for index, item in enumerate(args):
        if item == "-p" and index + 1 < len(args):
            project = args[index + 1]
    if "config" in args and "--images" in args:
        if state.get("compose_config_fail"):
            _fail("compose config failed")
        for ref in state.get("compose_images", {}).get(project, []):
            print(ref)
        raise SystemExit(0)
    if "down" in args:
        if project in state.get("compose_down_fail_projects", []):
            _fail("down failed for " + str(project))
        if state.get("compose_down_removes"):
            state["containers"] = [c for c in state.get("containers", []) if _labels_dict(c.get("Labels", {})).get("com.docker.compose.project") != project]
            state["networks"] = [n for n in state.get("networks", []) if _labels_dict(n.get("Labels", {})).get("com.docker.compose.project") != project]
            state["images"] = [i for i in state.get("images", []) if i.get("Labels", {}).get("com.docker.compose.project") != project]
            state["volumes"] = [v for v in state.get("volumes", []) if v.get("Labels", {}).get("com.docker.compose.project") != project]
            _save(state)
        raise SystemExit(0)
    raise SystemExit(0)

if args and args[0] == "ps":
    if "--format" in args and "{{json .}}" in args:
        for container in state.get("containers", []):
            print(json.dumps({
                "ID": container["ID"],
                "Names": container.get("Names", container["ID"]),
                "Image": container.get("Image", ""),
                "State": container.get("State", "exited"),
                "Labels": _labels_text(container.get("Labels", {})),
            }))
        raise SystemExit(0)
    filters = _filters(args)
    ancestor = next((value for kind, value, _ in filters if kind == "ancestor"), None)
    for container in state.get("containers", []):
        labels = _labels_dict(container.get("Labels", {}))
        if not _match_labels(filters, labels):
            continue
        if ancestor is not None:
            image = _find_image(state, ancestor)
            if not (container.get("Image") == ancestor or (image and (container.get("Image") in image.get("Refs", []) or container.get("Image") in {image.get("ID")}))):
                continue
        print(container["ID"])
    raise SystemExit(0)

if args and args[0] == "container" and len(args) > 1 and args[1] == "rm":
    for identifier in args[2:]:
        match = next((c for c in state.get("containers", []) if c["ID"] == identifier), None)
        if match is None:
            _fail("No such container: " + identifier)
        if match.get("State") == "running":
            _fail("cannot remove running container: " + identifier)
        state["containers"].remove(match)
        print(identifier)
    _save(state)
    hook = state.get("container_rm_hook")
    if hook:
        subprocess.run(hook, check=False)
    raise SystemExit(0)

if args[:2] == ["volume", "ls"]:
    if "--format" in args and "{{json .}}" in args:
        for volume in state.get("volumes", []):
            print(json.dumps({
                "Name": volume["Name"],
                "Driver": volume.get("Driver", "local"),
                "Scope": "local",
                "Labels": _labels_text(volume.get("Labels", {})),
            }))
        raise SystemExit(0)
    filters = _filters(args)
    name_filter = next((value for kind, value, _ in filters if kind == "name"), None)
    for volume in state.get("volumes", []):
        labels = _labels_dict(volume.get("Labels", {}))
        if not _match_labels(filters, labels):
            continue
        if name_filter is not None and volume["Name"] != name_filter:
            continue
        print(volume["Name"])
    raise SystemExit(0)

if args[:2] == ["volume", "inspect"]:
    format_value = ""
    if "--format" in args:
        format_value = args[args.index("--format") + 1]
    name = args[-1]
    volume = next((v for v in state.get("volumes", []) if v["Name"] == name), None)
    if volume is None:
        _fail("Error: No such volume: " + name)
    labels = _labels_dict(volume.get("Labels", {}))
    match = re.search(r'index \.Labels "([^"]+)"', format_value)
    if match:
        print(labels.get(match.group(1), ""))
    elif "Labels" in format_value:
        print(json.dumps(labels))
    else:
        print(json.dumps({"Name": name, "Labels": labels}))
    raise SystemExit(0)

if args[:2] == ["volume", "rm"]:
    for name in args[2:]:
        volume = next((v for v in state.get("volumes", []) if v["Name"] == name), None)
        if volume is None:
            _fail("Error: No such volume: " + name)
        state["volumes"].remove(volume)
        print(name)
    _save(state)
    raise SystemExit(0)

if args[:2] == ["network", "ls"]:
    if "--format" in args and "{{json .}}" in args:
        for network in state.get("networks", []):
            print(json.dumps({
                "ID": network.get("ID", network["Name"]),
                "Name": network["Name"],
                "Driver": network.get("Driver", "bridge"),
                "Labels": _labels_text(network.get("Labels", {})),
            }))
        raise SystemExit(0)
    filters = _filters(args)
    for network in state.get("networks", []):
        labels = _labels_dict(network.get("Labels", {}))
        if not _match_labels(filters, labels):
            continue
        print(network.get("ID", network["Name"]))
    raise SystemExit(0)

if args[:2] == ["network", "inspect"]:
    format_value = ""
    if "--format" in args:
        format_value = args[args.index("--format") + 1]
    candidates = [a for a in args[2:] if not a.startswith("--") and a != format_value]
    name = candidates[0] if candidates else args[-1]
    network = next((n for n in state.get("networks", []) if n["Name"] == name or n.get("ID") == name), None)
    if network is None:
        _fail("Error: No such network: " + name)
    labels = _labels_dict(network.get("Labels", {}))
    if "Containers" in format_value:
        print(json.dumps(network.get("Containers", {})))
    elif "Labels" in format_value:
        print(json.dumps(labels))
    else:
        print(json.dumps({"Name": network["Name"], "Labels": labels}))
    raise SystemExit(0)

if args[:2] == ["network", "rm"]:
    for identifier in args[2:]:
        network = next((n for n in state.get("networks", []) if n["Name"] == identifier or n.get("ID") == identifier), None)
        if network is None:
            _fail("Error: No such network: " + identifier)
        if network.get("Containers"):
            _fail("network has active endpoints: " + identifier)
        state["networks"].remove(network)
        print(identifier)
    _save(state)
    raise SystemExit(0)

if args[:2] == ["image", "ls"]:
    if "--format" in args and "{{json .}}" in args:
        for image in state.get("images", []):
            refs = image.get("Refs", [])
            if not refs:
                print(json.dumps({"ID": image["ID"], "Repository": "<none>", "Tag": "<none>"}))
            for ref in refs:
                if ":" in ref:
                    repository, tag = ref.rsplit(":", 1)
                else:
                    repository, tag = ref, "<none>"
                print(json.dumps({"ID": image["ID"], "Repository": repository, "Tag": tag}))
        raise SystemExit(0)
    filters = _filters(args)
    for image in state.get("images", []):
        labels = _labels_dict(image.get("Labels", {}))
        if not _match_labels(filters, labels):
            continue
        print(image["ID"])
    raise SystemExit(0)

if args[:2] == ["image", "inspect"]:
    format_value = ""
    if "--format" in args:
        format_value = args[args.index("--format") + 1]
    identifiers = [a for a in args[2:] if not a.startswith("--") and a != format_value]
    if not identifiers:
        identifiers = args[2:]
    code = 0
    for identifier in identifiers:
        image = _find_image(state, identifier)
        if image is None:
            print("Error: No such image: " + identifier, file=sys.stderr)
            code = 1
            continue
        config_json = json.dumps(_image_config(image))
        if format_value == "{{.Id}}":
            print(image["ID"])
        elif format_value.startswith("{{.Id}}|"):
            print(image["ID"] + "|" + config_json)
        else:
            print(config_json)
    raise SystemExit(code)

if args[:2] == ["image", "rm"]:
    for identifier in args[2:]:
        image = _find_image(state, identifier)
        if image is None:
            _fail("Error: No such image: " + identifier)
        if image.get("InUse") or _image_in_use(state, image):
            _fail("Error conflict: image is being used by running container: " + identifier)
        if identifier in image.get("Refs", []):
            image["Refs"].remove(identifier)
            if not image.get("Refs"):
                state["images"].remove(image)
        else:
            state["images"].remove(image)
        print(identifier)
    _save(state)
    raise SystemExit(0)

if args and args[0] == "buildx" and len(args) > 1 and args[1] == "inspect":
    name = args[-1]
    driver = state.get("builders", {}).get(name)
    if not driver:
        _fail("Error: no builder: " + name)
    print("Name: " + name)
    print("Driver: " + driver)
    raise SystemExit(0)

if args and args[0] == "buildx" and len(args) > 1 and args[1] == "create":
    name = None
    driver = None
    for index, item in enumerate(args):
        if item == "--name" and index + 1 < len(args):
            name = args[index + 1]
        if item == "--driver" and index + 1 < len(args):
            driver = args[index + 1]
    state.setdefault("builders", {})[name] = driver
    _save(state)
    print(name)
    raise SystemExit(0)

if args and args[0] == "run":
    print(state.get("df_output", "Filesystem 1024-blocks Used Available Capacity Mounted\noverlay 1055762868 80312404 921746992 8% /\n"))
    raise SystemExit(0)

raise SystemExit(0)
"""


_FAKE_OPENCODE_SCRIPT = r"""import json
import os
import sqlite3
import sys

args = sys.argv[1:]
log = os.environ.get("FAKE_OPENCODE_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": args}) + "\n")

if args[:2] == ["session", "delete"] and len(args) >= 3:
    database = os.environ.get("FAKE_OPENCODE_DB")
    if not database or not os.path.exists(database):
        print("session database missing", file=sys.stderr)
        raise SystemExit(1)
    connection = sqlite3.connect(database)
    connection.execute("DELETE FROM session_v2 WHERE id = ?", (args[2],))
    connection.commit()
    connection.close()
    print(args[2])
    raise SystemExit(0)

raise SystemExit(0)
"""


def _write_fake_wrappers(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir(exist_ok=True)
    docker_helper = bin_dir / "fake_docker.py"
    docker_helper.write_text(_fake_docker_script(), encoding="utf-8")
    docker_cmd = bin_dir / "docker.cmd"
    docker_cmd.write_text(
        f'@echo off\r\n"{sys.executable}" "{docker_helper}" %*\r\n',
        encoding="ascii",
    )
    opencode_helper = bin_dir / "fake_opencode.py"
    opencode_helper.write_text(_FAKE_OPENCODE_SCRIPT, encoding="utf-8")
    opencode_cmd = bin_dir / "opencode.cmd"
    opencode_cmd.write_text(
        f'@echo off\r\n"{sys.executable}" "{opencode_helper}" %*\r\n',
        encoding="ascii",
    )
    return bin_dir, docker_cmd, opencode_cmd, docker_helper


def _fake_env(
    tmp_path: Path,
    docker_state: dict[str, Any],
    *,
    session_db: Path | None = None,
) -> tuple[dict[str, str], Path, Path, Path, Path]:
    bin_dir, _docker_cmd, _opencode_cmd, _helper = _write_fake_wrappers(tmp_path)
    state_path = tmp_path / "docker-state.json"
    log_path = tmp_path / "docker-log.jsonl"
    opencode_log = tmp_path / "opencode-log.jsonl"
    if log_path.exists():
        log_path.unlink()
    if opencode_log.exists():
        opencode_log.unlink()
    state_path.write_text(json.dumps(docker_state), encoding="utf-8")
    env = _clean_env()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["FAKE_DOCKER_STATE"] = str(state_path)
    env["FAKE_DOCKER_LOG"] = str(log_path)
    env["FAKE_OPENCODE_LOG"] = str(opencode_log)
    if session_db is not None:
        env["FAKE_OPENCODE_DB"] = str(session_db)
    return env, state_path, log_path, opencode_log, bin_dir


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _engine_script(tmp_path: Path, body: str, config_path: Path) -> Path:
    scripts = tmp_path / "engine-scripts"
    scripts.mkdir(exist_ok=True)
    script = scripts / f"harness-{time.time_ns()}.ps1"
    content = (
        "$ErrorActionPreference = 'Stop'\n"
        f". {_ps_quote(str(_ENGINE))}\n"
        f"$config = Read-DockerResourceLifecycleConfig -Path {_ps_quote(str(config_path))}\n"
        + body
        + "\n$global:LASTEXITCODE = 0\n"
    )
    script.write_text(content, encoding="utf-8")
    return script


def _run_engine(
    tmp_path: Path,
    body: str,
    config_path: Path,
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    script = _engine_script(tmp_path, body, config_path)
    return subprocess.run(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(script)],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=cwd or tmp_path,
        env=env if env is not None else _clean_env(),
    )


def _create_session_db(path: Path, rows: list[dict[str, Any]]) -> Path:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE session_v2 ("
            "id TEXT PRIMARY KEY, directory TEXT, title TEXT, time_busy INTEGER, "
            "time_idle INTEGER, time_created INTEGER, time_updated INTEGER, "
            "time_suspended INTEGER)"
        )
        for index, row in enumerate(rows):
            connection.execute(
                "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["id"],
                    row.get("directory"),
                    row.get("title", ""),
                    row.get("time_busy", 1),
                    row.get("time_idle", 2 if not row.get("active") else None),
                    index,
                    index,
                    row.get("time_suspended"),
                ),
            )
        connection.commit()
    finally:
        connection.close()
    return path


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )


def _init_git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "marker.txt").write_text("base\n", encoding="utf-8")
    (path / ".gitignore").write_text(".ai/tmp/\n.env\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(
        path,
        "-c",
        "user.email=lifecycle@example.invalid",
        "-c",
        "user.name=lifecycle",
        "commit",
        "-q",
        "-m",
        "base",
    )
    _git(path, "branch", "feat/react")


def _commit_file(path: Path, name: str, message: str) -> str:
    (path / name).write_text(f"{name}\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(
        path,
        "-c",
        "user.email=lifecycle@example.invalid",
        "-c",
        "user.name=lifecycle",
        "commit",
        "-q",
        "-m",
        message,
    )
    return _git(path, "rev-parse", "HEAD").stdout.strip()


def _write_integration_evidence(
    primary: Path, branch: str, tip: str, target: str = "feat/react"
) -> Path:
    key = branch.replace("/", "-")
    _git(primary, "update-ref", f"refs/mkobi/integrated/{key}", tip)
    directory = primary / ".ai" / "tmp" / "worktree-integration"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{key}.json"
    path.write_text(
        json.dumps({
            "branch": branch,
            "source_tip": tip,
            "target": target,
            "target_before": tip,
            "target_after": tip,
            "recorded_at": "2026-01-01T00:00:00Z",
        }),
        encoding="utf-8",
    )
    return path


def _normalized_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").rstrip("/").lower()


def _path_hash8(path: Path) -> str:
    canonical = str(path.resolve()).rstrip("\\/").lower()
    digest = hashlib.sha256(canonical.encode("utf-8")).digest()
    return digest[:4].hex()


def _slug(path: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", path.name.lower()).strip("-")
    slug = slug[:24].strip("-")
    return slug or "checkout"


def _candidate_project(path: Path, prefix: str) -> str:
    return f"{prefix}-{_slug(path)}-{_path_hash8(path)}"


def _copy_makefile_checkout(path: Path, *, linked: bool = False) -> None:
    path.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_MAKEFILE, path / "Makefile.ps1")
    shutil.copyfile(_ENV_TEMPLATE, path / ".env.example")
    engine_dir = path / ".ai" / "tools"
    engine_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_ENGINE, engine_dir / "docker_resource_lifecycle.ps1")
    docker_dir = path / "docker"
    docker_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_CONFIG, docker_dir / "resource-lifecycle.json")
    (path / ".gitignore").write_text(".env\n/docker/secrets/\n", encoding="utf-8")
    _git(path, "init", "-q", "-b", "main")
    _git(path, "add", "-A")
    _git(
        path,
        "-c",
        "user.email=lifecycle@example.invalid",
        "-c",
        "user.name=lifecycle",
        "commit",
        "-q",
        "-m",
        "base",
    )
    _git(path, "branch", "feat/react")


# ---------------------------------------------------------------------------
# Configuration contract
# ---------------------------------------------------------------------------


def test_config_schema_rejects_missing_and_malformed_declarations(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "absent.json"
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", missing)
    assert result.returncode != 0
    assert "refusal: config-missing" in (result.stdout + result.stderr)

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", invalid)
    assert result.returncode != 0
    assert "refusal: config-invalid-json" in (result.stdout + result.stderr)

    cases = [
        ("buildkit", "refusal: config-schema: buildkit: missing declaration"),
        (
            "legacy_cleanup",
            "refusal: config-schema: legacy_cleanup: missing declaration",
        ),
        (
            "temporary_artifacts",
            "refusal: config-schema: temporary_artifacts: missing declaration",
        ),
    ]
    for section, expected in cases:
        config = _test_config(tmp_path)
        del config[section]
        path = _write_config(tmp_path / f"missing-{section}.json", config)
        result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", path)
        assert result.returncode != 0, result.stdout + result.stderr
        assert expected in (result.stdout + result.stderr)

    bad_unit = _test_config(tmp_path)
    bad_unit["disk"]["docker_vm"]["minimum_free"]["unit"] = "bogus"
    path = _write_config(tmp_path / "bad-unit.json", bad_unit)
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", path)
    assert result.returncode != 0
    assert "refusal: config-schema: disk.docker_vm.minimum_free.unit" in (
        result.stdout + result.stderr
    )

    bad_class = _test_config(tmp_path)
    bad_class["image_classes"][0]["disposition"] = "delete"
    path = _write_config(tmp_path / "bad-class.json", bad_class)
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", path)
    assert result.returncode != 0
    assert "refusal: config-schema: image_classes[0].disposition" in (
        result.stdout + result.stderr
    )

    bad_scope = _test_config(tmp_path)
    bad_scope["persistent_data"]["scope_volume_dispositions"]["isolated"] = "keep-all"
    path = _write_config(tmp_path / "bad-scope.json", bad_scope)
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", path)
    assert result.returncode != 0
    assert (
        "refusal: config-schema: persistent_data.scope_volume_dispositions.isolated"
        in (result.stdout + result.stderr)
    )

    bad_buildkit = _test_config(tmp_path)
    bad_buildkit["buildkit"]["builder"]["driver"] = ""
    path = _write_config(tmp_path / "bad-buildkit.json", bad_buildkit)
    result = _run_engine(tmp_path, "Write-Output 'unexpected'\n", path)
    assert result.returncode != 0
    assert "refusal: config-schema: buildkit.builder.driver" in (
        result.stdout + result.stderr
    )


def test_generic_engine_contains_no_project_specific_literals() -> None:
    source = _ENGINE.read_text(encoding="utf-8").lower()
    forbidden = [
        "mkobi",
        "feat/react",
        "node24-q",
        "postgres",
        ".ai/tmp",
        "worktree-integration",
        "docker-compose.yml",
        "domestic",
    ]
    for literal in forbidden:
        assert literal not in source, (
            f"generic engine contains project literal {literal!r}"
        )
    config = _load_config()
    assert config["schema_version"] == 1
    assert config["buildkit"]["builder"]["driver"] == "docker-container"
    assert config["buildkit"]["budgets"]["worker"] == "oci"
    assert config["disk"]["docker_vm"]["minimum_free"]["unit"] == "GiB"
    assert config["disk"]["host"]["minimum_free"]["unit"] == "GiB"
    assert config["disk"]["vhdx"]["maintenance"] == "separate-host-operation"
    assert config["temporary_artifacts"]["roots"] == [".ai/tmp"]
    assert (
        ".ai/tmp/worktree-integration/**"
        in config["temporary_artifacts"]["protected_patterns"]
    )
    legacy_images = {entry["ref"] for entry in config["legacy_cleanup"]["images"]}
    assert legacy_images == {
        "mkobi-frontend:node24-q",
        "mkobi-frontend-dev:node24-q",
        "mkobi/codex-gate:6728938",
        "mkobi/nginx:plotly4-q",
        "mkobi/nginx:node24-q",
    }
    legacy_networks = {entry["name"] for entry in config["legacy_cleanup"]["networks"]}
    assert legacy_networks == {
        "mkobi-b07-d28dc1a3_default",
        "mkobi-b07-d28dc1a3-parity_default",
    }
    assert config["persistent_data"]["scope_volume_dispositions"] == {
        "primary": "pattern-classification",
        "isolated": "declared-project-volumes-disposable",
    }
    # Foreign/unmanaged persistent volumes stay unclassified and protected by default.
    assert "unmanaged" not in _CONFIG.read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------------------
# Scoped cleanup plans and persistent-volume protection
# ---------------------------------------------------------------------------


def test_scoped_cleanup_plans_never_use_volume_flags_rmi_all_or_global_prune(
    tmp_path: Path,
) -> None:
    config_path = _write_config(tmp_path / "config.json", _test_config(tmp_path))
    body = r"""
$dev = Get-ScopedCleanupPlan -Config $config -ProjectKind 'dev' -RemoveImages
$test = Get-ScopedCleanupPlan -Config $config -ProjectKind 'test' -RemoveImages
$acceptance = Get-ScopedCleanupPlan -Config $config -ProjectKind 'acceptance' -RemoveImages
$clean = Get-ScopedCleanupPlan -Config $config -ProjectKind 'dev'
Write-Output ("DEV=" + ($dev.ProfileArguments -join ','))
Write-Output ("DEV_DOWN=" + ($dev.DownArguments -join ','))
Write-Output ("TEST_DOWN=" + ($test.DownArguments -join ','))
Write-Output ("ACCEPTANCE_PROFILES=" + ($acceptance.Profiles -join ','))
Write-Output ("CLEAN_DOWN=" + ($clean.DownArguments -join ','))
Write-Output ("REMOVE_VOLUMES=" + $dev.RemoveVolumes)
"""
    result = _run_engine(tmp_path, body, config_path)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "DEV=--profile,ci" in output
    assert "DEV_DOWN=--rmi,local,--remove-orphans" in output
    assert "TEST_DOWN=--rmi,local,--remove-orphans" in output
    assert "ACCEPTANCE_PROFILES=production,acceptance" in output
    assert "CLEAN_DOWN=--remove-orphans" in output
    assert "REMOVE_VOLUMES=False" in output
    for line in output.splitlines():
        assert "--rmi,all" not in line
        assert "--rmi all" not in line
        assert ",-v" not in line
        assert line.strip() != "-v"


def test_primary_volume_removal_preserves_protected_and_unmanaged_placeholders(
    tmp_path: Path,
) -> None:
    config_path = _write_config(tmp_path / "config.json", _test_config(tmp_path))
    project = "mkobi-feature-deadbeef"
    state = {
        "volumes": [
            {
                "Name": "mkobi_postgres19_data",
                "Labels": {"com.docker.compose.project": project},
            },
            {
                "Name": "mkobi_app_data",
                "Labels": {"com.docker.compose.project": project},
            },
            {
                "Name": "mkobi_unmanaged_persistent_data",
                "Labels": {"com.docker.compose.project": project},
            },
            {
                "Name": "mkobi_frontend_vite_cache",
                "Labels": {"com.docker.compose.project": project},
            },
        ]
    }
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    body = f"""
$result = Remove-DisposableProjectVolumes -Config $config -Project {_ps_quote(project)} -Scope 'primary'
Write-Output ("OK=" + $result.Ok)
Write-Output ("REMOVED=" + (@($result.Removed) -join ','))
Write-Output ("PRESERVED=" + (@($result.Preserved | ForEach-Object {{ $_.Name }}) -join ','))
"""
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "OK=True" in output
    assert "REMOVED=mkobi_frontend_vite_cache" in output
    preserved = [line for line in output.splitlines() if line.startswith("PRESERVED=")][
        0
    ]
    assert "mkobi_postgres19_data" in preserved
    assert "mkobi_app_data" in preserved
    assert "mkobi_unmanaged_persistent_data" in preserved
    events = _events(log_path)
    removals = [
        event["argv"] for event in events if event["argv"][:2] == ["volume", "rm"]
    ]
    assert removals == [["volume", "rm", "mkobi_frontend_vite_cache"]]
    remaining = {
        volume["Name"] for volume in json.loads(state_path.read_text())["volumes"]
    }
    assert remaining == {
        "mkobi_postgres19_data",
        "mkobi_app_data",
        "mkobi_unmanaged_persistent_data",
    }
    all_argv = [event["argv"] for event in events]
    assert not any("prune" in argv for argv in all_argv)


# ---------------------------------------------------------------------------
# Legacy allowlisted cleanup
# ---------------------------------------------------------------------------


def _legacy_state(config: dict[str, Any]) -> dict[str, Any]:
    images = []
    for entry in config["legacy_cleanup"]["images"]:
        images.append({
            "ID": entry["image_id"],
            "Refs": [entry["ref"]],
            "Labels": dict(entry["labels"]),
            "Config": {"Labels": dict(entry["labels"])},
        })
    images.append({
        "ID": "sha256:" + "a" * 64,
        "Refs": ["postgres:19-bookworm"],
        "Labels": {},
        "Config": {"Labels": {}},
    })
    networks = [
        {
            "ID": "net-" + str(index),
            "Name": entry["name"],
            "Labels": {},
            "Containers": {},
        }
        for index, entry in enumerate(config["legacy_cleanup"]["networks"])
    ]
    return {"images": images, "networks": networks, "containers": []}


def test_legacy_cleanup_removes_exact_allowlist_and_is_idempotent(
    tmp_path: Path,
) -> None:
    config_data = _test_config(tmp_path)
    config_path = _write_config(tmp_path / "config.json", config_data)
    state = _legacy_state(config_data)
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    body = r"""
$result = Invoke-LegacyResourceCleanup -Config $config -Authorized
Write-Output ("OK=" + $result.Ok)
Write-Output ("MUTATIONS=" + (@($result.Mutations).Count))
Write-Output ("EXIT=" + $result.ExitCode)
foreach ($entry in @($result.Entries)) { Write-Output ("ENTRY=" + $entry.Type + "|" + $entry.Ref + "|" + $entry.Outcome) }
"""
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "OK=True" in output
    assert f"MUTATIONS={5 + 2}" in output
    events = _events(log_path)
    image_rms = [e["argv"] for e in events if e["argv"][:2] == ["image", "rm"]]
    network_rms = [e["argv"] for e in events if e["argv"][:2] == ["network", "rm"]]
    expected_image_rms = [
        ["image", "rm", entry["ref"]]
        for entry in config_data["legacy_cleanup"]["images"]
    ]
    assert image_rms == expected_image_rms
    assert all(
        len(argv) == 3 and "-f" not in argv and "--force" not in argv
        for argv in image_rms
    )
    expected_network_rms = [
        ["network", "rm", entry["name"]]
        for entry in config_data["legacy_cleanup"]["networks"]
    ]
    assert network_rms == expected_network_rms
    for argv in [e["argv"] for e in events]:
        assert "prune" not in argv
        assert "all" not in argv
    remaining = json.loads(state_path.read_text(encoding="utf-8"))
    assert [image["Refs"] for image in remaining["images"]] == [
        ["postgres:19-bookworm"]
    ]
    assert remaining["networks"] == []

    second_log = tmp_path / "docker-log-second.jsonl"
    env2 = dict(env)
    env2["FAKE_DOCKER_LOG"] = str(second_log)
    body2 = r"""
$result = Invoke-LegacyResourceCleanup -Config $config -Authorized
Write-Output ("OK=" + $result.Ok)
Write-Output ("MUTATIONS=" + (@($result.Mutations).Count))
Write-Output ("ALREADY=" + (@($result.Entries | Where-Object { $_.Outcome -eq 'already-clean' }).Count))
Write-Output ("EXIT=" + $result.ExitCode)
"""
    result2 = _run_engine(tmp_path, body2, config_path, env=env2)
    output2 = result2.stdout + result2.stderr
    assert result2.returncode == 0, output2
    assert "OK=True" in output2
    assert "MUTATIONS=0" in output2
    assert "ALREADY=7" in output2
    assert "EXIT=0" in output2
    second_events = _events(second_log)
    assert not [
        e
        for e in second_events
        if e["argv"][:2] in (["image", "rm"], ["network", "rm"])
    ]


def test_legacy_preflight_blocks_id_label_and_in_use_mismatches(tmp_path: Path) -> None:
    config_data = _test_config(tmp_path)
    config_path = _write_config(tmp_path / "config.json", config_data)
    state = _legacy_state(config_data)
    # Mismatch the image id of the first entry.
    state["images"][0]["ID"] = "sha256:" + "b" * 64
    # Change the labels of the second entry.
    state["images"][1]["Labels"] = {"unexpected": "label"}
    # Reference the third image from a stopped container.
    state["containers"].append({
        "ID": "container-in-use",
        "Image": state["images"][2]["Refs"][0],
        "State": "exited",
        "Labels": {},
    })
    # Attach a container to the first legacy network.
    state["networks"][0]["Containers"] = {"container-attached": {}}
    env, _state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    body = r"""
$result = Invoke-LegacyResourceCleanup -Config $config -Authorized
Write-Output ("OK=" + $result.Ok)
Write-Output ("MUTATIONS=" + (@($result.Mutations).Count))
foreach ($entry in @($result.Entries)) { Write-Output ("ENTRY=" + $entry.Ref + "|" + $entry.Outcome) }
"""
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "OK=True" in output
    assert "MUTATIONS=3" in output  # the two unblocked images and the unblocked network
    assert "mkobi-frontend:node24-q|blocked" in output
    assert "mkobi-frontend-dev:node24-q|blocked" in output
    assert "mkobi/codex-gate:6728938|preserved" in output
    assert "mkobi-b07-d28dc1a3_default|preserved" in output
    events = _events(log_path)
    image_rms = [e["argv"] for e in events if e["argv"][:2] == ["image", "rm"]]
    assert image_rms == [
        ["image", "rm", "mkobi/nginx:plotly4-q"],
        ["image", "rm", "mkobi/nginx:node24-q"],
    ]
    network_rms = [e["argv"] for e in events if e["argv"][:2] == ["network", "rm"]]
    assert network_rms == [["network", "rm", "mkobi-b07-d28dc1a3-parity_default"]]


def test_makefile_legacy_cleanup_requires_explicit_confirmation(tmp_path: Path) -> None:
    config_data = _test_config(tmp_path)
    _write_config(tmp_path / "config.json", config_data)
    state = _legacy_state(config_data)
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    result = subprocess.run(
        [sys.executable, "-c", "pass"],
        capture_output=True,
    )
    assert result.returncode == 0
    # Drive the shipping Makefile target with the fake docker on PATH.
    head_before = json.loads(state_path.read_text(encoding="utf-8"))
    proc = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(_REPO_ROOT / "docker" / ".." / "Makefile.ps1"),
            "docker-lifecycle",
            "legacy-cleanup",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=_REPO_ROOT,
        env=env,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 2, output
    assert "refusal: confirmation-required" in output
    assert not [
        e
        for e in _events(log_path)
        if e["argv"][:2] in (["image", "rm"], ["network", "rm"])
    ]
    assert json.loads(state_path.read_text(encoding="utf-8")) == head_before


# ---------------------------------------------------------------------------
# Disk budgets and BuildKit policy
# ---------------------------------------------------------------------------


def test_disk_budget_refuses_low_space_and_reports_vhdx_separately(
    tmp_path: Path,
) -> None:
    config_data = _test_config(tmp_path)
    vhdx = tmp_path / "docker_data.vhdx"
    vhdx.write_bytes(b"0" * 4096)
    config_data["disk"]["vhdx"]["path"] = str(vhdx)
    config_data["disk"]["docker_vm"]["minimum_free"] = {"value": 100, "unit": "GiB"}
    config_data["disk"]["host"]["minimum_free"] = {"value": 50, "unit": "GiB"}
    config_path = _write_config(tmp_path / "config.json", config_data)
    body = r"""
$highHost = { param($drive) return [long](500GB) }
$highVm = { return [long](200GB) }
$high = Get-DiskBudgetReport -Config $config -HostFreeBytesProvider $highHost -DockerVmFreeBytesProvider $highVm
Write-Output ("HIGH_OK=" + $high.Ok)
Write-Output ("HIGH_EXIT=" + $high.ExitCode)
Write-Output ("HIGH_VHDX=" + $high.Vhdx.SizeBytes)
$lowHost = { param($drive) if ($drive -eq 'C') { return [long](1GB) } else { return [long](500GB) } }
$lowHostReport = Get-DiskBudgetReport -Config $config -HostFreeBytesProvider $lowHost -DockerVmFreeBytesProvider $highVm
Write-Output ("LOW_HOST_OK=" + $lowHostReport.Ok)
Write-Output ("LOW_HOST_REFUSAL=" + $lowHostReport.Refusal)
Write-Output ("LOW_HOST_EXIT=" + $lowHostReport.ExitCode)
$lowVm = { return [long](1GB) }
$lowVmReport = Get-DiskBudgetReport -Config $config -HostFreeBytesProvider $highHost -DockerVmFreeBytesProvider $lowVm
Write-Output ("LOW_VM_OK=" + $lowVmReport.Ok)
Write-Output ("LOW_VM_REFUSAL=" + $lowVmReport.Refusal)
Write-Output ("LOW_VM_EXIT=" + $lowVmReport.ExitCode)
"""
    result = _run_engine(tmp_path, body, config_path)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "HIGH_OK=True" in output
    assert "HIGH_EXIT=0" in output
    assert "HIGH_VHDX=4096" in output
    assert "LOW_HOST_OK=False" in output
    assert "LOW_HOST_REFUSAL=refusal: disk-pressure:host:C" in output
    assert "LOW_HOST_EXIT=1" in output
    assert "LOW_VM_OK=False" in output
    assert "LOW_VM_REFUSAL=refusal: disk-pressure:docker-vm" in output
    assert "LOW_VM_EXIT=1" in output

    # The native Docker VM probe parses df -Pk and refuses when below budget.
    state = {
        "df_output": (
            "Filesystem 1024-blocks Used Available Capacity Mounted\n"
            "overlay 1055762868 90312404 911746992 9% /\n"
        )
    }
    env, _state_path, _log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    probe_body = r"""
$report = Get-DiskBudgetReport -Config $config -HostFreeBytesProvider $highHost
Write-Output ("PROBE_OK=" + $report.Ok)
Write-Output ("PROBE_REFUSAL=" + $report.Refusal)
$vm = @($report.Checks | Where-Object { $_.Scope -eq 'docker-vm' })[0]
Write-Output ("PROBE_VM_OK=" + $vm.Ok)
Write-Output ("PROBE_VM_FREE=" + $vm.FreeBytes)
"""
    config_data["disk"]["docker_vm"]["minimum_free"] = {"value": 1024, "unit": "GiB"}
    config_data["disk"]["host"]["minimum_free"] = {"value": 1, "unit": "GiB"}
    _write_config(config_path, config_data)
    result_probe = _run_engine(tmp_path, probe_body, config_path, env=env)
    probe_output = result_probe.stdout + result_probe.stderr
    assert result_probe.returncode == 0, probe_output
    assert "PROBE_OK=False" in probe_output
    assert "PROBE_REFUSAL=refusal: disk-pressure:docker-vm" in probe_output
    assert "PROBE_VM_OK=False" in probe_output
    assert "PROBE_VM_FREE=933628919808" in probe_output


def test_buildkit_policy_is_configurable_and_builder_uses_declared_driver(
    tmp_path: Path,
) -> None:
    config_data = _test_config(tmp_path)
    config_data["buildkit"]["budgets"]["reserved_space"] = "7GiB"
    config_data["buildkit"]["budgets"]["max_used_space"] = "21GiB"
    config_data["buildkit"]["budgets"]["min_free_space"] = "3GiB"
    config_data["buildkit"]["budgets"]["policy"][-1]["max_used_space"] = "19GiB"
    config_data["buildkit"]["builder"]["config_path"] = str(
        tmp_path / "policy" / "buildkitd.toml"
    )
    config_path = _write_config(tmp_path / "config.json", config_data)
    state: dict[str, Any] = {"builders": {}}
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    body = f"""
$toml = Get-BuildKitPolicyToml -Config $config
Write-Output ("TOML_RESERVED=" + (($toml -split "`n") | Where-Object {{ $_ -match 'reservedSpace = "7GiB"' }}).Count)
Write-Output ("TOML_MAX=" + (($toml -split "`n") | Where-Object {{ $_ -match 'maxUsedSpace = "21GiB"' }}).Count)
Write-Output ("TOML_MIN=" + (($toml -split "`n") | Where-Object {{ $_ -match 'minFreeSpace = "3GiB"' }}).Count)
Write-Output ("TOML_WORKER=" + (($toml -split "`n") | Where-Object {{ $_ -eq '[worker.oci]' }}).Count)
$result = Initialize-BuildKitBuilder -Config $config -CheckoutRoot {_ps_quote(str(tmp_path))}
Write-Output ("BUILDER_OK=" + $result.Ok)
Write-Output ("BUILDER_DRIVER=" + $result.Driver)
Write-Output ("BUILDER_NAME=" + $result.BuilderName)
"""
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "TOML_RESERVED=1" in output
    assert "TOML_MAX=1" in output
    assert "TOML_MIN=1" in output
    assert "TOML_WORKER=1" in output
    assert "BUILDER_OK=True" in output
    assert "BUILDER_DRIVER=docker-container" in output
    assert "BUILDER_NAME=mkobi-lifecycle" in output
    toml_path = tmp_path / "policy" / "buildkitd.toml"
    assert toml_path.is_file()
    toml_text = toml_path.read_text(encoding="utf-8")
    assert 'reservedSpace = "7GiB"' in toml_text
    assert 'maxUsedSpace = "19GiB"' in toml_text
    assert "[[worker.oci.gcpolicy]]" in toml_text
    events = _events(log_path)
    creates = [e["argv"] for e in events if e["argv"][:2] == ["buildx", "create"]]
    assert len(creates) == 1
    assert "--driver" in creates[0] and "docker-container" in creates[0]
    assert "--buildkitd-config" in creates[0]
    assert str(toml_path) in creates[0]
    assert json.loads(state_path.read_text(encoding="utf-8"))["builders"] == {
        "mkobi-lifecycle": "docker-container"
    }
    assert not any("prune" in argv for e in events for argv in [e["argv"]])

    # A builder reporting a different driver is refused.
    config_data["buildkit"]["budgets"]["reserved_space"] = "8GiB"
    _write_config(config_path, config_data)
    state = {"builders": {"mkobi-lifecycle": "docker"}}
    state_path.write_text(json.dumps(state), encoding="utf-8")
    result_mismatch = _run_engine(tmp_path, body, config_path, env=env)
    mismatch_output = result_mismatch.stdout + result_mismatch.stderr
    assert result_mismatch.returncode == 0, mismatch_output
    assert (
        "BUILDER_OK=False" in mismatch_output
        or "refusal: buildkit-driver-mismatch" in mismatch_output
    )


# ---------------------------------------------------------------------------
# Makefile finish/cleanup integration
# ---------------------------------------------------------------------------


def _makefile_checkout(tmp_path: Path, name: str = "repo") -> tuple[Path, Path]:
    repo = tmp_path / name
    _copy_makefile_checkout(repo)
    linked = tmp_path / f"{name}-worktree"
    _git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    return repo, linked


def _stack_info(checkout: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    result = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(checkout / "Makefile.ps1"),
            "stack-info",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=checkout,
        env=env if env is not None else _clean_env(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    line = next(
        line for line in reversed(result.stdout.splitlines()) if line.startswith("{")
    )
    return json.loads(line)


def _makefile_event(log_path: Path) -> list[dict[str, Any]]:
    return _events(log_path)


def test_fullclean_uses_scoped_rmi_local_removes_isolated_volumes_and_fallback(
    tmp_path: Path,
) -> None:
    _repo, linked = _makefile_checkout(tmp_path)
    info = _stack_info(linked)
    dev = info["dev_project"]
    owned_ref = "mkobi/app:local"
    base_ref = "postgres:19-bookworm"
    state = {
        "networks": [
            {
                "ID": "net-dev",
                "Name": f"{dev}_default",
                "Labels": {
                    "com.docker.compose.project": dev,
                    "com.docker.compose.service": "app",
                },
            }
        ],
        "images": [
            {
                "ID": "sha256:" + "d" * 64,
                "Refs": [owned_ref],
                "Labels": {
                    "com.docker.compose.project": dev,
                    "com.docker.compose.service": "app",
                },
                "Config": {
                    "Labels": {
                        "com.docker.compose.project": dev,
                        "com.docker.compose.service": "app",
                    }
                },
            },
            {
                "ID": "sha256:" + "e" * 64,
                "Refs": [base_ref],
                "Labels": {},
                "Config": {"Labels": {}},
            },
        ],
        "volumes": [
            {
                "Name": "mkobi_postgres19_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_app_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_unmanaged_persistent_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_frontend_vite_cache",
                "Labels": {"com.docker.compose.project": dev},
            },
        ],
        "compose_images": {dev: [owned_ref, base_ref]},
    }
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    result = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(linked / "Makefile.ps1"),
            "fullclean",
            "--yes",
            "--worktree-only",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=linked,
        env=env,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    events = _makefile_event(log_path)
    all_argv = [e["argv"] for e in events]
    assert all("prune" not in argv for argv in all_argv)
    assert all("--rmi" not in argv or "all" not in argv for argv in all_argv)
    downs = [argv for argv in all_argv if "compose" == argv[0] and "down" in argv]
    assert len(downs) == 1, downs
    down = downs[0]
    assert "--rmi" in down and down[down.index("--rmi") + 1] == "local"
    assert "all" not in down
    assert "-v" not in down
    assert "--remove-orphans" in down
    assert "--profile" in down and "ci" in down
    image_rms = [argv for argv in all_argv if argv[:2] == ["image", "rm"]]
    assert image_rms == [["image", "rm", owned_ref]]
    volume_rms = [argv for argv in all_argv if argv[:2] == ["volume", "rm"]]
    assert volume_rms == [
        ["volume", "rm", "mkobi_postgres19_data"],
        ["volume", "rm", "mkobi_app_data"],
        ["volume", "rm", "mkobi_frontend_vite_cache"],
    ]
    remaining = json.loads(state_path.read_text(encoding="utf-8"))
    remaining_volumes = {volume["Name"] for volume in remaining["volumes"]}
    assert remaining_volumes == {"mkobi_unmanaged_persistent_data"}
    assert remaining["images"] and remaining["images"][0]["Refs"] == [base_ref]


def test_isolated_fullclean_removes_retained_worktree_volumes_regression(
    tmp_path: Path,
) -> None:
    """Regression: isolated terminal cleanup removes retained worktree project volumes.

    Observed defect: isolated worktree cleanup retained *_postgres*_data,
    *_app_data and *_redis*_data volumes because it applied global protected
    patterns. Isolated terminal cleanup must instead remove every declared
    project-owned volume for this checkout's projects after label verification,
    while foreign, unlabelled and unmanaged project volumes stay untouched.
    """
    repo, linked = _makefile_checkout(tmp_path, "repo-regression")
    info = _stack_info(linked)
    dev = info["dev_project"]
    test = info["test_project"]
    acceptance = info["acceptance_project"]
    owned_volumes = [
        (f"{test}_test_postgres19_data", test),
        (f"{test}_test_redis_data", test),
        (f"{dev}_postgres19_data", dev),
        (f"{dev}_app_data", dev),
        (f"{dev}_redis_data", dev),
        (f"{dev}_frontend_vite_cache", dev),
        (f"{acceptance}_acceptance_live_staging", acceptance),
    ]
    state = {
        "volumes": [
            {"Name": name, "Labels": {"com.docker.compose.project": project}}
            for name, project in owned_volumes
        ]
        + [
            {
                "Name": "foreign_postgres_data",
                "Labels": {"com.docker.compose.project": "other-checkout-project"},
            },
            {"Name": "unlabelled_persistent_data", "Labels": {}},
            {
                "Name": "mkobi_unmanaged_persistent_data",
                "Labels": {"com.docker.compose.project": dev},
            },
        ]
    }
    _commit_file(linked, "feature.txt", "unmerged cancellation work")
    env, state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    result = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(linked / "Makefile.ps1"),
            "fullclean",
            "--yes",
            "--worktree-only",
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=linked,
        env=env,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "dev: removed" in output
    assert "test: removed" in output
    assert "acceptance: removed" in output
    events = _makefile_event(log_path)
    all_argv = [event["argv"] for event in events]
    assert all("prune" not in argv for argv in all_argv)
    assert all("--rmi" not in argv or "all" not in argv for argv in all_argv)
    for argv in all_argv:
        if "compose" == argv[0] and "down" in argv:
            assert "-v" not in argv
    volume_rms = {argv[2] for argv in all_argv if argv[:2] == ["volume", "rm"]}
    assert volume_rms == {name for name, _project in owned_volumes}
    remaining = {
        volume["Name"] for volume in json.loads(state_path.read_text())["volumes"]
    }
    assert remaining == {
        "foreign_postgres_data",
        "unlabelled_persistent_data",
        "mkobi_unmanaged_persistent_data",
    }


def test_fullclean_resume_and_cancellation_paths_never_rerun_mandatory_stages(
    tmp_path: Path,
) -> None:
    # Explicit cancellation/abandonment path with --allow-unmerged.
    repo, linked = _makefile_checkout(tmp_path, "repo-cancel")
    _commit_file(linked, "feature.txt", "unmerged work")
    state: dict[str, Any] = {}
    env, _state_path, log_path, _opencode_log, _bin = _fake_env(tmp_path, state)
    refused = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(linked / "Makefile.ps1"),
            "fullclean",
            "--yes",
            "--worktree-only",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=linked,
        env=env,
    )
    refused_output = refused.stdout + refused.stderr
    assert refused.returncode == 1, refused_output
    assert "unmerged worktree" in refused_output
    assert _events(log_path) == []

    cancelled = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(linked / "Makefile.ps1"),
            "fullclean",
            "--yes",
            "--worktree-only",
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=linked,
        env=env,
    )
    cancelled_output = cancelled.stdout + cancelled.stderr
    assert cancelled.returncode == 0, cancelled_output
    assert "worktree-finish stage=" not in cancelled_output
    events = _events(log_path)
    assert not [
        e
        for e in events
        if e["argv"][:2]
        in (["image", "rm"], ["volume", "rm"], ["network", "rm"], ["container", "rm"])
    ]
    assert not [
        e for e in events if e["argv"][:1] == ["compose"] and "down" in e["argv"]
    ]

    # Resume-only cleanup after recorded integration success.
    repo2, linked2 = _makefile_checkout(tmp_path, "repo-resume")
    tip = _commit_file(linked2, "feature.txt", "integrated work")
    _write_integration_evidence(repo2, "feature", tip)
    state2: dict[str, Any] = {}
    env2, _state2, log2, _opencode2, _bin2 = _fake_env(tmp_path, state2)
    resumed = subprocess.run(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(linked2 / "Makefile.ps1"),
            "fullclean",
            "--yes",
            "--worktree-only",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=linked2,
        env=env2,
    )
    resumed_output = resumed.stdout + resumed.stderr
    assert resumed.returncode == 0, resumed_output
    assert "worktree-finish stage=" not in resumed_output
    assert "dev: nothing to remove" in resumed_output
    assert not [
        e for e in _events(log2) if e["argv"][:1] == ["compose"] and "down" in e["argv"]
    ]


# ---------------------------------------------------------------------------
# Unified five-surface read-only audit
# ---------------------------------------------------------------------------


def _make_docker_image(
    image_id: str, refs: list[str], labels: dict[str, str]
) -> dict[str, Any]:
    return {
        "ID": "sha256:" + image_id * 64,
        "Refs": refs,
        "Labels": labels,
        "Config": {"Labels": labels},
    }


def test_unified_five_surface_audit_groups_native_facts_and_is_read_only(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "primary"
    _init_git_repo(repo)
    orphan = tmp_path / "orphan-wt"
    active = tmp_path / "active-wt"
    suspended = tmp_path / "suspended-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature-orphan", str(orphan))
    _git(repo, "worktree", "add", "-q", "-b", "feature-active", str(active))
    _git(repo, "worktree", "add", "-q", "-b", "feature-suspended", str(suspended))
    orphan_tip = _commit_file(orphan, "orphan.txt", "orphan work")
    _commit_file(active, "active.txt", "active work")
    _write_integration_evidence(repo, "feature-orphan", orphan_tip)
    missing = tmp_path / "missing-env"
    sessions = _create_session_db(
        tmp_path / "opencode.db",
        [
            {"id": "ses_active", "directory": str(active), "active": True},
            {"id": "ses_suspended", "directory": str(suspended), "time_suspended": 123},
            {"id": "ses_missing", "directory": str(missing), "active": False},
        ],
    )
    orphan_project = _candidate_project(orphan, "mkobi")
    active_project = _candidate_project(active, "mkobi")
    state = {
        "containers": [
            {
                "ID": "active-container",
                "Names": "active-app",
                "Image": "mkobi/app:active",
                "State": "running",
                "Labels": {
                    "com.docker.compose.project": active_project,
                    "com.docker.compose.service": "app",
                    "com.docker.compose.project.working_dir": str(active),
                },
            },
            {
                "ID": "orphan-container",
                "Names": "orphan-app",
                "Image": "mkobi/app:local",
                "State": "exited",
                "Labels": {
                    "com.docker.compose.project": orphan_project,
                    "com.docker.compose.service": "app",
                    "com.docker.compose.project.working_dir": str(orphan),
                },
            },
        ],
        "networks": [
            {
                "ID": "net-orphan",
                "Name": f"{orphan_project}_default",
                "Labels": {"com.docker.compose.project": orphan_project},
            }
        ],
        "images": [
            _make_docker_image(
                "a",
                ["mkobi/app:active"],
                {
                    "com.docker.compose.project": active_project,
                    "com.docker.compose.service": "app",
                },
            ),
            _make_docker_image(
                "b",
                ["mkobi/app:local"],
                {
                    "com.docker.compose.project": orphan_project,
                    "com.docker.compose.service": "app",
                },
            ),
            _make_docker_image("c", ["postgres:19-bookworm"], {}),
        ],
        "volumes": [
            {
                "Name": "orphan_postgres_data",
                "Labels": {"com.docker.compose.project": orphan_project},
            },
            {
                "Name": "orphan_frontend_vite_cache",
                "Labels": {"com.docker.compose.project": orphan_project},
            },
            {
                "Name": "orphan_unmanaged_persistent_data",
                "Labels": {"com.docker.compose.project": orphan_project},
            },
        ],
    }
    env, state_path, log_path, _opencode_log, _bin = _fake_env(
        tmp_path, state, session_db=sessions
    )
    config_data = _test_config(
        tmp_path,
        {
            "opencode": {
                "database_path": str(sessions),
                "sessions_query": _load_config()["opencode"]["sessions_query"],
                "delete_command": ["opencode", "session", "delete"],
            }
        },
    )
    config_path = _write_config(tmp_path / "config.json", config_data)
    (orphan / ".ai" / "tmp").mkdir(parents=True)
    (orphan / ".ai" / "tmp" / "scratch.txt").write_text("scratch", encoding="utf-8")
    (orphan / ".ai" / "tmp" / "worktree-integration").mkdir(parents=True)
    (orphan / ".ai" / "tmp" / "worktree-integration" / "keep.json").write_text(
        "{}", encoding="utf-8"
    )
    (active / ".ai" / "tmp").mkdir(parents=True)
    (active / ".ai" / "tmp" / "scratch.txt").write_text("active", encoding="utf-8")
    _write_integration_evidence(repo, "feature-orphan", orphan_tip)

    state_before = state_path.read_text(encoding="utf-8")
    repo_status_before = _git(repo, "status", "--porcelain").stdout
    worktrees_before = _git(repo, "worktree", "list", "--porcelain").stdout
    refs_before = _git(repo, "for-each-ref").stdout
    body = r"""
$audit = Get-WorkingEnvironmentAudit -Config $config -CheckoutRoot REPO_ROOT
Write-Output (ConvertTo-DockerLifecycleJson -Value $audit)
""".replace("REPO_ROOT", _ps_quote(str(repo)))
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    audit = json.loads(
        next(line for line in output.splitlines() if line.startswith("{"))
    )

    assert audit["ReadOnly"] is True
    assert set(audit["Surfaces"]) == {
        "branch",
        "worktree",
        "agent_sessions",
        "docker_resources",
        "temporary_artifacts",
    }
    assert audit["Summary"]["Confirmed"] == 0
    assert audit["NativeFacts"]["SessionsAvailable"] is True
    assert audit["NativeFacts"]["DockerAvailable"] is True
    assert audit["CompletionEvidence"]["IntegrationRefs"]
    environments = {
        environment["Key"]: environment for environment in audit["Environments"]
    }
    for environment in environments.values():
        assert set(environment["Surfaces"]) == set(audit["Surfaces"])
        assert environment["Confirmed"] is False

    orphan_key = _normalized_path(orphan)
    orphan_env = environments[orphan_key]
    assert orphan_env["Classification"] == "CANDIDATE_REVIEW"
    assert orphan_env["OrphanCandidate"] is True
    assert orphan_env["Confirmed"] is False
    assert orphan_env["Ambiguous"] is False
    assert orphan_env["Surfaces"]["worktree"]["Registered"] is True
    assert orphan_env["Surfaces"]["worktree"]["Exists"] is True
    assert orphan_env["Surfaces"]["worktree"]["Clean"] is True
    assert orphan_env["Surfaces"]["worktree"]["Integrated"] is True
    assert orphan_env["Surfaces"]["worktree"]["ProtectedBranch"] is False
    assert len(orphan_env["Surfaces"]["branch"]["Branches"]) == 1
    assert orphan_env["Surfaces"]["branch"]["Branches"][0]["Name"] == "feature-orphan"
    assert len(orphan_env["Surfaces"]["branch"]["IntegrationRefs"]) == 1
    docker_surface = orphan_env["Surfaces"]["docker_resources"]
    assert docker_surface["Available"] is True
    assert any(
        project["Name"] == orphan_project for project in docker_surface["Projects"]
    )
    assert [c["Id"] for c in docker_surface["Containers"]] == ["orphan-container"]
    assert [n["Name"] for n in docker_surface["Networks"]] == [
        f"{orphan_project}_default"
    ]
    assert {v["Name"] for v in docker_surface["Volumes"]} == {
        "orphan_postgres_data",
        "orphan_frontend_vite_cache",
        "orphan_unmanaged_persistent_data",
    }
    assert any("mkobi/app:local" in image["Refs"] for image in docker_surface["Images"])
    build_cache = docker_surface["BuildCache"]
    assert build_cache["Ownership"] == "shared"
    assert build_cache["Manager"] == "native-buildkit-gc"
    assert build_cache["Disposition"] == "native-gc-managed-retained"
    assert build_cache["Retained"] is True
    assert build_cache["Removed"] is False
    assert build_cache["GlobalPrune"] is False
    assert build_cache["Builder"]
    assert build_cache["Driver"]
    temp_entries = {
        entry["Path"]: entry
        for entry in orphan_env["Surfaces"]["temporary_artifacts"]["Entries"]
    }
    assert temp_entries[".ai/tmp/scratch.txt"]["Protected"] is False
    protected_temp = [
        entry
        for entry in orphan_env["Surfaces"]["temporary_artifacts"]["Entries"]
        if entry["Path"].startswith(".ai/tmp/worktree-integration")
    ]
    assert protected_temp and all(
        entry["Protected"] is True for entry in protected_temp
    )
    ephemeral = {
        entry["Path"]: entry
        for entry in orphan_env["Surfaces"]["temporary_artifacts"]["Ephemeral"]
    }
    assert ephemeral[".env"]["Disposition"] == "protected"

    active_env = environments[_normalized_path(active)]
    assert active_env["Classification"] == "KEEP_ACTIVE"
    assert "active-session" in active_env["Reasons"]
    assert active_env["Surfaces"]["agent_sessions"]["ActiveCount"] == 1
    assert active_env["Surfaces"]["temporary_artifacts"]["Entries"]
    assert all(
        entry["Protected"] is True and entry["Reason"] == "active-session"
        for entry in active_env["Surfaces"]["temporary_artifacts"]["Entries"]
    )
    active_containers = active_env["Surfaces"]["docker_resources"]["Containers"]
    assert any(
        container["Project"] == active_project for container in active_containers
    )

    suspended_env = environments[_normalized_path(suspended)]
    assert suspended_env["Surfaces"]["worktree"]["Clean"] is True
    assert suspended_env["Surfaces"]["worktree"]["Integrated"] is True
    assert suspended_env["Classification"] == "KEEP_ACTIVE"
    assert "active-session" in suspended_env["Reasons"]
    assert suspended_env["Surfaces"]["agent_sessions"]["ActiveCount"] == 1
    suspended_sessions = suspended_env["Surfaces"]["agent_sessions"]["Sessions"]
    assert [session["State"] for session in suspended_sessions] == ["suspended"]

    missing_env = environments[_normalized_path(missing)]
    assert missing_env["Owner"]["Kind"] == "session-owner"
    assert missing_env["Surfaces"]["worktree"]["Exists"] is False
    assert missing_env["Classification"] == "RETAIN_FOR_PHASE_2"
    assert missing_env["Ambiguous"] is True
    assert missing_env["Surfaces"]["agent_sessions"]["Count"] == 1
    assert missing_env["Surfaces"]["agent_sessions"]["ActiveCount"] == 0

    unowned = environments["docker-unowned"]
    assert unowned["Classification"] == "RETAIN_FOR_PHASE_2"
    assert unowned["Ambiguous"] is True
    assert any(
        "postgres:19-bookworm" in image["Refs"]
        for image in unowned["Surfaces"]["docker_resources"]["Images"]
    )

    branch_protected = environments.get("branch:feat/react")
    assert branch_protected is not None
    assert branch_protected["Classification"] == "KEEP_ACTIVE"
    assert "protected-branch" in branch_protected["Reasons"]

    # Read-only proof: no mutating docker command and unchanged git/state.
    docker_events = _events(log_path)
    allowed_prefixes = (
        ["ps"],
        ["volume", "ls"],
        ["network", "ls"],
        ["image", "ls"],
        ["image", "inspect"],
    )
    for event in docker_events:
        argv = event["argv"]
        assert any(argv[: len(prefix)] == prefix for prefix in allowed_prefixes), argv
        assert "prune" not in argv
        assert "rm" not in argv
        assert "delete" not in argv
        assert "down" not in argv
        assert "create" not in argv
    assert state_path.read_text(encoding="utf-8") == state_before
    assert _git(repo, "status", "--porcelain").stdout == repo_status_before
    assert _git(repo, "worktree", "list", "--porcelain").stdout == worktrees_before
    assert _git(repo, "for-each-ref").stdout == refs_before


def test_read_only_audit_preserves_git_index_when_tracked_mtime_changes(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "primary"
    _init_git_repo(repo)
    sessions = _create_session_db(tmp_path / "opencode.db", [])
    state = {"containers": [], "networks": [], "images": [], "volumes": []}
    env, _state_path, _log_path, _opencode_log, _bin = _fake_env(
        tmp_path, state, session_db=sessions
    )
    config_data = _test_config(
        tmp_path,
        {
            "opencode": {
                "database_path": str(sessions),
                "sessions_query": _load_config()["opencode"]["sessions_query"],
                "delete_command": ["opencode", "session", "delete"],
            }
        },
    )
    config_path = _write_config(tmp_path / "config.json", config_data)

    marker = repo / "marker.txt"
    time.sleep(0.01)
    marker.write_text("base\n", encoding="utf-8")
    index_path = repo / ".git" / "index"
    index_before = index_path.read_bytes()
    body = r"""
$audit = Get-WorkingEnvironmentAudit -Config $config -CheckoutRoot REPO_ROOT
Write-Output ("READONLY=" + $audit.ReadOnly)
""".replace("REPO_ROOT", _ps_quote(str(repo)))
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "READONLY=True" in output
    assert index_path.read_bytes() == index_before


def _init_remote_default(repo: Path, tmp_path: Path) -> Path:
    remote = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", str(remote)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")
    return remote


def _write_git_wrapper(tmp_path: Path) -> tuple[Path, Path]:
    real_git = shutil.which("git")
    assert real_git is not None
    log_path = tmp_path / "git-calls.log"
    wrapper = tmp_path / "git-wrapper.ps1"
    wrapper.write_text(
        f"Add-Content -LiteralPath {_ps_quote(str(log_path))} "
        "-Value (($args | ForEach-Object { [string]$_ }) -join ' ')\n"
        f"& {_ps_quote(real_git)} @args\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8",
    )
    return wrapper, log_path


def test_git_inventory_accepts_remote_default_branch_ancestry(
    tmp_path: Path,
) -> None:
    """AC6/AC7/AC9: Integrated includes remote default ancestry and stays read-only."""
    repo = tmp_path / "primary"
    _init_git_repo(repo)
    _init_remote_default(repo, tmp_path)
    attached = tmp_path / "attached-wt"
    unmerged = tmp_path / "unmerged-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature-remote", str(attached))
    remote_tip = _commit_file(attached, "remote.txt", "remote work")
    _git(repo, "reset", "--hard", remote_tip)
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "branch", "feature-remote-sibling", remote_tip)
    _git(repo, "worktree", "add", "-q", "-b", "feature-unmerged", str(unmerged))
    _commit_file(unmerged, "unmerged.txt", "local only")

    sessions = _create_session_db(tmp_path / "opencode.db", [])
    state = {"containers": [], "networks": [], "images": [], "volumes": []}
    env, _state_path, _log_path, _opencode_log, _bin = _fake_env(
        tmp_path, state, session_db=sessions
    )
    wrapper, git_log = _write_git_wrapper(tmp_path)
    config_data = _test_config(
        tmp_path,
        {
            "opencode": {
                "database_path": str(sessions),
                "sessions_query": _load_config()["opencode"]["sessions_query"],
                "delete_command": ["opencode", "session", "delete"],
            },
        },
    )
    config_data["native_tools"]["git"] = str(wrapper)
    config_path = _write_config(tmp_path / "config.json", config_data)

    refs_before = _git(repo, "for-each-ref").stdout
    worktrees_before = _git(repo, "worktree", "list", "--porcelain").stdout
    body = r"""
$audit = Get-WorkingEnvironmentAudit -Config $config -CheckoutRoot REPO_ROOT
Write-Output (ConvertTo-DockerLifecycleJson -Value $audit)
""".replace("REPO_ROOT", _ps_quote(str(repo)))
    result = _run_engine(tmp_path, body, config_path, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    audit = json.loads(
        next(line for line in output.splitlines() if line.startswith("{"))
    )
    environments = {
        environment["Key"]: environment for environment in audit["Environments"]
    }

    attached_env = environments[_normalized_path(attached)]
    assert attached_env["Surfaces"]["worktree"]["Clean"] is True
    assert attached_env["Surfaces"]["worktree"]["Integrated"] is True
    assert attached_env["Surfaces"]["branch"]["Branches"][0]["Integrated"] is True
    assert attached_env["Classification"] == "CANDIDATE_REVIEW"
    assert attached_env["Reasons"] == ["clean-integrated-inactive-candidate"]

    sibling = environments["branch:feature-remote-sibling"]
    assert sibling["Surfaces"]["branch"]["Branches"][0]["Integrated"] is True
    assert sibling["Classification"] == "CANDIDATE_REVIEW"
    assert sibling["Reasons"] == ["clean-integrated-inactive-candidate"]

    unmerged_env = environments[_normalized_path(unmerged)]
    assert unmerged_env["Surfaces"]["worktree"]["Integrated"] is False
    assert unmerged_env["Surfaces"]["branch"]["Branches"][0]["Integrated"] is False
    assert unmerged_env["Classification"] == "RETAIN_FOR_PHASE_2"
    assert "clean-integrated-inactive-candidate" not in unmerged_env["Reasons"]

    git_calls = git_log.read_text(encoding="utf-8").splitlines()
    assert any(
        "symbolic-ref --quiet refs/remotes/origin/HEAD" in call for call in git_calls
    ), git_calls
    assert any(
        f"merge-base --is-ancestor {remote_tip} refs/remotes/origin/main" in call
        for call in git_calls
    ), git_calls
    forbidden = ("fetch", "push", "update-ref", "remote ", "branch -d", "branch -D")
    for call in git_calls:
        assert not any(token in call for token in forbidden), call
    assert _git(repo, "for-each-ref").stdout == refs_before
    assert _git(repo, "worktree", "list", "--porcelain").stdout == worktrees_before


def test_git_inventory_requires_resolvable_remote_default_head(
    tmp_path: Path,
) -> None:
    """AC5/AC6: an unresolvable symbolic ref grants no remote ancestry proof."""
    repo = tmp_path / "primary"
    _init_git_repo(repo)
    _init_remote_default(repo, tmp_path)
    attached = tmp_path / "attached-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature-remote", str(attached))
    remote_tip = _commit_file(attached, "remote.txt", "remote work")
    _git(repo, "reset", "--hard", remote_tip)
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "branch", "feature-remote-sibling", remote_tip)
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")

    config_data = _test_config(tmp_path)
    config_path = _write_config(tmp_path / "config.json", config_data)
    body = r"""
$inventory = Get-GitNativeInventory -Config $config -CheckoutRoot REPO_ROOT
Write-Output (ConvertTo-DockerLifecycleJson -Value $inventory)
""".replace("REPO_ROOT", _ps_quote(str(repo)))
    result = _run_engine(tmp_path, body, config_path)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    inventory = json.loads(
        next(line for line in output.splitlines() if line.startswith("{"))
    )
    worktree = next(
        item for item in inventory["Worktrees"] if item["Branch"] == "feature-remote"
    )
    assert worktree["Integrated"] is False
    branch = next(
        item
        for item in inventory["Branches"]
        if item["Name"] == "feature-remote-sibling"
    )
    assert branch["Integrated"] is False


# ---------------------------------------------------------------------------
# Whole-environment batch cleanup completeness
# ---------------------------------------------------------------------------


def _batch_scenario(
    tmp_path: Path,
    *,
    protected_volume: bool = False,
    active_session: bool = False,
    project_volumes: list[str] | None = None,
    external_volumes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    orphan = tmp_path / "orphan-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature-orphan", str(orphan))
    tip = _commit_file(orphan, "orphan.txt", "orphan work")
    _write_integration_evidence(repo, "feature-orphan", tip)
    (orphan / ".ai" / "tmp").mkdir(parents=True, exist_ok=True)
    (orphan / ".ai" / "tmp" / "scratch.txt").write_text("scratch", encoding="utf-8")
    sessions = _create_session_db(
        tmp_path / "opencode.db",
        [{"id": "ses_orphan", "directory": str(orphan), "active": active_session}],
    )
    project = _candidate_project(orphan, "mkobi")
    volumes = [
        {
            "Name": "orphan_frontend_vite_cache",
            "Labels": {"com.docker.compose.project": project},
        }
    ]
    if protected_volume:
        volumes.append({
            "Name": "orphan_postgres_data",
            "Labels": {"com.docker.compose.project": project},
        })
    for volume_name in project_volumes or []:
        volumes.append({
            "Name": volume_name,
            "Labels": {"com.docker.compose.project": project},
        })
    volumes.extend(external_volumes or [])
    state: dict[str, Any] = {
        "containers": [
            {
                "ID": "orphan-container",
                "Names": "orphan-app",
                "Image": "mkobi/app:local",
                "State": "exited",
                "Labels": {
                    "com.docker.compose.project": project,
                    "com.docker.compose.service": "app",
                },
            }
        ],
        "networks": [
            {
                "ID": "net-orphan",
                "Name": f"{project}_default",
                "Labels": {"com.docker.compose.project": project},
            }
        ],
        "images": [
            _make_docker_image(
                "f",
                ["mkobi/app:local"],
                {
                    "com.docker.compose.project": project,
                    "com.docker.compose.service": "app",
                },
            )
        ],
        "volumes": volumes,
    }
    env, state_path, log_path, opencode_log, _bin = _fake_env(
        tmp_path, state, session_db=sessions
    )
    config_data = _test_config(
        tmp_path,
        {
            "opencode": {
                "database_path": str(sessions),
                "sessions_query": _load_config()["opencode"]["sessions_query"],
                "delete_command": ["opencode", "session", "delete"],
            }
        },
    )
    config_path = _write_config(tmp_path / "config.json", config_data)
    return {
        "repo": repo,
        "orphan": orphan,
        "key": _normalized_path(orphan),
        "project": project,
        "session_db": sessions,
        "env": env,
        "state_path": state_path,
        "log_path": log_path,
        "opencode_log": opencode_log,
        "config_path": config_path,
    }


def _run_batch(
    tmp_path: Path,
    scenario: dict[str, Any],
    *,
    confirmed: bool,
    preflight: bool = False,
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    switches = ""
    if confirmed:
        switches += " -Confirmed"
    if preflight:
        switches += " -PreflightOnly"
    body = (
        "$result = Invoke-WorkingEnvironmentBatchCleanup -Config $config "
        f"-CheckoutRoot {_ps_quote(str(scenario['repo']))} "
        f"-EnvironmentKeys @({_ps_quote(str(scenario['key']))}){switches}\n"
        "Write-Output (ConvertTo-DockerLifecycleJson -Value $result)\n"
    )
    result = _run_engine(tmp_path, body, scenario["config_path"], env=scenario["env"])
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    payload = json.loads(
        next(line for line in output.splitlines() if line.startswith("{"))
    )
    return result, payload


def test_batch_cleanup_complete_removal_is_verified_and_idempotent(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=True)
    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["Complete"] is True, outcome
    assert outcome["Ok"] is True
    assert outcome["ExitCode"] == 0
    assert outcome["Confirmed"] is True
    assert outcome["Residuals"] == []
    key_result = outcome["Results"][0]
    assert key_result["Complete"] is True
    assert key_result["Mutations"]

    repo = scenario["repo"]
    orphan = scenario["orphan"]
    branch_refs = _git(repo, "for-each-ref", "--format=%(refname)", "refs/heads").stdout
    assert "refs/heads/feature-orphan" not in branch_refs
    assert str(orphan) not in _git(repo, "worktree", "list", "--porcelain").stdout
    assert not orphan.exists()
    connection = sqlite3.connect(scenario["session_db"])
    try:
        remaining = connection.execute("SELECT count(*) FROM session_v2").fetchone()[0]
    finally:
        connection.close()
    assert remaining == 0
    state = json.loads(scenario["state_path"].read_text(encoding="utf-8"))
    assert state["containers"] == []
    assert state["networks"] == []
    assert state["images"] == []
    assert state["volumes"] == []
    events = _events(scenario["log_path"])
    all_argv = [event["argv"] for event in events]
    assert all("prune" not in argv for argv in all_argv)
    assert all("--rmi" not in argv or "all" not in argv for argv in all_argv)
    container_rms = [
        argv for argv in all_argv if argv[:3] == ["container", "rm", "orphan-container"]
    ]
    assert len(container_rms) == 1
    network_rms = [
        argv for argv in all_argv if argv[:3] == ["network", "rm", "net-orphan"]
    ]
    assert len(network_rms) == 1
    image_rms = [argv for argv in all_argv if argv[:2] == ["image", "rm"]]
    assert image_rms == [["image", "rm", "mkobi/app:local"]]
    assert "-f" not in image_rms[0] and "--force" not in image_rms[0]
    volume_rms = [argv for argv in all_argv if argv[:2] == ["volume", "rm"]]
    assert volume_rms == [
        ["volume", "rm", "orphan_frontend_vite_cache"],
        ["volume", "rm", "orphan_postgres_data"],
    ]
    opencode_events = _events(scenario["opencode_log"])
    assert ["session", "delete", "ses_orphan"] in [
        entry["argv"] for entry in opencode_events
    ]

    # Second run is mutation-free and still verifies complete absence.
    events_before = len(events)
    opencode_before = len(opencode_events)
    _result2, outcome2 = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome2["Complete"] is True, outcome2
    assert outcome2["ExitCode"] == 0
    assert outcome2["Mutations"] == []
    new_events = _events(scenario["log_path"])[events_before:]
    mutating = [
        event["argv"]
        for event in new_events
        if event["argv"][:2]
        in (
            ["image", "rm"],
            ["volume", "rm"],
            ["network", "rm"],
            ["container", "rm"],
        )
        and "rm" in event["argv"]
        or (event["argv"][:1] == ["compose"] and "down" in event["argv"])
    ]
    assert mutating == []
    assert len(_events(scenario["opencode_log"])) == opencode_before


def test_batch_cleanup_reports_shared_build_cache_retained_not_removed(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=False)
    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["Complete"] is True, outcome
    assert outcome["ExitCode"] == 0
    build_cache = outcome["BuildCache"]
    assert build_cache["Ownership"] == "shared"
    assert build_cache["Manager"] == "native-buildkit-gc"
    assert build_cache["Disposition"] == "native-gc-managed-retained"
    assert build_cache["Retained"] is True
    assert build_cache["Removed"] is False
    assert build_cache["GlobalPrune"] is False
    assert build_cache["Builder"]
    assert build_cache["Driver"]
    completeness = outcome["Completeness"]
    assert completeness["Scope"] == "environment-owned-surfaces"
    assert completeness["SharedBuildCacheRetained"] is True
    assert completeness["SharedBuildCacheDisposition"] == "native-gc-managed-retained"
    assert not any(
        residual["Surface"] == "docker.build_cache" for residual in outcome["Residuals"]
    )
    events = _events(scenario["log_path"])
    assert all("prune" not in event["argv"] for event in events)
    assert all(event["argv"][:2] != ["buildx", "prune"] for event in events)


def test_batch_cleanup_removes_isolated_project_volumes_and_preserves_external_data(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(
        tmp_path,
        protected_volume=True,
        project_volumes=[
            "orphan_app_data",
            "orphan_redis_data",
            "orphan_test_postgres19_data",
        ],
        external_volumes=[
            {
                "Name": "foreign_postgres_data",
                "Labels": {"com.docker.compose.project": "other-project"},
            },
            {"Name": "unlabelled_persistent_data", "Labels": {}},
        ],
    )
    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["Complete"] is True, outcome
    assert outcome["Ok"] is True
    assert outcome["ExitCode"] == 0
    assert outcome["Residuals"] == []
    state = json.loads(scenario["state_path"].read_text(encoding="utf-8"))
    assert {volume["Name"] for volume in state["volumes"]} == {
        "foreign_postgres_data",
        "unlabelled_persistent_data",
    }
    events = _events(scenario["log_path"])
    volume_rms = [
        event["argv"] for event in events if event["argv"][:2] == ["volume", "rm"]
    ]
    assert {argv[2] for argv in volume_rms} == {
        "orphan_frontend_vite_cache",
        "orphan_postgres_data",
        "orphan_app_data",
        "orphan_redis_data",
        "orphan_test_postgres19_data",
    }
    assert not scenario["orphan"].exists()
    branch_refs = _git(
        scenario["repo"], "for-each-ref", "--format=%(refname)", "refs/heads"
    ).stdout
    assert "refs/heads/feature-orphan" not in branch_refs


def test_batch_cleanup_reports_unmanaged_project_volume_residual_nonzero(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(
        tmp_path,
        protected_volume=False,
        project_volumes=["orphan_unmanaged_persistent_data"],
    )
    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["Complete"] is False, outcome
    assert outcome["Ok"] is False
    assert outcome["ExitCode"] == 1
    residuals = outcome["Residuals"]
    assert any(
        residual["Surface"] == "docker.volume"
        and residual["Item"] == "orphan_unmanaged_persistent_data"
        and "protected" in residual["Reason"]
        for residual in residuals
    ), residuals
    state = json.loads(scenario["state_path"].read_text(encoding="utf-8"))
    assert [volume["Name"] for volume in state["volumes"]] == [
        "orphan_unmanaged_persistent_data"
    ]
    events = _events(scenario["log_path"])
    volume_rms = [
        event["argv"] for event in events if event["argv"][:2] == ["volume", "rm"]
    ]
    assert volume_rms == [["volume", "rm", "orphan_frontend_vite_cache"]]
    assert not scenario["orphan"].exists()
    branch_refs = _git(
        scenario["repo"], "for-each-ref", "--format=%(refname)", "refs/heads"
    ).stdout
    assert "refs/heads/feature-orphan" not in branch_refs


def test_batch_cleanup_requires_confirmation_and_refuses_active_sessions(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=False)
    state_before = scenario["state_path"].read_text(encoding="utf-8")
    _result, outcome = _run_batch(tmp_path, scenario, confirmed=False)
    assert outcome["ExitCode"] == 2
    assert outcome["Refusal"].startswith("refusal: confirmation-required")
    assert outcome["Mutations"] == []
    assert scenario["state_path"].read_text(encoding="utf-8") == state_before
    assert scenario["orphan"].exists()

    _result_preflight, preflight = _run_batch(
        tmp_path, scenario, confirmed=False, preflight=True
    )
    assert preflight["ExitCode"] == 0
    assert preflight["PreflightOnly"] is True
    assert preflight["Mutations"] == []
    assert scenario["state_path"].read_text(encoding="utf-8") == state_before
    assert scenario["orphan"].exists()

    active_tmp = tmp_path / "active-case"
    active_tmp.mkdir()
    active = _batch_scenario(active_tmp, protected_volume=False, active_session=True)
    active_state_before = active["state_path"].read_text(encoding="utf-8")
    _result_active, active_outcome = _run_batch(active_tmp, active, confirmed=True)
    assert active_outcome["ExitCode"] == 1
    assert active_outcome["Complete"] is False
    assert active_outcome["Results"][0]["Refused"] is True
    assert "active-session" in active_outcome["Refusal"]
    assert active_outcome["Mutations"] == []
    assert active["state_path"].read_text(encoding="utf-8") == active_state_before
    assert active["orphan"].exists()
    assert (
        "refs/heads/feature-orphan"
        in _git(
            active["repo"], "for-each-ref", "--format=%(refname)", "refs/heads"
        ).stdout
    )
    assert not [
        event
        for event in _events(active["log_path"])
        if event["argv"][:2]
        in (["image", "rm"], ["volume", "rm"], ["network", "rm"], ["container", "rm"])
    ]
    assert _events(active["opencode_log"]) == []


def test_batch_cleanup_leaves_active_reuse_environment_untouched(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=False)
    repo = scenario["repo"]
    reuse = tmp_path / "reuse-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature-reuse", str(reuse))
    reuse_tip = _commit_file(reuse, "reuse.txt", "reuse work")
    (reuse / ".ai" / "tmp").mkdir(parents=True, exist_ok=True)
    (reuse / ".ai" / "tmp" / "scratch.txt").write_text("reuse", encoding="utf-8")
    connection = sqlite3.connect(scenario["session_db"])
    try:
        connection.execute(
            "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("ses_reuse", str(reuse), "reuse", 1, None, 3, 3, None),
        )
        connection.commit()
    finally:
        connection.close()

    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["Complete"] is True, outcome
    assert reuse.exists()
    assert (
        "refs/heads/feature-reuse"
        in _git(repo, "for-each-ref", "--format=%(refname)", "refs/heads").stdout
    )
    assert (
        str(reuse).replace("\\", "/")
        in _git(repo, "worktree", "list", "--porcelain").stdout
    )
    assert _git(reuse, "rev-parse", "HEAD").stdout.strip() == reuse_tip
    assert (reuse / ".ai" / "tmp" / "scratch.txt").read_text(
        encoding="utf-8"
    ) == "reuse"
    connection = sqlite3.connect(scenario["session_db"])
    try:
        remaining = connection.execute(
            "SELECT count(*) FROM session_v2 WHERE id = 'ses_reuse'"
        ).fetchone()[0]
    finally:
        connection.close()
    assert remaining == 1


def test_batch_cleanup_rechecks_branch_tip_before_force_delete(
    tmp_path: Path,
) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=False)
    orphan = scenario["orphan"]
    hook = tmp_path / "advance-branch-hook.py"
    hook.write_text(
        "import pathlib\n"
        "import subprocess\n"
        f"worktree = pathlib.Path({str(orphan)!r})\n"
        "(worktree / 'race.txt').write_text('race\\n', encoding='utf-8')\n"
        "subprocess.run(['git', '-C', str(worktree), 'add', '-A'], check=True)\n"
        "subprocess.run(\n"
        "    ['git', '-C', str(worktree), '-c', 'user.email=race@example.invalid',\n"
        "     '-c', 'user.name=race', 'commit', '-q', '-m', 'race'],\n"
        "    check=True,\n"
        ")\n",
        encoding="utf-8",
    )
    state = json.loads(scenario["state_path"].read_text(encoding="utf-8"))
    state["container_rm_hook"] = [sys.executable, str(hook)]
    scenario["state_path"].write_text(json.dumps(state), encoding="utf-8")

    _result, outcome = _run_batch(tmp_path, scenario, confirmed=True)
    assert outcome["ExitCode"] == 1, outcome
    assert outcome["Complete"] is False
    assert not any("branch -D" in mutation for mutation in outcome["Mutations"]), (
        outcome
    )
    assert any(
        residual["Surface"] == "branch" and residual["Item"] == "feature-orphan"
        for residual in outcome["Residuals"]
    ), outcome
    branch_refs = _git(
        scenario["repo"], "for-each-ref", "--format=%(refname)", "refs/heads"
    ).stdout
    assert "refs/heads/feature-orphan" in branch_refs


def test_batch_cleanup_refuses_when_lifecycle_lock_is_held(tmp_path: Path) -> None:
    scenario = _batch_scenario(tmp_path, protected_volume=False)
    config = json.loads(scenario["config_path"].read_text(encoding="utf-8"))
    config["concurrency"]["lock_timeout_seconds"] = 1
    scenario["config_path"].write_text(json.dumps(config, indent=2), encoding="utf-8")
    state_before = scenario["state_path"].read_text(encoding="utf-8")

    marker = tmp_path / "holder.txt"
    hold_body = f"""
$action = {{
    Add-Content -LiteralPath {_ps_quote(str(marker))} -Value 'held'
    Start-Sleep -Milliseconds 3000
}}
Invoke-WithLifecycleLock -Config $config -CheckoutRoot {_ps_quote(str(scenario["repo"]))} -Name 'docker-cleanup' -Action $action | Out-Null
"""
    hold_script = _engine_script(tmp_path, hold_body, scenario["config_path"])
    holder = subprocess.Popen(
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(hold_script),
        ],
        cwd=tmp_path,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.time() + 10
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert marker.exists()
        body = (
            "$result = Invoke-WorkingEnvironmentBatchCleanup -Config $config "
            f"-CheckoutRoot {_ps_quote(str(scenario['repo']))} "
            f"-EnvironmentKeys @({_ps_quote(str(scenario['key']))}) -Confirmed\n"
            "Write-Output (ConvertTo-DockerLifecycleJson -Value $result)\n"
        )
        result = _run_engine(
            tmp_path, body, scenario["config_path"], env=scenario["env"]
        )
        output = result.stdout + result.stderr
        assert result.returncode != 0
        assert "cleanup-lock-timeout" in output
        assert scenario["state_path"].read_text(encoding="utf-8") == state_before
        assert scenario["orphan"].exists()
        branch_refs = _git(
            scenario["repo"], "for-each-ref", "--format=%(refname)", "refs/heads"
        ).stdout
        assert "refs/heads/feature-orphan" in branch_refs
    finally:
        holder.communicate(timeout=30)


# ---------------------------------------------------------------------------
# Concurrency / race protection
# ---------------------------------------------------------------------------


def test_lifecycle_lock_serialises_concurrent_cleanup_and_refuses_timeout(
    tmp_path: Path,
) -> None:
    config_data = _test_config(tmp_path)
    config_data["concurrency"]["lock_timeout_seconds"] = 10
    config_path = _write_config(tmp_path / "config.json", config_data)
    marker = tmp_path / "lock-trace.txt"
    body = f"""
$action = {{
    Add-Content -LiteralPath {_ps_quote(str(marker))} -Value 'start'
    Start-Sleep -Milliseconds 700
    Add-Content -LiteralPath {_ps_quote(str(marker))} -Value 'end'
}}
Invoke-WithLifecycleLock -Config $config -CheckoutRoot {_ps_quote(str(tmp_path))} -Name 'docker-cleanup' -Action $action | Out-Null
Write-Output 'LOCK_DONE'
"""
    first = _engine_script(tmp_path, body, config_path)
    time.sleep(0.01)
    second = _engine_script(tmp_path, body, config_path)
    process_one = subprocess.Popen(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(first)],
        cwd=tmp_path,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.25)
    process_two = subprocess.Popen(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(second)],
        cwd=tmp_path,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    first_out, first_err = process_one.communicate(timeout=30)
    second_out, second_err = process_two.communicate(timeout=30)
    assert process_one.returncode == 0, first_out + first_err
    assert process_two.returncode == 0, second_out + second_err
    assert marker.read_text(encoding="utf-8").splitlines() == [
        "start",
        "end",
        "start",
        "end",
    ]

    # A lock held beyond the configured deadline produces a named refusal.
    timeout_dir = tmp_path / "timeout-case"
    timeout_dir.mkdir()
    timeout_config = _test_config(timeout_dir)
    timeout_config["concurrency"]["lock_timeout_seconds"] = 1
    timeout_config_path = _write_config(timeout_dir / "config.json", timeout_config)
    hold_marker = timeout_dir / "hold.txt"
    hold_body = f"""
$action = {{
    Add-Content -LiteralPath {_ps_quote(str(hold_marker))} -Value 'held'
    Start-Sleep -Milliseconds 2200
}}
Invoke-WithLifecycleLock -Config $config -CheckoutRoot {_ps_quote(str(timeout_dir))} -Name 'docker-cleanup' -Action $action | Out-Null
"""
    wait_body = f"""
Invoke-WithLifecycleLock -Config $config -CheckoutRoot {_ps_quote(str(timeout_dir))} -Name 'docker-cleanup' -Action {{ Write-Output 'acquired' }} | Out-Null
"""
    hold_script = _engine_script(timeout_dir, hold_body, timeout_config_path)
    wait_script = _engine_script(timeout_dir, wait_body, timeout_config_path)
    holder = subprocess.Popen(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(hold_script)],
        cwd=timeout_dir,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.35)
    waiter = subprocess.Popen(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(wait_script)],
        cwd=timeout_dir,
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    wait_out, wait_err = waiter.communicate(timeout=30)
    holder.communicate(timeout=30)
    assert waiter.returncode != 0
    assert "refusal: cleanup-lock-timeout" in (wait_out + wait_err)
    assert holder.returncode == 0
