# OCI Always Free deployment

This profile runs the complete demo on one Ubuntu ARM64 VM: React/Nginx,
FastAPI/MCP, PostgreSQL, Qdrant, and Caddy. PostgreSQL, Qdrant, and FastAPI
have no published host ports. Caddy is the only internet-facing service.

The profile is intended for the synthetic hackathon demo. OCI Always Free has
capacity and idle-reclamation limits; it is not a high-availability deployment.
See the current constraints and source links in
[`research/deployment/free-hosting-options-2026-11-28.md`](../../research/deployment/free-hosting-options-2026-11-28.md).

## 1. Create the OCI VM

In OCI Console create an Always Free eligible `VM.Standard.A1.Flex` instance:

- Ubuntu ARM64 image.
- 2 OCPUs and 12 GB RAM (do not exceed the Always Free quota).
- 50 GB boot volume; all boot and block volumes together must remain within
  the account's Always Free storage quota.
- Assign a public IPv4 address. We use `<public-ip>.nip.io` as a temporary
  DNS name, so no paid domain is needed for the demo.
- Add your SSH **public** key. Keep the private key on your own computer.
- In the subnet security list/NSG, allow TCP 22 only from your own IP and TCP
  80/443 from the internet. Do not allow 5432, 6333, 8000, or 5173.

If the console reports that the ARM shape has no host capacity, try a different
availability domain in the selected home region or retry later. Do not select a
paid shape to work around the error.

## 2. Install Docker and get the source

Connect over SSH and install Docker Engine plus the Compose plugin using
Docker's official Ubuntu instructions. Then:

```sh
sudo mkdir -p /opt/ai-kuznica
sudo chown "$USER":"$USER" /opt/ai-kuznica
git clone https://github.com/kostIT13/AI-kuznica-corp-docs.git /opt/ai-kuznica
cd /opt/ai-kuznica
```

Use the repository's default branch containing this deployment profile. Do not
copy a local `.env` or any credentials into Git.

## 3. Create secrets on the VM

Copy the tracked template to the ignored root-level env file and edit it on the
VM:

```sh
cp deploy/oci/env.example .env.oci
openssl rand -hex 32
openssl rand -hex 16
openssl rand -hex 16
chmod 600 .env.oci
```

Use the first random value as `POSTGRES_PASSWORD`; use the second and third
values as the demo employee and specialist codes. Set `PUBLIC_HOST` to
`<actual-public-ip>.nip.io` and set the real OpenAI-compatible LLM base URL,
model and API key. `.env.oci` is ignored by Git. Do not paste secrets into chat
or terminal transcripts.

## 4. Build, migrate, import and start

Build for the VM's native ARM64 architecture:

```sh
docker compose --env-file .env.oci -f deploy/oci/compose.yaml build
docker compose --env-file .env.oci -f deploy/oci/compose.yaml up -d postgres qdrant
docker compose --env-file .env.oci -f deploy/oci/compose.yaml run --rm api alembic upgrade head
docker compose --env-file .env.oci -f deploy/oci/compose.yaml run --rm api python -m ai_kuznica.ingestion /app/fixtures/demo/manifest.yaml --index
docker compose --env-file .env.oci -f deploy/oci/compose.yaml up -d
```

The first image build and BGE‑M3 download take time. Model files are stored in
the `model_cache` volume; PostgreSQL and Qdrant use their own persistent
volumes. The manifest is synthetic and the import command is repeatable.

## 5. Verify

```sh
docker compose --env-file .env.oci -f deploy/oci/compose.yaml ps
curl --fail --show-error "https://${PUBLIC_HOST}/health/live"
curl --fail --show-error "https://${PUBLIC_HOST}/health/ready"
```

Open `https://<actual-public-ip>.nip.io` in a browser. `nip.io` resolves that
hostname to the embedded IP; Caddy obtains a normal HTTPS certificate for the
hostname. This free DNS alias is a third-party dependency and has no uptime
guarantee; use a domain you control for a longer-lived deployment. The API and
browser use one origin, so the UI can open a demo session and use SSE without a
separate CORS configuration. Confirm the browser shows a trusted HTTPS
certificate before entering an access code.

To inspect startup:

```sh
docker compose --env-file .env.oci -f deploy/oci/compose.yaml logs --tail=150 api web caddy
```

## Operations and recovery

- Never publish the PostgreSQL or Qdrant ports or mount their Docker socket.
- Keep SSH key-only and restrict TCP 22 to your own IP in the OCI firewall.
- Keep `.env.oci` readable only by the deployment account. Rotate the demo
  codes and LLM key after the event.
- Use `docker compose down` only when needed. Do **not** add `-v`: volumes hold
  the database, vector index, model cache, and Caddy certificate state.
- A VM can be reclaimed under Always Free idle rules. Keep an offline copy of
  the env file and run PostgreSQL/Qdrant backups before important changes.
- This profile does not provide HA or remote backups. Complete public smoke
  checks and backup/restore rehearsal before describing the service as a
  production deployment.
