# Isolated synthetic B05 browser validation recipe

Date: 2026-10-28. Read-only environment research; no environment was created by this recipe. Execute only after the relevant repair commits are locally accepted. Actual browser evidence remains pending.

## Isolation

Use uniquely named browser container, main database and scratch database. Test DB/Redis services are on host ports 5434/6381. The app always uses config.DATABASE_URL / DATABASE__DBNAME; ENV=test also recreates DATABASE__TEST_DBNAME on startup regardless RECREATE_TEST_DB=false. Both names must be unique and recorded. Shutdown drops neither database.

The startup recreation guard additionally requires the scratch name to match ^bidb_test(_[A-Za-z0-9]+)?$. Use a unique alphanumeric suffix, for example bidb_test_b05browserc47a9e; never reuse the bare shared bidb_test name. Verify absence and exact main/scratch identities before launch. A unique name outside that pattern is refused even if it would otherwise be safe.

Create only the owned main DB as OWNER mkobi_app through test-db postgres. Existing Linux test-app image supplies libmagic and source/test mounts. Use docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps -d with owned container name, 127.0.0.1:8002:8000, frontend/dist mounted read-only at /app/frontend/dist, ENV=test, both explicit database names, AUTO_MIGRATE=true, isolated recorded Redis DB and unique synthetic ADMIN_USERNAME. Command: /app/.venv/bin/uvicorn mkobi.main:app --host 0.0.0.0 --port 8000. Existing service defaults supply synthetic test credentials; no .env access is needed.

Build frontend with empty VITE_API_URL so it uses same-origin /api/v1. The API serves the actual built SPA, avoiding Vite's http://app:8000 development proxy. Open actual browser at http://127.0.0.1:8002/dashboard/<owned dashboard ID>. Choose a different free loopback port if needed and record it.

## Actor and data

Before HTTP provisioning, assert config.database.dbname and test_dbname equal the exact recorded names and differ from each other. In an owned container session also assert SELECT current_database() equals the owned main database. Fail closed on any mismatch.

POST /api/v1/auth/login JSON email/password using the uniquely bootstrapped synthetic admin. POST /api/v1/dashboards/packages/theiss/apply with bearer token and synthetic name. Parse its response as DashboardPackageApplyResult. Recheck the actual DB before direct synthetic fixture writes.

Reuse tests/dashboard_packages/query_fixtures.py CURRENT_ROWS+PRIOR_ROWS and insert_bases. Augment literal brand OTHERS, a long source label and audience A2 via dataclasses.replace; actual ordinary fixtures use A1. Insert into every frozen runtime graph mapping. In the SAME transaction replace the complete Dashboard.config dictionary with package_data_state COMPATIBLE, published_revision=1, reset_epoch=0 and binding.data_contract_fingerprint. seed_bases alone writes rows but does not set publication metadata.

Verify actual HTTP package-query for audience A1 and selected brands A/B/OTHERS returns all 11 charts before the browser walkthrough. This direct seed establishes a coherent synthetic fixture, not ingestion acceptance. B06/B07 must still exercise actual batch upload.

## Required observations

Record exact commits, fixture, generation, browser and viewport. Exercise first required audience, two audience choices, brand Select all/Clear and selected-value retention, later option pages, measure/date/profile-year/threshold scopes and recovery errors. Inspect actual Plotly G03 axes/year traces, G01/G04 segment and total labels, clipped/full-prior metadata, G11 arrows/year key/two separate summary boxes, null gaps and long literal labels at desktop/narrow widths. Use actual browser/computer tools; mocked props do not replace visual proof.

## Cleanup

Stop/remove only the owned container. Verify the exact recorded database names, then drop only owned main+scratch databases after connections stop. Never compose down -v or flush Redis. Record prior Redis keys; prefer login counter expiry and delete only keys proven uniquely owned. Preserve other local services and databases. No worker/RQ job or upload staging is required for this direct fixture path.
