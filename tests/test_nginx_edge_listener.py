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

Why the TLS listener assertions exist (OPS-019). The production edge terminates
TLS: 443 serves the SPA and proxies the API over TLS, and 80 redirects to the
configured public host while keeping ``/health`` on plain HTTP for the container
probe. The certificate and private key are operator-supplied read-only mounts;
the entrypoint refuses to start when TLS is enabled and either file is absent or
unreadable, so a broken certificate delivery fails at deploy. The live tier mints
a throwaway self-signed certificate (never committed) and checks a real TLS
handshake plus the HTTP redirect.

Why the upstream re-resolution assertions exist. A literal ``proxy_pass
http://app:8000`` resolves ``app`` once at configuration load; recreating the
app container on a deploy leaves the edge on a stale address and answering 502.
The edge therefore names Docker's embedded DNS and proxies through a variable
upstream, so the app is re-resolved within the configured window without
recreating nginx. The same template owns the access-log contract: request and
upstream timings are recorded, the referer is dropped, and the deprecated
credential-bearing temp-password path is mapped to a static label so its
one-time handle never reaches the log.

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

The live tier needs a Docker daemon and the ``openssl`` CLI (to mint a
throwaway certificate). It skips with a reason only when a prerequisite is
unavailable -- no daemon, no ``openssl``, or the live tier is switched off with
``MKOBI_EDGE_LIVE_TIER=0``; once both are available, any failure of the live edge
is a hard failure, so a pristine checkout cannot pass the gate without the
production path being served.

Negative controls recorded on baseline ``c796de11`` live in
``.ai/tmp/codex-b07-c796de11/``: the image refusal and, with only the image
allowance, the worker refusal. That evidence is operator-local and not
committed, so each control is split in two: an artifact-free invariant always
runs (the image-only template render, and a negative control that removes the
``img-src`` ``blob:`` allowance from the real rendered policy), while the
recorded-provenance half -- the exact JSON comparison -- needs the directory
named by ``MKOBI_CSP_BASELINE_DIR``. Unset, absent evidence skips with its
truthful reason; set, an empty, missing, non-directory, incomplete, unreadable,
malformed or unexpected evidence path fails the run instead of skipping, so a
mistyped path cannot fake coverage. The final PNG/PDF download inspection on the
shipped candidate is Codex-owned and is not produced here.
"""

import http.client
import json
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE = _REPO_ROOT / "docker" / "nginx" / "nginx.conf.template"
_ENTRYPOINT_TEMPLATE = _REPO_ROOT / "docker" / "nginx" / "entrypoint-render.sh"
_COMPOSE = _REPO_ROOT / "docker" / "docker-compose.yml"
_DOCKERFILE = _REPO_ROOT / "docker" / "Dockerfile"

# The production edge stage and the base image its single ``FROM`` pins. The
# literal is the qualification record: a revert, a silent re-pin or a dropped
# digest must fail the provenance test below, not drift unnoticed.
_EDGE_STAGE = "frontend-nginx"
_EDGE_FROM = re.compile(rf"^FROM\s+(?P<ref>\S+)\s+AS\s+{_EDGE_STAGE}\s*$", re.MULTILINE)
_EXPECTED_EDGE_BASE = (
    "nginx:1.30.8-alpine@"
    "sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3"
)

_HTTP_LISTEN_IPV4 = "listen 80;"
_HTTP_LISTEN_IPV6 = "listen [::]:80;"
_TLS_LISTEN_IPV4 = "listen 443 ssl;"
_TLS_LISTEN_IPV6 = "listen [::]:443 ssl;"
_NGINX_HEALTHCHECK_TARGET = "http://127.0.0.1/health"

# The rendered TLS inputs. The certificate and key are container paths the
# compose file mounts read-only; the public host is the target of the HTTP
# redirect. The values are deliberately invalid test placeholders, never a real
# domain or certificate.
_RENDERED_TLS_CERTIFICATE = "/etc/nginx/tls/cert.pem"
_RENDERED_TLS_CERTIFICATE_KEY = "/etc/nginx/tls/key.pem"
_RENDERED_PUBLIC_HOST = "edge.test.invalid"
_TLS_HSTS = (
    'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;'
)

# The only variables the production entrypoint substitutes.
_RENDERED_BODY_SIZE = "512m"
_RENDER_PLACEHOLDERS = (
    "${NGINX_CLIENT_MAX_BODY_SIZE}",
    "${NGINX_TLS_CERTIFICATE}",
    "${NGINX_TLS_CERTIFICATE_KEY}",
    "${NGINX_PUBLIC_HOST}",
)

# Baseline evidence recorded on candidate c796de11 (Codex-owned, operator-local).
# It is not committed; MKOBI_CSP_BASELINE_DIR names the directory that holds the
# two JSON files so an operator can point at their own copy. Setting the variable
# is an explicit request, so an unusable directory fails instead of skipping.
_CSP_BASELINE_DIR_VARIABLE = "MKOBI_CSP_BASELINE_DIR"
_DEFAULT_BASELINE_EVIDENCE = _REPO_ROOT / ".ai" / "tmp" / "codex-b07-c796de11"
_CSP_BASELINE_OVERRIDE = os.environ.get(_CSP_BASELINE_DIR_VARIABLE)
_CSP_BASELINE_EXPLICIT = _CSP_BASELINE_DIR_VARIABLE in os.environ
_BASELINE_EVIDENCE = Path(_CSP_BASELINE_OVERRIDE or str(_DEFAULT_BASELINE_EVIDENCE))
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

# The server name the edge is configured for; nginx treats a Host it does not
# list as its own default server, so the live request must carry it.
_EDGE_HOST_HEADER = "localhost"

_LIVE_TIMEOUT_SECONDS = 60.0
_LIVE_PORT_ATTEMPTS = 20
_LIVE_POLL_SECONDS = 0.5


def _dockerfile_edge_base() -> str:
    """Return the single base reference of the ``frontend-nginx`` stage.

    Parsed lazily, per call, so a malformed Dockerfile fails the live tier and
    the provenance test instead of breaking collection of the whole module.
    """
    matches = list(_EDGE_FROM.finditer(_DOCKERFILE.read_text(encoding="utf-8")))
    assert len(matches) == 1, (
        f"expected exactly one 'FROM ... AS {_EDGE_STAGE}' line in {_DOCKERFILE}, "
        f"found {len(matches)}"
    )
    return matches[0].group("ref")


def _edge_base_image() -> str:
    """The base image the live tier starts: an override, else the Dockerfile pin."""
    return os.environ.get("MKOBI_EDGE_BASE_IMAGE") or _dockerfile_edge_base()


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
    """Simulate the entrypoint's declared ``envsubst`` variable list.

    Only the entrypoint's declared variables are replaced; every other ``$``
    token (nginx's own ``$uri``, ``$host``, ``$request_uri``, ...) must survive
    untouched.
    """
    rendered = text.replace("${NGINX_CLIENT_MAX_BODY_SIZE}", _RENDERED_BODY_SIZE)
    rendered = rendered.replace("${NGINX_TLS_CERTIFICATE}", _RENDERED_TLS_CERTIFICATE)
    rendered = rendered.replace(
        "${NGINX_TLS_CERTIFICATE_KEY}", _RENDERED_TLS_CERTIFICATE_KEY
    )
    return rendered.replace("${NGINX_PUBLIC_HOST}", _RENDERED_PUBLIC_HOST)


def _rendered_config() -> str:
    template_text = _TEMPLATE.read_text(encoding="utf-8")
    for placeholder in _RENDER_PLACEHOLDERS:
        assert placeholder in template_text, (
            f"the entrypoint renders {placeholder}; the template no longer "
            "carries it, so the render simulation would be vacuous"
        )
    rendered = _active_config(_strip_envsubst_variables(template_text))
    assert "${NGINX_" not in rendered, "a declared variable survived the render"
    return rendered


def _location_body(rendered: str, header: str) -> str:
    """Return one location block's body from the active rendered config.

    The edge config's location blocks carry no nested braces, so the first
    closing brace after the header ends the block.
    """
    start = rendered.index(header)
    end = rendered.index("}", start)
    return rendered[start:end]


def _access_log_format() -> str:
    """Return the body of the active ``log_format mkobi_redacted`` statement."""
    match = re.search(
        r"log_format\s+mkobi_redacted\s+(?P<body>.*?);",
        _rendered_config(),
        re.DOTALL,
    )
    assert match is not None, "the redacted access log format is missing"
    return match.group("body")


def _temp_password_redaction() -> tuple[str, str]:
    """Return the (regex, static label) the access log maps the legacy route to."""
    rendered = _rendered_config()
    assert "map $uri $loggable_uri {" in rendered, (
        "the access log needs a $uri->$loggable_uri map to redact the "
        "credential-bearing legacy route"
    )
    match = re.search(r'"~(?P<pattern>[^"]+)"\s+"(?P<label>[^"]+)"\s*;', rendered)
    assert match is not None, "the access-log redaction map entry is missing"
    return match.group("pattern"), match.group("label")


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
        f"set {_CSP_BASELINE_DIR_VARIABLE} to the directory that holds it"
    )


def _load_recorded_violations(
    path: Path, *, explicit: bool, override: str | None
) -> dict[str, object]:
    """Read recorded CSP violations, failing when the evidence was requested.

    With ``MKOBI_CSP_BASELINE_DIR`` unset, absent operator-local evidence is
    optional provenance and the test skips. Once the operator names a directory,
    every problem with that directory or the file is a failure: a mistyped value
    must never turn into a silent skip.
    """
    if explicit:
        if override is None or not override.strip():
            pytest.fail(
                f"{_CSP_BASELINE_DIR_VARIABLE} is set but empty; an explicit "
                f"request must name the directory holding {path}, or be unset to "
                "skip the provenance half"
            )
        directory = path.parent
        if not directory.exists():
            pytest.fail(
                f"{_CSP_BASELINE_DIR_VARIABLE}={override} does not exist; "
                f"expected the directory holding {path}"
            )
        if not directory.is_dir():
            pytest.fail(
                f"{_CSP_BASELINE_DIR_VARIABLE}={override} is not a directory; "
                f"expected the directory holding {path}"
            )
        if not path.is_file():
            pytest.fail(
                f"{path.name} is missing from the {_CSP_BASELINE_DIR_VARIABLE} "
                f"directory {directory}; expected {path}"
            )
    elif not path.is_file():
        pytest.skip(_missing_evidence_reason(path))

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        pytest.fail(
            f"cannot read CSP evidence {path} selected by "
            f"{_CSP_BASELINE_DIR_VARIABLE}: {error}"
        )

    try:
        recorded = json.loads(text)
    except json.JSONDecodeError as error:
        pytest.fail(
            f"CSP evidence {path} selected by {_CSP_BASELINE_DIR_VARIABLE} is not "
            f"valid JSON: {error}"
        )

    if not isinstance(recorded, dict) or not isinstance(
        recorded.get("violations"), list
    ):
        pytest.fail(
            f"CSP evidence {path} selected by {_CSP_BASELINE_DIR_VARIABLE} must be "
            f"a JSON object with a violations array; got {type(recorded).__name__}"
        )
    return recorded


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


def _image_allowance_removed(policy: str) -> str:
    """The rendered policy with the ``blob:`` token dropped from ``img-src``."""
    granted = "img-src 'self' data: blob:;"
    assert granted in policy, (
        "the rendered policy no longer grants the img-src blob: allowance; "
        "the negative control would be vacuous"
    )
    return policy.replace(granted, "img-src 'self' data:;")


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


@dataclass(frozen=True)
class _LiveEdge:
    """The loopback origins the throwaway edge published (HTTP and TLS)."""

    http_origin: str
    https_origin: str


def _fetch_headers(origin_host: str, *, tls: bool) -> list[tuple[str, str]]:
    if tls:
        # The live tier mints a throwaway self-signed certificate, so the client
        # must not verify it. This is test-only wiring, never a production
        # client configuration.
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            origin_host, timeout=5, context=ssl._create_unverified_context()
        )
    else:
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


def _fetch_redirect(origin_host: str) -> tuple[int, str | None]:
    """Return the status and ``Location`` the HTTP listener answers for ``GET /``."""
    connection = http.client.HTTPConnection(origin_host, timeout=5)
    try:
        connection.request(
            "GET",
            "/",
            headers={"Host": _EDGE_HOST_HEADER, "Connection": "close"},
        )
        response = connection.getresponse()
        return response.status, response.getheader("Location")
    finally:
        connection.close()


def _wait_for_headers(
    origin_host: str, run: subprocess.Popen[bytes], *, tls: bool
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
            return _fetch_headers(origin_host, tls=tls)
        except (OSError, AssertionError) as error:
            last_error = error
            time.sleep(_LIVE_POLL_SECONDS)
    raise AssertionError(f"the live edge never answered on {origin_host}: {last_error}")


def _openssl() -> str | None:
    """Return the ``openssl`` CLI path, or ``None`` when it cannot mint a cert."""
    return shutil.which("openssl")


def _mint_test_certificate(workdir: Path) -> tuple[Path, Path]:
    """Mint a throwaway self-signed certificate for the live TLS tier.

    TEST-ONLY: generated fresh into the caller's temp directory on every run and
    never committed. The SANs cover the loopback and ``localhost`` so a client
    that did verify would still match the test host.
    """
    openssl = _openssl()
    assert openssl is not None, "the live TLS tier requires the openssl CLI"
    certificate = workdir / "cert.pem"
    key = workdir / "key.pem"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-keyout",
            str(key),
            "-out",
            str(certificate),
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
        timeout=_LIVE_TIMEOUT_SECONDS,
    )
    return certificate, key


def _docker_rm(container_name: str) -> None:
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        check=False,
        timeout=_LIVE_TIMEOUT_SECONDS,
    )


@contextmanager
def _live_edge(template_text: str) -> Iterator[_LiveEdge]:
    """Serve ``template_text`` through the real production entrypoint.

    The rendered template is a temp copy of the repository's template with the
    declared placeholders applied. nginx itself renders ``/tmp/nginx.conf``
    inside the container through ``entrypoint-render.sh``; what is read back is
    served by nginx, not a source-text match. A throwaway certificate is minted
    for the TLS listener and mounted read-only at the rendered paths.
    """
    if not _docker_available():
        pytest.skip("a Docker daemon is required for the live production edge check")
    if _openssl() is None:
        pytest.skip("the openssl CLI is required to mint a throwaway test certificate")

    http_port = _free_port()
    https_port = _free_port()
    container_name = f"mkobi-edge-live-{os.getpid()}"
    workdir = Path(tempfile.mkdtemp(prefix="mkobi-edge-live-"))
    template_copy = workdir / "nginx.conf.template"
    template_copy.write_text(_strip_envsubst_variables(template_text), encoding="utf-8")
    certificate, key = _mint_test_certificate(workdir)

    _docker_rm(container_name)
    run = subprocess.Popen(
        [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "-p",
            f"127.0.0.1:{http_port}:80",
            "-p",
            f"127.0.0.1:{https_port}:443",
            "-e",
            f"NGINX_CLIENT_MAX_BODY_SIZE={_RENDERED_BODY_SIZE}",
            "-e",
            "NGINX_TLS_ENABLED=true",
            "-e",
            f"NGINX_TLS_CERTIFICATE={_RENDERED_TLS_CERTIFICATE}",
            "-e",
            f"NGINX_TLS_CERTIFICATE_KEY={_RENDERED_TLS_CERTIFICATE_KEY}",
            "-e",
            f"NGINX_PUBLIC_HOST={_RENDERED_PUBLIC_HOST}",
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
            "-v",
            f"{certificate}:{_RENDERED_TLS_CERTIFICATE}:ro",
            "-v",
            f"{key}:{_RENDERED_TLS_CERTIFICATE_KEY}:ro",
            _edge_base_image(),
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
        https_origin = _origin_host(https_port)
        _wait_for_headers(https_origin, run, tls=True)
        yield _LiveEdge(http_origin=_origin_host(http_port), https_origin=https_origin)
    finally:
        _docker_rm(container_name)
        if run.poll() is None:
            run.kill()
        try:
            run.communicate(timeout=_LIVE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            run.kill()
            run.communicate()


@contextmanager
def _live_edge_headers(template_text: str) -> Iterator[list[tuple[str, str]]]:
    with _live_edge(template_text) as edge:
        yield _fetch_headers(edge.https_origin, tls=True)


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


def test_template_terminates_tls_on_ipv4_and_ipv6() -> None:
    """OPS-019: the TLS listener is dual-stack, so the published 443 works for both."""
    lines = _active_lines(_TEMPLATE)
    assert _TLS_LISTEN_IPV4 in lines, lines
    assert _TLS_LISTEN_IPV6 in lines, lines


def test_tls_listener_uses_the_rendered_certificate_and_key_paths() -> None:
    """The certificate and key are the rendered, read-only-mounted container paths."""
    rendered = _rendered_config()
    assert f"ssl_certificate {_RENDERED_TLS_CERTIFICATE};" in rendered
    assert f"ssl_certificate_key {_RENDERED_TLS_CERTIFICATE_KEY};" in rendered


def test_tls_listener_sets_hsts_but_the_http_listener_does_not() -> None:
    """HSTS is emitted only by the TLS listener, never over the redirecting HTTP one."""
    rendered = _rendered_config()
    assert _TLS_HSTS in rendered
    http_pointer = rendered.index("listen 80;")
    tls_pointer = rendered.index("listen 443 ssl;")
    assert tls_pointer > http_pointer, "the TLS listener must follow the HTTP one"
    assert rendered.index(_TLS_HSTS) > tls_pointer, (
        "HSTS must live inside the TLS listener, not the plaintext one"
    )


def test_http_listener_redirects_to_the_configured_public_host() -> None:
    """The production HTTP listener sends every non-health request to HTTPS."""
    rendered = _rendered_config()
    assert f"return 308 https://{_RENDERED_PUBLIC_HOST}$request_uri;" in rendered


def test_http_listener_keeps_health_on_plain_http() -> None:
    """Health stays off the redirect and is proxied to the app for the probe."""
    rendered = _rendered_config()
    body = _location_body(rendered, "location ~ ^/health(/detailed)?$ {")
    assert 'set $upstream_app "app:8000";' in body
    assert "proxy_pass http://$upstream_app;" in body


def test_tls_listener_reuses_the_variable_upstream() -> None:
    """The TLS listener must not reintroduce one-time name resolution."""
    rendered = _rendered_config()
    tls_pointer = rendered.index("listen 443 ssl;")
    tls_section = rendered[tls_pointer:]
    assert "proxy_pass http://$upstream_app;" in tls_section
    assert "proxy_pass http://app:8000;" not in tls_section


def test_entrypoint_fails_fast_on_a_missing_certificate() -> None:
    """The render script refuses TLS startup without a certificate or key.

    Intentionally source-text: the fail-fast runs inside the container before
    nginx parses the configuration, so a unit test pins the contract while the
    live tier exercises the real exit code and message.
    """
    script = _ENTRYPOINT_TEMPLATE.read_text(encoding="utf-8")
    assert "edge startup refused" in script
    assert "NGINX_TLS_CERTIFICATE" in script
    assert "NGINX_TLS_CERTIFICATE_KEY" in script
    assert "NGINX_TLS_ENABLED" in script
    # The diagnostic must never read or echo certificate/key material.
    assert "BEGIN CERTIFICATE" not in script


def _tracked_entrypoint_mode() -> str:
    """Return the git index mode recorded for the render entrypoint."""
    result = subprocess.run(
        ["git", "ls-files", "-s", "--", "docker/nginx/entrypoint-render.sh"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=_LIVE_TIMEOUT_SECONDS,
    )
    fields = result.stdout.split()
    assert len(fields) >= 4, (
        f"expected one tracked index entry for the entrypoint; got {result.stdout!r}"
    )
    return fields[0]


def _entrypoint_execute_bits() -> int:
    """Return the execute permission bits of the checkout/mounted entrypoint."""
    return stat.S_IMODE(_ENTRYPOINT_TEMPLATE.stat().st_mode) & 0o111


def test_tracked_entrypoint_mode_is_executable_in_git() -> None:
    """The entrypoint must be executable in git and in a POSIX checkout.

    The containerized POSIX lane has no ``.git`` inside ``/app``, so POSIX
    reads the execute permission bits of the checkout or bind-mounted
    ``docker/nginx/entrypoint-render.sh`` instead of calling git. Windows host
    permissions are unreliable with ``core.filemode=false``, so Windows checks
    the git index mode instead.
    """
    if os.name == "nt":
        mode = _tracked_entrypoint_mode()
        assert mode == "100755", (
            "expected the git index mode of docker/nginx/entrypoint-render.sh "
            f"to be 100755 on Windows, got {mode!r}"
        )
        return
    execute_bits = _entrypoint_execute_bits()
    assert execute_bits == 0o111, (
        "expected docker/nginx/entrypoint-render.sh to be executable for user, "
        f"group and other on POSIX; got execute bits {execute_bits:#o} from "
        f"{_ENTRYPOINT_TEMPLATE}"
    )


def test_edge_stage_bakes_the_entrypoint_executable() -> None:
    """The edge image bakes the render entrypoint with --chmod=755."""
    dockerfile = _DOCKERFILE.read_text(encoding="utf-8")
    assert (
        "COPY --chmod=755 docker/nginx/entrypoint-render.sh "
        "/etc/nginx/entrypoint-render.sh" in dockerfile
    )


def test_entrypoint_substitutes_only_the_declared_placeholders() -> None:
    """The envsubst list names exactly the template placeholders."""
    script = _ENTRYPOINT_TEMPLATE.read_text(encoding="utf-8")
    envsubst_lines = [
        line
        for line in script.splitlines()
        if "envsubst " in line and not line.strip().startswith("#")
    ]
    assert envsubst_lines, "the render script has no envsubst invocation"
    joined = " ".join(envsubst_lines)
    for placeholder in _RENDER_PLACEHOLDERS:
        assert placeholder in joined, placeholder


def test_template_re_resolves_the_upstream_through_docker_dns() -> None:
    """The edge asks Docker's embedded DNS for ``app`` and proxies via a variable.

    OPS-023: a literal ``proxy_pass http://app:8000`` resolves the address once at
    configuration load, so a recreated app container leaves the edge answering
    502 until it restarts. The resolver plus a variable upstream re-resolves the
    name on the configured interval, without recreating nginx.
    """
    rendered = _rendered_config()
    assert "resolver 127.0.0.11 valid=10s ipv6=off;" in rendered, (
        "the edge must name Docker's embedded DNS so the variable upstream can "
        "be re-resolved"
    )
    assert "proxy_pass http://$upstream_app;" in rendered
    assert "proxy_pass http://app:8000;" not in rendered, (
        "a literal upstream caches the resolved address for the process lifetime"
    )


def test_template_keeps_ipv4_api_and_health_proxying() -> None:
    """Both the API and health locations proxy through the re-resolved upstream.

    The original URI and query string are preserved because a variable
    ``proxy_pass`` with no URI part passes the request target unchanged.
    """
    rendered = _rendered_config()
    assert "location /api {" in rendered
    assert "location ~ ^/health(/detailed)?$ {" in rendered
    assert "location / {" in rendered
    assert "try_files $uri $uri/ /index.html;" in rendered
    for header in (
        "location /api {",
        "location ~ ^/health(/detailed)?$ {",
    ):
        body = _location_body(rendered, header)
        assert 'set $upstream_app "app:8000";' in body, header
        assert "proxy_pass http://$upstream_app;" in body, header


def test_access_log_format_records_timing_and_drops_referer() -> None:
    """OPS-023/PERF-209: method, status and timings; no referer, no query URI."""
    fmt = _access_log_format()
    assert "$request_method" in fmt
    assert "$status" in fmt
    assert "$http_user_agent" in fmt
    assert "$request_time" in fmt
    assert "$upstream_response_time" in fmt
    assert "$http_referer" not in fmt, (
        "a referer can carry a sensitive query string or path; the access "
        "format must not log it"
    )
    assert "$request_uri" not in fmt, (
        "the format logs the path, never the query-bearing request URI"
    )


def test_access_log_redacts_the_retired_temp_password_path() -> None:
    """AUTH-011 hand-over: a replayed handle never reaches the edge log.

    The retired ``GET /api/v1/admin/temp-passwords/{token}`` carried a live handle
    in the path (task 287 removed the operation; the handle travels only in a
    request body now). The format logs ``$loggable_uri``, whose map maps that
    prefix to a static label, so a representative synthetic handle cannot appear
    in the emitted record even if a legacy client replays the request and gets a
    404.
    """
    pattern, label = _temp_password_redaction()
    assert label == "/api/v1/admin/temp-passwords/[redacted]"
    assert "$" not in label, (
        "the mapped label must be static, not a variable that could echo the handle"
    )
    fmt = _access_log_format()
    assert "$loggable_uri" in fmt, (
        "the access format must log the redacted path variable, not the raw $uri"
    )
    synthetic_secret = "4f9c2a1e-SYNTHETIC-RETRIEVAL-HANDLE"
    target = f"/api/v1/admin/temp-passwords/{synthetic_secret}"
    assert re.match(pattern, target), (
        "the redaction map must match the retired credential-bearing path"
    )
    assert synthetic_secret not in label


def test_error_log_adds_no_request_target_surface() -> None:
    """The error log keeps nginx's default severity and no format.

    Open-source nginx appends the request line to its own error-level messages
    and cannot reformat it; the template must not widen that surface by naming
    variables or a lower severity, so the access log stays the configurable
    request-target record.
    """
    rendered = _rendered_config()
    directives = re.findall(r"error_log\s+(?P<rest>[^;]+);", rendered)
    assert directives, "the error log destination is missing"
    for rest in directives:
        assert "$" not in rest, (
            f"the error log must not name nginx variables; got {rest!r}"
        )
        for lower in ("debug", "info", "notice"):
            assert lower not in rest, (
                "a lower error-log severity broadens request-line emission; "
                f"got {rest!r}"
            )


def test_healthcheck_probes_the_ipv4_literal() -> None:
    """The edge probe targets the IPv4 literal, so an IPv6-only edge fails readiness."""
    compose = _COMPOSE.read_text(encoding="utf-8")
    assert _NGINX_HEALTHCHECK_TARGET in compose
    assert '"http://localhost/"' not in compose


def test_nginx_is_edge_only_for_deterministic_forwarded_attribution() -> None:
    """OPS-020: nginx declares exactly one network, so its egress source is fixed.

    Forwarded-header trust is only consistent when the app always observes the
    same nginx source address. When nginx was attached to both ``default`` and
    ``edge``, Docker DNS returned the app's address on both networks and nginx
    round-robined its upstream connections, so roughly half of the proxied
    requests arrived from the untrusted ``default`` address and client
    attribution was intermittent. A single attached network removes the second
    route, so every proxied request reaches the app from the one trusted
    ``edge`` address.

    This is a static assertion rather than a live two-client attribution test:
    exercising the intermittent failure needs the real application's
    ``ProxyHeadersMiddleware`` behind a dual-homed edge, a non-deterministic
    full-stack scenario that is not a focused unit. The topology invariant is
    what makes attribution deterministic, and it fails here the moment a second
    network is added to nginx.
    """
    service = yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))["services"]["nginx"]
    networks = service.get("networks") or {}
    assert set(networks) == {"edge"}, networks


def test_edge_base_image_matches_the_qualified_pin() -> None:
    """The ``frontend-nginx`` FROM must stay the qualified, digest-pinned base.

    This is the provenance half of the qualification: the live tier now derives
    its base from this line, so a revert, a drift to another tag, a silent
    re-pin or a dropped digest must fail here with both values in the message.
    """
    references = [
        match.group("ref")
        for match in _EDGE_FROM.finditer(_DOCKERFILE.read_text(encoding="utf-8"))
    ]
    assert len(references) == 1, (
        f"expected exactly one 'FROM ... AS {_EDGE_STAGE}' line in {_DOCKERFILE}, "
        f"found {len(references)}: {references}"
    )
    reference = references[0]
    assert "@sha256:" in reference, (
        f"the edge base must stay digest-pinned; got {reference!r}"
    )
    assert "stable-alpine" not in reference, (
        f"the floating 'stable-alpine' alias is not a pin; got {reference!r}"
    )
    assert reference == _EXPECTED_EDGE_BASE, (
        f"the edge base changed: qualified {_EXPECTED_EDGE_BASE!r}, "
        f"Dockerfile has {reference!r}"
    )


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


def test_rendered_policy_passes_the_export_checker() -> None:
    """The real template satisfies the export policy checker with no failures."""
    assert _export_policy_failures(_rendered_policy()) == []


def test_rendered_policy_keeps_nginx_own_variables() -> None:
    """Only the body-size variable is substituted; nginx's own ``$`` tokens survive."""
    rendered = _rendered_config()
    assert f"client_max_body_size {_RENDERED_BODY_SIZE};" in rendered
    assert "$uri" in rendered
    assert "$host" in rendered


def test_policy_checker_refuses_a_policy_without_the_image_blob() -> None:
    """Falsifiable negative control: dropping the img-src blob: must be reported."""
    policy = _rendered_policy()
    without_image = _image_allowance_removed(policy)
    assert without_image != policy
    failures = _export_policy_failures(without_image)
    assert any(failure.startswith("img-src") for failure in failures), (
        "the export checker must report the removed img-src blob: allowance; "
        f"got {failures}"
    )


def test_baseline_refused_the_png_blob() -> None:
    """Recorded provenance: baseline c796de11 recorded an img-src/blob refusal."""
    recorded = _load_recorded_violations(
        _BASELINE_IMAGE_REFUSAL,
        explicit=_CSP_BASELINE_EXPLICIT,
        override=_CSP_BASELINE_OVERRIDE,
    )
    violations = recorded["violations"]
    assert isinstance(violations, list)
    assert len(violations) == 1
    assert json.dumps(violations[0]) == _BASELINE_IMAGE_REFUSAL_JSON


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


def test_baseline_image_only_allowance_still_refused_the_worker() -> None:
    """Recorded provenance: img-src blob: alone left no worker-src for the worker."""
    recorded = _load_recorded_violations(
        _BASELINE_WORKER_REFUSAL,
        explicit=_CSP_BASELINE_EXPLICIT,
        override=_CSP_BASELINE_OVERRIDE,
    )
    violations = recorded["violations"]
    assert isinstance(violations, list)
    assert len(violations) == _BASELINE_WORKER_REFUSALS
    assert all(json.dumps(item) == _BASELINE_WORKER_REFUSAL_JSON for item in violations)


def _write_evidence_document(directory: Path, text: str) -> Path:
    """Write one evidence file into ``directory`` and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "export-csp-baseline.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_provenance_skips_when_unset_evidence_is_absent(tmp_path: Path) -> None:
    """No explicit request and no default evidence: the provenance half skips."""
    path = tmp_path / "export-csp-baseline.json"
    with pytest.raises(pytest.skip.Exception) as skipped:
        _load_recorded_violations(path, explicit=False, override=None)
    reason = str(skipped.value)
    assert _CSP_BASELINE_DIR_VARIABLE in reason
    assert "operator-local and absent" in reason


def test_provenance_reads_a_valid_explicit_directory(tmp_path: Path) -> None:
    """A valid explicit directory returns the recorded document unchanged."""
    document = {"violations": [{"directive": "img-src", "blocked": "blob"}]}
    path = _write_evidence_document(tmp_path, json.dumps(document))
    recorded = _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    assert recorded == document


@pytest.mark.parametrize("override", ["", "   "])
def test_provenance_fails_on_a_blank_override(tmp_path: Path, override: str) -> None:
    """An explicit request with no directory must fail, not fall back or skip."""
    path = tmp_path / "export-csp-baseline.json"
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=override)
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert str(path) in message


def test_provenance_fails_on_a_nonexistent_directory(tmp_path: Path) -> None:
    """A mistyped directory fails instead of skipping."""
    directory = tmp_path / "absent"
    path = directory / "export-csp-baseline.json"
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(directory))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "does not exist" in message
    assert str(path) in message


def test_provenance_fails_when_the_override_is_a_file(tmp_path: Path) -> None:
    """A path that is not a directory fails instead of skipping."""
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("not a directory", encoding="utf-8")
    path = blocked / "export-csp-baseline.json"
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(blocked))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "is not a directory" in message
    assert str(path) in message


def test_provenance_fails_when_the_required_file_is_missing(
    tmp_path: Path,
) -> None:
    """An existing directory without the required file fails instead of skipping."""
    path = tmp_path / "export-csp-baseline.json"
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "is missing from" in message
    assert str(path) in message


def test_provenance_fails_when_the_file_is_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable file fails; the read is monkeypatched so root cannot mask it."""
    path = _write_evidence_document(tmp_path, json.dumps({"violations": []}))
    original = Path.read_text

    def deny_evidence_read(self: Path, *args: object, **kwargs: object) -> str:
        if self == path:
            raise PermissionError("permission denied")
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", deny_evidence_read)
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "cannot read" in message
    assert str(path) in message


def test_provenance_fails_on_undecodable_evidence(tmp_path: Path) -> None:
    """Invalid UTF-8 bytes fail with the path and variable named, not a codec dump."""
    path = tmp_path / "export-csp-baseline.json"
    path.write_bytes(b'\xff\xfe{"violations": []}')
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "cannot read" in message
    assert str(path) in message


def test_provenance_fails_on_malformed_json(tmp_path: Path) -> None:
    """Evidence that is not JSON fails instead of skipping."""
    path = _write_evidence_document(tmp_path, '{"violations": [')
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "is not valid JSON" in message
    assert str(path) in message


@pytest.mark.parametrize(
    "document",
    ["[]", "null", '{"other": 1}', '{"violations": {}}'],
)
def test_provenance_fails_on_unexpected_content(tmp_path: Path, document: str) -> None:
    """Evidence that is not an object with a violations array fails."""
    path = _write_evidence_document(tmp_path, document)
    with pytest.raises(pytest.fail.Exception) as failed:
        _load_recorded_violations(path, explicit=True, override=str(tmp_path))
    message = str(failed.value)
    assert _CSP_BASELINE_DIR_VARIABLE in message
    assert "violations array" in message
    assert str(path) in message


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


def test_live_http_listener_redirects_to_https() -> None:
    """The real edge answers plaintext HTTP with a permanent redirect to the host."""
    with _live_edge(_TEMPLATE.read_text(encoding="utf-8")) as edge:
        status, location = _fetch_redirect(edge.http_origin)
    assert status in (301, 308), f"expected a permanent redirect, got {status}"
    assert location == f"https://{_RENDERED_PUBLIC_HOST}/"


def test_live_entrypoint_refuses_startup_without_a_certificate() -> None:
    """TLS enabled with no mounted certificate exits non-zero, echoing no secret."""
    if not _docker_available():
        pytest.skip("a Docker daemon is required for the live production edge check")
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/var/cache/nginx",
            "--tmpfs",
            "/var/run",
            "--entrypoint",
            "/etc/nginx/entrypoint-render.sh",
            "-e",
            f"NGINX_CLIENT_MAX_BODY_SIZE={_RENDERED_BODY_SIZE}",
            "-e",
            "NGINX_TLS_ENABLED=true",
            "-e",
            f"NGINX_TLS_CERTIFICATE={_RENDERED_TLS_CERTIFICATE}",
            "-e",
            f"NGINX_TLS_CERTIFICATE_KEY={_RENDERED_TLS_CERTIFICATE_KEY}",
            "-e",
            f"NGINX_PUBLIC_HOST={_RENDERED_PUBLIC_HOST}",
            "-v",
            f"{_ENTRYPOINT_TEMPLATE}:/etc/nginx/entrypoint-render.sh:ro",
            _edge_base_image(),
            "nginx",
            "-c",
            "/tmp/nginx.conf",
            "-g",
            "daemon off;",
        ],
        capture_output=True,
        text=True,
        timeout=_LIVE_TIMEOUT_SECONDS,
    )
    assert result.returncode != 0, "a missing certificate must abort startup"
    assert "edge startup refused" in result.stderr
    assert "NGINX_TLS_CERTIFICATE" in result.stderr
    assert "BEGIN CERTIFICATE" not in result.stderr
