"""Contract tests for the served frontend bundle (ART-007, FAB-7).

The post-routing SPA fallback (installed on ``application.router.default``) and
the ``static_files`` component of ``/health/detailed`` must derive their verdict
from one shared predicate: the configured bundle directory exists *and* carries
an ``index.html``. Before this fix the fallback required that pair while health
checked the directory alone, so a ``dist`` without ``index.html`` produced a
route table identical to an absent bundle while health reported ``available``.

``SECB-4`` gates ``/health/detailed`` behind the admin dependency and reduces its
body: the component now reports only the servability verdict and never the
absolute bundle path. These tests satisfy the gate at the dependency seam (see
``_authorise_admin``) and assert the path's absence.

Every test that manipulates the bundle points ``FRONTEND__DIST_DIR`` at a tmp
directory, so no test creates a real ``frontend/dist`` in the ambient working
directory and changes another test's verdict.
"""

import os
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

import mkobi.app as app_module
from mkobi.api.deps import require_admin_role
from mkobi.app import create_app, resolve_frontend_bundle

from mkobi.config import clear_config_cache
from mkobi.models.enums import UserRole
from mkobi.models.user import UserRead

# SECB-4 gates ``/health/detailed`` behind the admin dependency. These tests
# build a fresh app through ``create_app()`` rather than the shared conftest
# client, so they install the same FastAPI ``dependency_overrides`` mechanism
# conftest uses (``tests/conftest.py``) and stub the admin dependency with an
# administrator identity. No credential is minted; the gate is satisfied at the
# dependency seam exactly as the conftest overrides satisfy the DB/Redis deps.
_ADMIN_USER = UserRead(
    id=__import__("uuid").UUID("00000000-0000-0000-0000-00000000ad11"),
    email="health_static_admin@example.com",
    role=UserRole.ADMIN,
    is_active=True,
    created_at=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").UTC),
    updated_at=None,
)


def _authorise_admin(application) -> None:
    """Override the admin dependency on a freshly built app (SECB-4)."""

    async def _stub_admin() -> UserRead:
        return _ADMIN_USER

    application.dependency_overrides[require_admin_role] = _stub_admin

# The pre-FAB-7 health predicate checked the CWD-relative literal string
# ``frontend/dist``. Pinning the configured directory here (and asserting below
# that it genuinely exists) means the literal cannot coincide with it, so a
# "present but wrong" bundle cannot pass for the wrong reason.
_CWD_RELATIVE_BUNDLE_LITERAL = Path("frontend/dist")


def _set_test_credentials() -> None:
    """Populate the environment so create_app() has a usable configuration."""
    os.environ.setdefault("ENV", "test")
    os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")
    os.environ.setdefault("DATABASE__HOST", "localhost")
    os.environ.setdefault("DATABASE__PORT", os.environ.get("TEST_DB_HOST_PORT", "15434"))
    os.environ.setdefault("DATABASE__DBNAME", "bidb_test")
    os.environ.setdefault("DATABASE__USER", "mkobi_app")
    os.environ.setdefault("DATABASE__PASSWORD", "StrongDbP@ss123!")
    os.environ.setdefault("DATABASE__ADMIN_USER", "postgres")
    os.environ.setdefault("DATABASE__ADMIN_PASSWORD", "StrongT3stP@ss!")


def _spa_fallback(application):
    """Return the post-routing SPA fallback, or None when it was not installed.

    The fallback replaces ``application.router.default`` (TOPO-206). When the
    shared predicate reports the bundle unservable the router keeps its built-in
    ``not_found`` handler, so the fallback marker is absent. The marker is a
    plain attribute, never bound-method identity, so the check is unambiguous.
    """
    default = application.router.default
    marker = app_module._SPA_FALLBACK_MARKER
    return default if getattr(default, marker, False) else None


@pytest.fixture
def bundle_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point the configured bundle directory at an isolated tmp directory.

    Yields a callable that materialises one of the three presence states and
    returns the configured path. The configuration cache is cleared so
    create_app() and resolve_frontend_bundle() observe the override.
    """
    _set_test_credentials()
    configured = tmp_path / "bundle"

    def _place(state: str) -> Path:
        monkeypatch.setenv("FRONTEND__DIST_DIR", str(configured))
        clear_config_cache()
        if state == "correct":
            configured.mkdir(parents=True, exist_ok=True)
            (configured / "index.html").write_text(
                "<!doctype html><title>mkobi</title>", encoding="utf-8"
            )
            # A real asset so the fallback's file-first path is exercised: it must
            # be served from disk, not replaced by the SPA shell.
            assets = configured / "assets"
            assets.mkdir(exist_ok=True)
            (assets / "app.js").write_text(
                "console.log('spa asset');\n", encoding="utf-8"
            )
        elif state == "present_but_wrong":
            configured.mkdir(parents=True, exist_ok=True)
            (configured / "main.js").write_text("// no index", encoding="utf-8")
        elif state == "absent":
            # Nothing on disk: the configured directory does not exist.
            pass
        else:
            raise ValueError(f"unknown bundle state: {state}")
        return configured

    yield _place
    clear_config_cache()


@pytest.fixture
async def client_for_state(bundle_root):
    """Yield a factory that drives create_app() for a given presence state."""
    clients: list[AsyncClient] = []

    async def _make(state: str):
        bundle_root(state)
        app = create_app()
        _authorise_admin(app)
        transport = ASGITransport(app=app)
        client = AsyncClient(transport=transport, base_url="http://testserver")
        clients.append(client)
        return app, client

    yield _make

    for client in clients:
        await client.aclose()


class TestPresenceStatesRouteTable:
    """The fallback registration is identical for absent and present-but-wrong."""

    async def test_absent_bundle_registers_no_fallback(self, client_for_state) -> None:
        """No bundle on disk: the SPA fallback is not installed."""
        application, _client = await client_for_state("absent")
        assert _spa_fallback(application) is None

    async def test_present_but_wrong_bundle_registers_no_fallback(
        self, client_for_state
    ) -> None:
        """A dist without index.html must leave the route table as if absent."""
        application, _client = await client_for_state("present_but_wrong")
        assert _spa_fallback(application) is None

    async def test_correct_bundle_registers_the_fallback(self, client_for_state) -> None:
        """A dist with index.html installs the post-routing SPA fallback."""
        application, _client = await client_for_state("correct")
        fallback = _spa_fallback(application)
        assert fallback is not None
        # The fallback replaces the router default rather than adding a route, so
        # real and partial (method-mismatch) routes are always considered first.
        assert application.router.default is fallback

    async def test_absent_and_present_but_wrong_have_identical_fallback_verdict(
        self, bundle_root
    ) -> None:
        """The two unhealthy states agree on the fallback, which is the finding."""
        # Both states are driven in turn; create_app builds one route table each.
        states = ("absent", "present_but_wrong")
        fallbacks = []
        for state in states:
            bundle_root(state)
            application = create_app()
            fallbacks.append(_spa_fallback(application))
        assert fallbacks[0] is None
        assert fallbacks[1] is None


class TestPresenceStatesServed:
    """The correct bundle serves deep links with the SPA shell.

    GET / is served by the root endpoint (JSON API identification per
    docs/05-health/health-api.md §3) regardless of bundle presence; the
    SPA fallback only serves client-side deep links when the bundle is correct.
    """

    async def test_root_returns_api_info(self, client_for_state) -> None:
        """GET / returns 200 JSON API identification from the correct bundle."""
        _application, client = await client_for_state("correct")
        response = await client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        data = response.json()
        assert data["message"] == "BI Dashboard API"
        assert data["status"] == "active"
        assert "version" in data

    async def test_deep_link_returns_html(self, client_for_state) -> None:
        """A client-side route falls back to index.html with 200 text/html."""
        _application, client = await client_for_state("correct")
        response = await client.get("/dashboards/42")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")

    async def test_dynamic_deep_link_returns_html(self, client_for_state) -> None:
        """The dynamic route segment also falls back to the shell with 200."""
        _application, client = await client_for_state("correct")
        response = await client.get("/dashboard/42")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")

    async def test_unknown_top_level_segment_returns_rfc7807_404(
        self, client_for_state
    ) -> None:
        """An undeclared path no longer masquerades as a served SPA page."""
        _application, client = await client_for_state("correct")
        response = await client.get("/nonexistent-route-zzz")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == "NOT_FOUND"
        assert body["type"] == "https://api.mkobi.com/errors/not_found"

    async def test_apifoo_no_longer_matches_api_guard(self, client_for_state) -> None:
        """`/apifoo` is not the `api` segment, so it answers RFC 7807 404."""
        _application, client = await client_for_state("correct")
        response = await client.get("/apifoo")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "NOT_FOUND"

    async def test_root_returns_api_info_when_bundle_absent(
        self, client_for_state
    ) -> None:
        """Without a bundle, GET / still returns the API identification JSON."""
        _application, client = await client_for_state("absent")
        response = await client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        data = response.json()
        assert data["message"] == "BI Dashboard API"
        assert data["status"] == "active"

    async def test_root_returns_api_info_when_bundle_wrong(
        self, client_for_state
    ) -> None:
        """A dist without index.html still returns the root API info JSON."""
        _application, client = await client_for_state("present_but_wrong")
        response = await client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        data = response.json()
        assert data["message"] == "BI Dashboard API"
        assert data["status"] == "active"


class TestSpaFallbackRequestMatrix:
    """The post-routing fallback dispatches only after real and partial routes.

    This is the TOPO-206 contract. The router considers every route - including
    partial (method-mismatch) matches, which raise 405 with the framework
    ``Allow`` header - before it calls ``router.default``. So a known API path
    with an unsupported method is a 405, never a 404 or the SPA shell; a missing
    API path or an unowned path is a 404; and, when a bundle is present, assets
    and owned GET/HEAD deep links still resolve.
    """

    async def test_known_api_route_with_unsupported_method_is_405_with_allow(
        self, client_for_state
    ) -> None:
        """(a) A real GET route answered with POST yields 405 + registered Allow."""
        _application, client = await client_for_state("correct")

        response = await client.post("/api/v1/auth/me")

        assert response.status_code == 405
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        body = response.json()
        assert body["status"] == 405
        assert body["code"] == "METHOD_NOT_ALLOWED"
        assert body["type"] == "https://api.mkobi.com/errors/method_not_allowed"
        # The framework's Allow header survives the RFC 9457 mapping and names
        # the method the matched route actually declares.
        allowed = {
            method.strip().upper()
            for method in response.headers.get("allow", "").split(",")
            if method.strip()
        }
        assert allowed, "the 405 must carry a non-empty Allow header"
        assert "GET" in allowed

    async def test_missing_api_path_is_404(self, client_for_state) -> None:
        """(b) An unmatched API path is a RFC 9457 404, never the SPA shell."""
        _application, client = await client_for_state("correct")

        response = await client.get("/api/v1/does-not-exist")

        assert response.status_code == 404
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert response.json()["code"] == "NOT_FOUND"

    async def test_unowned_path_is_404(self, client_for_state) -> None:
        """(c) A path the client router does not own is a RFC 9457 404."""
        _application, client = await client_for_state("correct")

        response = await client.get("/nonexistent-route-zzz")

        assert response.status_code == 404
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert response.json()["code"] == "NOT_FOUND"

    async def test_existing_asset_is_served_from_disk(self, client_for_state) -> None:
        """(d) A real bundle file is served directly, not swapped for the shell."""
        _application, client = await client_for_state("correct")

        response = await client.get("/assets/app.js")

        assert response.status_code == 200
        assert "console.log('spa asset');" in response.text
        # The SPA shell is html; a served asset is not.
        assert not response.headers["content-type"].startswith("text/html")

    @pytest.mark.parametrize("path", ["/dashboards/42", "/dashboard/42"])
    async def test_owned_deep_link_resolves_for_get_and_head(
        self, client_for_state, path: str
    ) -> None:
        """(e) SPA-owned GET/HEAD deep links resolve to the shell with 200."""
        _application, client = await client_for_state("correct")

        for response in (await client.get(path), await client.head(path)):
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/html")

    async def test_root_and_health_routes_are_preserved(self, client_for_state) -> None:
        """(f) The exact '/' and health routes stay registered ahead of the fallback."""
        application, client = await client_for_state("correct")

        root = await client.get("/")
        assert root.status_code == 200
        assert root.headers["content-type"].startswith("application/json")
        assert root.json()["message"] == "BI Dashboard API"

        # The health handlers remain ordinary routes, dispatched before
        # router.default. Asserted on the route table so the check does not need
        # a live database (tests/test_health.py exercises the handlers).
        registered_paths = {
            getattr(route, "path", None) for route in application.router.routes
        }
        assert "/health" in registered_paths
        assert "/health/detailed" in registered_paths

    async def test_non_get_method_on_owned_deep_link_is_not_served_as_spa(
        self, client_for_state
    ) -> None:
        """A non-GET/HEAD request never gets static/SPA content, consistently."""
        _application, client = await client_for_state("correct")

        response = await client.post("/dashboards/42")

        assert response.status_code == 404
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert response.json()["code"] == "NOT_FOUND"

    @pytest.mark.parametrize(
        ("path", "expected_status", "expected_media"),
        [
            # Canonical slash behavior: the app disables redirect_slashes, so no
            # trailing-slash 307 is emitted. The fallback normalises the path, so
            # an owned deep link resolves to the SPA shell with or without the
            # trailing slash.
            ("/dashboards/42/", 200, "text/html"),
            # An API path's canonical shape has no trailing slash; the slash form
            # matches no route and is an RFC 9457 404, never a redirect.
            ("/api/v1/auth/me/", 404, "application/problem+json"),
        ],
    )
    async def test_trailing_slash_follows_canonical_policy(
        self, client_for_state, path, expected_status, expected_media
    ) -> None:
        """Trailing-slash requests follow the app's actual (redirect-disabled) policy."""
        application, client = await client_for_state("correct")
        # The configured policy this behavior is measured against (EB-4/EXT-006):
        # redirect_slashes is disabled, so neither direction yields a 307.
        assert application.router.redirect_slashes is False

        response = await client.get(path, follow_redirects=False)

        assert response.status_code == expected_status
        assert response.headers["content-type"].startswith(expected_media)
        assert "location" not in response.headers


class TestNoBundleSemantics:
    """Without a bundle the fallback is absent and 404 semantics hold."""

    async def test_no_bundle_registers_no_fallback_and_keeps_404_semantics(
        self, client_for_state
    ) -> None:
        application, client = await client_for_state("absent")
        assert _spa_fallback(application) is None

        # An SPA-owned deep link is not served; it is now just an unknown path.
        deep_link = await client.get("/dashboards/42")
        assert deep_link.status_code == 404
        assert deep_link.headers["content-type"].startswith(
            "application/problem+json"
        )
        assert deep_link.json()["code"] == "NOT_FOUND"

        # An unowned path is a 404 too.
        unowned = await client.get("/nonexistent-route-zzz")
        assert unowned.status_code == 404

        # A known API path with an unsupported method is still a 405, because the
        # router's partial match runs regardless of bundle presence.
        api_partial = await client.post("/api/v1/auth/me")
        assert api_partial.status_code == 405
        assert api_partial.json()["code"] == "METHOD_NOT_ALLOWED"
        assert "GET" in api_partial.headers.get("allow", "")


class TestRootEndpoint:
    """GET / returns API identification, independent of bundle state.

    Documented in docs/05-health/health-api.md §3. The root endpoint is
    registered before the SPA fallback, so it always returns JSON and never
    falls through to the static-files 404 or the SPA shell.
    """

    async def test_root_returns_api_identification(self, client_for_state) -> None:
        """GET / returns the documented three-field body."""
        _application, client = await client_for_state("correct")
        response = await client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        data = response.json()
        assert data["message"] == "BI Dashboard API"
        assert data["status"] == "active"
        assert data["version"] == _application.version

    async def test_root_version_matches_config(self, client_for_state) -> None:
        """The version field tracks the resolved config.app.version."""
        from mkobi.config import get_config

        _application, client = await client_for_state("correct")
        response = await client.get("/")
        assert response.json()["version"] == get_config().app.version


class TestStaticFilesHealthComponent:
    """The health component reports the servability verdict, not the path."""

    async def test_absent_reports_unavailable(
        self, client_for_state, bundle_root
    ) -> None:
        """No bundle: health reports unavailable from the shared predicate.

        The configured directory is pinned to a tmp path and is asserted absent,
        so the pre-fix CWD-relative literal cannot supply the verdict instead.
        """
        configured = bundle_root("absent")
        assert not configured.exists()
        assert not _CWD_RELATIVE_BUNDLE_LITERAL.exists()
        _app, client = await client_for_state("absent")
        response = await client.get("/health/detailed")
        data = response.json()
        components = data["components"]
        assert components["static_files"]["status"] == "unavailable"
        # SECB-4: the absolute filesystem path is not disclosed.
        assert "path" not in components["static_files"]
        assert str(configured.resolve()) not in response.text

    async def test_present_but_wrong_reports_unavailable(
        self, client_for_state, bundle_root
    ) -> None:
        """A dist without index.html reports unavailable, matching the fallback.

        The configured directory is pinned to a tmp path and asserted to
        genuinely exist on disk **without** ``index.html``. The verdict is
        therefore unavailable because the predicate requires ``index.html``, not
        because nothing is there -- which is the ART-007 defect.
        """
        configured = bundle_root("present_but_wrong")
        assert configured.is_dir()
        assert not (configured / "index.html").exists()
        # The pre-fix CWD-relative literal must not coincide with the pinned
        # directory, or "present but wrong" could still pass for the wrong
        # reason (the old predicate would find this literal and say available).
        assert _CWD_RELATIVE_BUNDLE_LITERAL.resolve() != configured.resolve()
        _app, client = await client_for_state("present_but_wrong")
        response = await client.get("/health/detailed")
        data = response.json()
        components = data["components"]
        assert components["static_files"]["status"] == "unavailable"
        # SECB-4: the absolute filesystem path is not disclosed.
        assert "path" not in components["static_files"]
        assert str(configured.resolve()) not in response.text

    async def test_correct_reports_available(self, client_for_state) -> None:
        """A dist with index.html reports available."""
        _application, client = await client_for_state("correct")
        response = await client.get("/health/detailed")
        components = response.json()["components"]
        assert components["static_files"]["status"] == "available"
        # SECB-4: the absolute filesystem path is not disclosed.
        assert "path" not in components["static_files"]

    async def test_health_verdict_tracks_the_shared_helper(
        self, bundle_root, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The health verdict is the helper's answer, not a second derivation.

        The helper is patched to report the bundle unavailable while index.html
        exists on disk. An independent ``isdir`` check would still say
        available; a verdict that tracks the helper reports unavailable.
        """
        configured = bundle_root("correct")
        assert (configured / "index.html").is_file()

        monkeypatch.setattr(
            app_module, "resolve_frontend_bundle", lambda: (configured.resolve(), False)
        )
        app = create_app()
        _authorise_admin(app)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            data = (await client.get("/health/detailed")).json()
        assert data["components"]["static_files"]["status"] == "unavailable"

    def test_fallback_verdict_tracks_the_shared_helper(
        self, bundle_root, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The fallback is installed from the helper's answer, not a second check.

        The helper is patched to report the bundle unservable while a correct
        bundle (directory plus index.html) exists on disk. An independent
        existence check would install the fallback anyway; a fallback that tracks
        the helper skips it.
        """
        configured = bundle_root("correct")
        assert (configured / "index.html").is_file()

        monkeypatch.setattr(
            app_module, "resolve_frontend_bundle", lambda: (configured.resolve(), False)
        )
        application = create_app()
        assert _spa_fallback(application) is None

    def test_helper_reports_resolved_absolute_path(self, bundle_root) -> None:
        """The helper itself returns an absolute, resolved directory."""
        configured = bundle_root("correct")
        resolved, available = resolve_frontend_bundle()
        assert available is True
        assert resolved == configured.resolve()
        assert resolved.is_absolute()
