"""Contract for the production edge: IPv4 listening and the export policy.

The edge configuration and the Compose healthcheck are read as text and asserted
on the properties an operator must be able to rely on.

Why the IPv4 listen assertions exist. Docker publishes ``80:80`` as host IPv4 to
the container's IPv4 address, while nginx with a lone ``listen [::]:80;`` binds
an IPv6-only socket (nginx forces ``IPV6_V6ONLY`` when no IPv4 listen matches
the port). The published port then answers IPv4 clients with an empty reply. The
configuration must therefore carry an explicit IPv4 listen beside the IPv6 one.

The healthcheck must probe the IPv4 literal for the same reason: ``localhost``
resolves to ``::1`` first inside the image, so a ``localhost`` probe passes on
the IPv6 socket and masks exactly that regression.

Why the export policy assertions exist. The SPA document is served statically by
``location /`` and never crosses the application middleware, so this edge
template is the effective document policy. The rendered policy must allow the
two ``blob:`` sources the export needs -- the PNG chart image and the pdfmake
deflate worker -- without widening any other directive.

How the policy is verified, cheapest tier first:

1. The template is rendered with the entrypoint's own ``envsubst`` substitution
   and the resulting ``add_header`` value is asserted exactly.
2. ``docker run`` starts the production entrypoint
   (``/etc/nginx/entrypoint-render.sh`` + ``nginx -c /tmp/nginx.conf``) on a
   throwaway port and the policy is read from a live ``GET /`` response header.

The live tier needs a Docker daemon. It skips with a reason only when no daemon
is reachable (or the live tier is switched off with ``MKOBI_EDGE_LIVE_TIER=0``);
once a daemon is reachable, any failure of the live edge is a hard failure, so a
pristine checkout cannot pass the gate without the production path being served.

Negative controls recorded on baseline ``c796de11`` live in
``.ai/tmp/codex-b07-c796de11/`` and are reused verbatim: the image refusal and,
with only the image allowance, the worker refusal. That evidence is
operator-local and not committed, so each control is split in two: the
artifact-free invariant (the baseline policy text and the image-only template
render) always runs, while the recorded-provenance half (the exact JSON
comparison) is skipped when the evidence directory is absent. Point
``MKOBI_CSP_BASELINE_DIR`` at the directory holding the two JSON files to run
the provenance half. The final PNG/PDF download inspection on the shipped
candidate is Codex-owned and is not produced here.
"""

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE = _REPO_ROOT / "docker" / "nginx" / "nginx.conf.template"
_ENTRYPOINT_TEMPLATE = _REPO_ROOT / "docker" / "nginx" / "entrypoint-render.sh"
_COMPOSE = _REPO_ROOT / "docker" / "docker-compose.yml"

_HTTP_LISTEN_IPV4 = "listen 80;"
_HTTP_LISTEN_IPV6 = "listen [::]:80;"
_NGINX_HEALTHCHECK_TARGET = "http://127.0.0.1/"

# The only variable the production entrypoint substitutes.
_RENDERED_BODY_SIZE = "512m"

# Baseline evidence recorded on candidate c796de11 (Codex-owned, operator-local).
# It is not committed; MKOBI_CSP_BASELINE_DIR overrides the directory that holds
# the two JSON files so an operator can point at their own copy.
_DEFAULT_BASELINE_EVIDENCE = _REPO_ROOT / ".ai" / "tmp" / "codex-b07-c796de11"
_BASELINE_EVIDENCE = Path(
    os.environ.get("MKOBI_CSP_BASELINE_DIR", str(_DEFAULT_BASELINE_EVIDENCE))
)
_BASELINE_IMAGE_REFUSAL = _BASELINE_EVIDENCE / "export-csp-baseline.json"
_BASELINE_WORKER_REFUSAL = _BASELINE_EVIDENCE / "export-worker-csp-baseline.json"
_BASELINE_IMAGE_REFUSAL_JSON = (
    '{"directive": "img-src", "blocked": "blob", "source": "", "line": 0}'
)
_BASELINE_WORKER_REFUSAL_JSON = (
    '{"directive": "worker-src", "blocked": "blob", '
    '"source": "http://127.0.0.1:18723/assets/pdfmake-Cm0-0bPI.js", "line": 2}'
)
_BASELINE_WORKER_REFUSALS = 11

# The policy recorded on baseline c796de11: no blob: in img-src and no
# worker-src, which is what produced both refusals.
_BASELINE_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'"
)

# The exact rendered policy. Every directive is pinned so a future edit cannot
# silently broaden script-src, connect-src, frame-ancestors or default-src.
_EXPECTED_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "worker-src 'self' blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'"
)

# Directives whose sources must never gain the export allowances.
_UNBROADENED_DIRECTIVES = ("default-src", "script-src", "connect-src")

# The embedder refusal is a separate invariant, pinned by its own value.
_FRAME_ANCESTORS = ["'none'"]

# The upstream base image of the production ``frontend-nginx`` build stage.
_EDGE_BASE_IMAGE = os.environ.get("MKOBI_EDGE_BASE_IMAGE", "nginx:1.27-alpine")

# The server name the edge is configured for; nginx treats a Host it does not
# list as its own default server, so the live request must carry it.
_EDGE_HOST_HEADER = "localhost"

_LIVE_TIMEOUT_SECONDS = 60.0
_LIVE_PORT_ATTEMPTS = 20
_LIVE_POLL_SECONDS = 0.5


def _active_lines(path: Path) -> list[str]:
    """Config lines with whole-line ``#`` comments removed."""
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _active_config(text: str) -> str:
    """Config text without whole-line ``#`` comments (the inactive HTTPS block)."""
    return "\n".join(
        line for line in text.splitlines() if not line.strip().startswith("#")
    )


def _strip_envsubst_variables(text: str) -> str:
    """Simulate ``envsubst '${NGINX_CLIENT_MAX_BODY_SIZE}'`` over the template.

    Only the entrypoint's declared variable is replaced; every other ``$`` token
    (nginx's own ``$uri``, ``$host``, ...) must survive untouched.
    """
    return text.replace("${NGINX_CLIENT_MAX_BODY_SIZE}", _RENDERED_BODY_SIZE)


def _rendered_config() -> str:
    template_text = _TEMPLATE.read_text(encoding="utf-8")
    assert "${NGINX_CLIENT_MAX_BODY_SIZE}" in template_text, (
        "the entrypoint renders ${NGINX_CLIENT_MAX_BODY_SIZE}; the template no "
        "longer carries it, so the render simulation would be vacuous"
    )
    rendered = _strip_envsubst_variables(template_text)
    assert "0m;" not in rendered, "an undeclared variable survived the render"
    return _active_config(rendered)


def _csp_directives(policy: str) -> dict[str, list[str]]:
    directives: dict[str, list[str]] = {}
    for clause in policy.split(";"):
        tokens = clause.split()
        if tokens:
            directives[tokens[0]] = tokens[1:]
    return directives


def _missing_evidence_reason(path: Path) -> str:
    """Skip reason for provenance half when the operator-local evidence is absent."""
    return (
        f"recorded CSP evidence {path} is operator-local and absent; "
        "set MKOBI_CSP_BASELINE_DIR to the directory that holds it"
    )


def _rendered_policy() -> str:
    matches: list[str] = re.findall(
        r'add_header\s+Content-Security-Policy\s+"([^"]*)"\s+always;',
        _rendered_config(),
    )
    assert len(matches) == 1, (
        "the rendered edge config must declare exactly one Content-Security-Policy header"
    )
    return matches[0]


def _image_allowance_only(template_text: str) -> str:
    """Baseline-plus-image probe: ``blob:`` in img-src, no ``worker-src``."""
    return template_text.replace(
        "img-src 'self' data: blob:; worker-src 'self' blob:;",
        "img-src 'self' data: blob:;",
    )


def _csp_header_values(headers: list[tuple[str, str]]) -> list[str]:
    return [
        value for name, value in headers if name.lower() == "content-security-policy"
    ]


def _export_policy_failures(policy: str) -> list[str]:
    """Name every export assertion a policy fails. Empty means it grants both."""
    directives = _csp_directives(policy)
    failures: list[str] = []
    if directives.get("img-src") != ["'self'", "data:", "blob:"]:
        failures.append(
            f"img-src must be \"'self' data: blob:\"; got {directives.get('img-src')}"
        )
    if directives.get("worker-src") != ["'self'", "blob:"]:
        failures.append(
            f"worker-src must be \"'self' blob:\"; got {directives.get('worker-src')}"
        )
    for directive in _UNBROADENED_DIRECTIVES:
        if directives.get(directive) != ["'self'"]:
            failures.append(
                f"{directive} must remain \"'self'\"; got {directives.get(directive)}"
            )
    if directives.get("frame-ancestors") != _FRAME_ANCESTORS:
        failures.append(
            f"frame-ancestors must remain {_FRAME_ANCESTORS}; "
            f"got {directives.get('frame-ancestors')}"
        )
    return failures


def _docker_available() -> bool:
    if os.environ.get("MKOBI_EDGE_LIVE_TIER", "1") == "0":
        return False
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=_LIVE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0


def _running_in_container() -> bool:
    return Path("/.dockerenv").exists()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _origin_host(port: int) -> str:
    """How this process reaches the port the edge published on the host.

    Inside the container gate the host loopback is not the daemon's host, so the
    published port is reached through the desktop host alias; on the host the
    daemon publishes on the loopback the process already shares.
    """
    return (
        f"host.docker.internal:{port}"
        if _running_in_container()
        else f"127.0.0.1:{port}"
    )


def _fetch_headers(origin_host: str) -> list[tuple[str, str]]:
    connection = http.client.HTTPConnection(origin_host, timeout=5)
    try:
        connection.request(
            "GET",
            "/",
            headers={"Host": _EDGE_HOST_HEADER, "Connection": "close"},
        )
        response = connection.getresponse()
        assert response.status == 200, f"the edge answered {response.status} for GET /"
        return [(name, value) for name, value in response.getheaders()]
    finally:
        connection.close()


def _wait_for_headers(
    origin_host: str, run: subprocess.Popen[bytes]
) -> list[tuple[str, str]]:
    """Poll ``GET /`` until the edge answers, or fail with the edge's own output."""
    last_error: Exception | None = None
    for _ in range(_LIVE_PORT_ATTEMPTS):
        if run.poll() is not None:
            _, stderr = run.communicate()
            raise AssertionError(
                f"the edge exited before answering: {stderr.decode(errors='replace').strip()}"
            )
        try:
            return _fetch_headers(origin_host)
        except (OSError, AssertionError) as error:
            last_error = error
            time.sleep(_LIVE_POLL_SECONDS)
    raise AssertionError(f"the live edge never answered on {origin_host}: {last_error}")


def _docker_rm(container_name: str) -> None:
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        check=False,
        timeout=_LIVE_TIMEOUT_SECONDS,
    )


@contextmanager
def _live_edge_headers(template_text: str) -> Iterator[list[tuple[str, str]]]:
    """Serve ``template_text`` through the real production entrypoint.

    The rendered template is a temp copy of the repository's template with the
    single substituted variable applied. nginx itself renders ``/tmp/nginx.conf``
    inside the container through ``entrypoint-render.sh``; the header read back
    is the one nginx emits, not a source-text match.
    """
    if not _docker_available():
        pytest.skip("a Docker daemon is required for the live production edge check")

    port = _free_port()
    container_name = f"mkobi-edge-live-{os.getpid()}"
    workdir = Path(tempfile.mkdtemp(prefix="mkobi-edge-live-"))
    template_copy = workdir / "nginx.conf.template"
    template_copy.write_text(_strip_envsubst_variables(template_text), encoding="utf-8")

    _docker_rm(container_name)
    run = subprocess.Popen(
        [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "-p",
            f"127.0.0.1:{port}:80",
            "-e",
            f"NGINX_CLIENT_MAX_BODY_SIZE={_RENDERED_BODY_SIZE}",
            "--add-host",
            "app:127.0.0.1",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/var/cache/nginx",
            "--tmpfs",
            "/var/run",
            "--entrypoint",
            "/etc/nginx/entrypoint-render.sh",
            "-v",
            f"{template_copy}:/etc/nginx/nginx.conf.template:ro",
            "-v",
            f"{_ENTRYPOINT_TEMPLATE}:/etc/nginx/entrypoint-render.sh:ro",
            _EDGE_BASE_IMAGE,
            "nginx",
            "-c",
            "/tmp/nginx.conf",
            "-g",
            "daemon off;",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        yield _wait_for_headers(_origin_host(port), run)
    finally:
        _docker_rm(container_name)
        if run.poll() is None:
            run.kill()
        try:
            run.communicate(timeout=_LIVE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            run.kill()
            run.communicate()


def test_template_listens_on_ipv4() -> None:
    """The edge binds an IPv4 socket, so the published port reaches the SPA."""
    lines = _active_lines(_TEMPLATE)
    assert _HTTP_LISTEN_IPV4 in lines, (
        "docker/nginx/nginx.conf.template must contain an IPv4 listen "
        "directive; without it Docker's published IPv4 port gets an empty reply"
    )


def test_template_keeps_ipv6_on_the_same_port() -> None:
    """IPv6 support on port 80 is retained beside the IPv4 listener."""
    lines = _active_lines(_TEMPLATE)
    assert _HTTP_LISTEN_IPV6 in lines


def test_template_does_not_force_ipv6_only() -> None:
    """No ``ipv6only`` flag: the IPv4 and IPv6 sockets stay separate and plain."""
    assert "ipv6only" not in _TEMPLATE.read_text(encoding="utf-8")


def test_template_keeps_ipv4_api_and_health_proxying() -> None:
    """The proxied prefixes and the SPA fallback survive untouched."""
    lines = _active_lines(_TEMPLATE)
    assert "location /api {" in lines
    assert "location ~ ^/health(/detailed)?$ {" in lines
    assert "location / {" in lines
    assert "proxy_pass http://app:8000;" in lines
    assert "try_files $uri $uri/ /index.html;" in lines


def test_healthcheck_probes_the_ipv4_literal() -> None:
    """The edge probe targets the IPv4 literal, so an IPv6-only edge fails readiness."""
    compose = _COMPOSE.read_text(encoding="utf-8")
    assert _NGINX_HEALTHCHECK_TARGET in compose
    assert '"http://localhost/"' not in compose


def test_rendered_policy_allows_export_blobs() -> None:
    """The post-envsubst policy grants the PNG image blob and the pdfmake worker blob."""
    policy = _rendered_policy()
    assert "img-src 'self' data: blob:" in policy
    assert "worker-src 'self' blob:" in policy


def test_rendered_policy_is_exactly_the_export_allowances() -> None:
    """Directive-set equality: the export grant must not widen any other source."""
    policy = _rendered_policy()
    directives = _csp_directives(policy)

    for directive in _UNBROADENED_DIRECTIVES:
        assert directives[directive] == ["'self'"], (
            f"{directive} must remain exactly 'self'; got {directives.get(directive)}"
        )
    assert directives["frame-ancestors"] == _FRAME_ANCESTORS
    assert directives.get("img-src") == ["'self'", "data:", "blob:"]
    assert directives.get("worker-src") == ["'self'", "blob:"]
    assert directives.get("style-src") == ["'self'", "'unsafe-inline'"]
    assert directives.get("font-src") == ["'self'"]
    assert "blob:" not in directives["script-src"]
    assert "unsafe-eval" not in policy

    # Key order and exact spacing are pinned so an edit cannot pass by accident.
    assert policy == _EXPECTED_CSP
    assert list(directives) == [
        "default-src",
        "script-src",
        "style-src",
        "img-src",
        "worker-src",
        "font-src",
        "connect-src",
        "frame-ancestors",
    ]


def test_rendered_policy_keeps_nginx_own_variables() -> None:
    """Only the body-size variable is substituted; nginx's own ``$`` tokens survive."""
    rendered = _rendered_config()
    assert f"client_max_body_size {_RENDERED_BODY_SIZE};" in rendered
    assert "$uri" in rendered
    assert "$host" in rendered


def test_baseline_policy_has_no_image_blob() -> None:
    """Artifact-free invariant: the baseline policy never granted img-src blob:."""
    assert "blob:" not in _csp_directives(_BASELINE_POLICY)["img-src"]


@pytest.mark.skipif(
    not _BASELINE_IMAGE_REFUSAL.is_file(),
    reason=_missing_evidence_reason(_BASELINE_IMAGE_REFUSAL),
)
def test_baseline_refused_the_png_blob() -> None:
    """Recorded provenance: baseline c796de11 recorded an img-src/blob refusal."""
    recorded = json.loads(_BASELINE_IMAGE_REFUSAL.read_text(encoding="utf-8"))
    assert len(recorded["violations"]) == 1
    assert json.dumps(recorded["violations"][0]) == _BASELINE_IMAGE_REFUSAL_JSON


def test_image_only_allowance_leaves_the_worker_refused() -> None:
    """Artifact-free invariant: img-src blob: alone leaves no worker-src allowance."""
    template_text = _TEMPLATE.read_text(encoding="utf-8")
    image_only = _image_allowance_only(template_text)
    assert image_only != template_text
    policy = re.findall(
        r'add_header\s+Content-Security-Policy\s+"([^"]*)"\s+always;',
        _active_config(image_only),
    )
    assert len(policy) == 1
    directives = _csp_directives(policy[0])
    assert directives["img-src"] == ["'self'", "data:", "blob:"]
    assert "worker-src" not in directives
    # No worker-src means the worker falls back to default-src, which has no blob:.
    assert "blob:" not in directives["default-src"]


@pytest.mark.skipif(
    not _BASELINE_WORKER_REFUSAL.is_file(),
    reason=_missing_evidence_reason(_BASELINE_WORKER_REFUSAL),
)
def test_baseline_image_only_allowance_still_refused_the_worker() -> None:
    """Recorded provenance: img-src blob: alone left no worker-src for the worker."""
    recorded = json.loads(_BASELINE_WORKER_REFUSAL.read_text(encoding="utf-8"))
    violations = recorded["violations"]
    assert len(violations) == _BASELINE_WORKER_REFUSALS
    assert all(json.dumps(item) == _BASELINE_WORKER_REFUSAL_JSON for item in violations)


def test_live_entrypoint_serves_the_export_policy() -> None:
    """The real production entrypoint must serve the exact export policy once."""
    with _live_edge_headers(_TEMPLATE.read_text(encoding="utf-8")) as headers:
        values = _csp_header_values(headers)
    assert len(values) == 1, (
        f"expected one CSP header on the SPA document, got {values}"
    )
    assert values[0] == _EXPECTED_CSP


def test_live_entrypoint_with_image_only_allowance_refuses_the_worker() -> None:
    """Live negative control: the image-only template serves a policy refusing the worker."""
    image_only = _image_allowance_only(_TEMPLATE.read_text(encoding="utf-8"))
    with _live_edge_headers(image_only) as headers:
        values = _csp_header_values(headers)
    assert len(values) == 1
    directives = _csp_directives(values[0])
    assert directives["img-src"] == ["'self'", "data:", "blob:"]
    assert "worker-src" not in directives
    assert any(
        failure.startswith("worker-src")
        for failure in _export_policy_failures(values[0])
    )
