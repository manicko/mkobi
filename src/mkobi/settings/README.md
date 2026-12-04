# Packaged Settings Directory

This directory ships one configuration file, `app.yaml`. It is the packaged
YAML source for `mkobi.config.Settings` and is resolved by the application
itself; it is not a deployment template.

`app.yaml` carries **intentional overrides only** and currently declares no
values. Every effective default is owned by the Python definitions in
`src/mkobi/config.py`, so there is exactly one authority per setting. Add an
entry here only for a deployment-independent override that must outrank the
code default without being an environment variable or a secret.

Do not duplicate a code default in this file, and never put a secret here.

For supported settings, environment variables, Docker secrets and the full
source priority, use the maintained references:

- [`docs/06-backend/configuration.md`](../../../docs/06-backend/configuration.md)
- [Configuration management standard](../../../docs/06-backend/configuration-management-standard.md)

Source priority, highest to lowest: environment variables, Docker secret
files, the `.env` file, this directory's `app.yaml`, constructor keyword
arguments, then the code defaults. The packaged file stays present (even
comment-only) so a missing file and an empty document cannot behave
differently.
