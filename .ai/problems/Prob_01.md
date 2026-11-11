**Task: Audit and make all externally published PostgreSQL ports configurable via environment variables**

**Goal:**
Ensure that this Docker project can run alongside other Docker projects on the same host without PostgreSQL host-port conflicts.

**Requirements:**

1. Audit the entire repository and identify every place where a PostgreSQL **host/external port** is defined, published, referenced, or hardcoded, including:
   - All Docker Compose files (dev, test, production, overrides).
   - `.env` files and `.env.example` templates.
   - Shell scripts and startup scripts.
   - Database management, migration, backup, and testing scripts.
   - Configuration files and documentation.
   - CI/CD workflows, where applicable.

2. Make every PostgreSQL **host-published port** configurable via environment variables instead of hardcoding it.

3. Preserve the current default host port (`5433`) wherever it is already used. Do not introduce unnecessary changes to existing behavior.

4. Keep the PostgreSQL **internal container port** fixed at `5432`. Do not modify internal Docker networking or container-to-container `DATABASE_URL` connections such as `db:5432`.

5. Do not publish PostgreSQL ports in environments where they are currently not published. Preserve the existing security and networking behavior.

6. Use clear and consistent environment variable names, such as `POSTGRES_HOST_PORT`, with separate variables for different environments if necessary.

7. Update all relevant `.env.example` files and documentation so the host port can be changed without modifying source code or Docker Compose files.

8. Ensure that scripts and tools connecting to PostgreSQL through the host use the configured port rather than a hardcoded value.

9. Validate the changes using `docker compose config` for every affected Compose configuration and run relevant tests.

**Important constraints:**
- Change only externally published PostgreSQL host ports and their references.
- Do not parameterize internal PostgreSQL ports.
- Do not expose databases that were previously private.
- Do not modify CI/CD port mappings unnecessarily if they operate in isolated environments.
- Avoid unrelated refactoring.

**Expected result:**

I should be able to set a different PostgreSQL host port in the appropriate `.env` file, for example:

```dotenv
POSTGRES_HOST_PORT=5434
```

And Docker Compose should use that port automatically:

```yaml
ports:
  - "127.0.0.1:${POSTGRES_HOST_PORT:-5433}:5432"
```

**Acceptance criteria:**
- No relevant PostgreSQL host port remains hardcoded where configurability is required.
- Changing the environment variable changes the published PostgreSQL host port without code modifications.
- Internal PostgreSQL communication continues using port `5432`.
- Existing environments retain their current behavior by default.
- Multiple copies of the project can use different PostgreSQL host ports without conflicts.

**Before implementation:** Report the audit findings, identify the exact files requiring changes, and explain any exceptions. Then implement the necessary changes and provide a summary of modified files and validation results.

3) сейчас в .env ставим 15432