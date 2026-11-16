"""Contract for the production edge listening on the published IPv4 port.

No container is required: the edge configuration and the Compose healthcheck are
read as text and asserted on the properties an operator must be able to rely on.

Why these assertions exist. Docker publishes ``80:80`` as host IPv4 to the
container's IPv4 address, while nginx with a lone ``listen [::]:80;`` binds an
IPv6-only socket (nginx forces ``IPV6_V6ONLY`` when no IPv4 listen matches the
port). The published port then answers IPv4 clients with an empty reply. The
configuration must therefore carry an explicit IPv4 listen beside the IPv6 one.

The healthcheck must probe the IPv4 literal for the same reason: ``localhost``
resolves to ``::1`` first inside the image, so a ``localhost`` probe passes on
the IPv6 socket and masks exactly that regression.
"""

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE = _REPO_ROOT / "docker" / "nginx" / "nginx.conf.template"
_COMPOSE = _REPO_ROOT / "docker" / "docker-compose.yml"

_HTTP_LISTEN_IPV4 = "listen 80;"
_HTTP_LISTEN_IPV6 = "listen [::]:80;"
_NGINX_HEALTHCHECK_TARGET = "http://127.0.0.1/"


def _active_lines(path: Path) -> list[str]:
    """Config lines with whole-line ``#`` comments removed."""
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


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


def test_healthcheck_probes_the_ipv4_literal() -> None:
    """The edge probe targets the IPv4 literal, so an IPv6-only edge fails readiness."""
    compose = _COMPOSE.read_text(encoding="utf-8")
    assert _NGINX_HEALTHCHECK_TARGET in compose
    assert '"http://localhost/"' not in compose
