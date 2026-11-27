# Secret handling review

Date: 2026-11-27

## Existing controls

- `.env` and `.env.*` are ignored by Git except the committed `.env.example`.
- Root and web `.dockerignore` already excluded environment files. Rules now
  also exclude local secret/certificate files and generated backup artifacts.
- The observability setup script writes random local service credentials to the
  ignored `.env` without printing their values.
- CI live-evaluation credentials previously existed at the job environment
  scope. They are now scoped to the step that starts the API process.
- Demo PostgreSQL defaults to a low-entropy local-only password, but its port is
  loopback-bound. Compose supports a URL-safe override; changing an environment
  value does not rotate the password stored in an existing database volume.

## Changes

The local secret boundaries and CI injection rules are documented in
`docs/secret-management.md`. New ignored paths cover `/secrets/`, `/backups/`,
private keys/certificates, and common database/snapshot backup extensions.
The LLM credentials are not stored in the workspace or the research report.

## Validation

- `git check-ignore -v` confirmed `.env`, `.env.local`, `/secrets/`, and
  `/backups/` paths are ignored. `.env.example` remains trackable.
- `docker compose config --quiet` completed successfully after introducing
  the optional PostgreSQL password interpolation.
- The Actions YAML was inspected to confirm LLM Secrets are step-scoped to API
  startup only.
- No credentials, local `.env`, or backup data were read into the report.
- No tests or remote workflows were run in this iteration.

## Deployment limitation

The project does not yet use a production secret manager. That choice depends
on the hosting platform and is deferred until deployment selection. The
PostgreSQL defaults in `docker-compose.yml` are for local demo use only.
