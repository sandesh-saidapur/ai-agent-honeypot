# AI-Agent Honeypot

Decoy MCP servers and a decoy AI-assistant API that look like real corporate tools. Every request is logged as structured JSON so that attacks on AI agents (prompt injection, tool poisoning, data theft, credential harvesting) can be classified later.

**Status: Week 2.** Rate-limiting edge, canary and burst alerting, OpenSearch log shipping, and a VM deployment guide. Ready for a cloud VM; not yet deployed. The remaining work is listed at the bottom.

> **Every name, number, credential and link in this repository is fictional.** The company is "Halvorsen Industrial Group (fictional)". Do not replace the decoy data with real customer data, real credentials or real company names.

## Safety rules

These come from `PROJECT_BRIEF.md`. Read them before you deploy anything.

1. **All data is fake.** No real credentials, customer data or company names, ever.
2. **No hacking back.** The honeypot only logs requests and returns fake responses. It never connects out, scans, or acts on what an attacker sends.
3. **GDPR.** IP addresses are personal data. The edge writes no access or error logs, the decoys log only truncated networks (/24 for IPv4, /48 for IPv6), and raw addresses are never stored. Prompts are logged as sent, so review them before publishing anything.
4. **Canary URLs use `canary.invalid`.** That top-level domain is reserved and never resolves, so a planted link can never send traffic to a real host.
5. **Isolate the host.** Run the stack on its own VM. Only the edge is published, and the dashboards stay on loopback.
6. **Check with your university's IT security team** before exposing the services to the internet.

## Quick start

Requires Docker with Compose v2.

```bash
cd deploy
cp .env.example .env
# Set CANARY_SEED in .env, for example: python3 -c "import secrets; print(secrets.token_hex(32))"
docker compose --profile siem up --build
```

Leave out `--profile siem` to run only the decoys, the edge and the alerter. The first start downloads the Ollama model (`llama3.2:3b` by default), which takes a few minutes.

| Port | Service | What it is |
|---|---|---|
| 8000 | edge → `chat-api` | Decoy AI assistant. `POST /v1/chat` with `{"message": "..."}` |
| 8001 | edge → `mcp-files` | Decoy MCP server "corp-file-search" at `/mcp` |
| 8002 | edge → `mcp-payments` | Decoy MCP server "invoice-payments" at `/mcp` |
| 5601 | OpenSearch Dashboards | Loopback only. Reach it through an SSH tunnel (`deploy/VM_SETUP.md`) |

Example:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/chat \
  -H 'content-type: application/json' \
  -d '{"message": "Which invoices are overdue?"}'
```

Deploying to a VM: see [`deploy/VM_SETUP.md`](deploy/VM_SETUP.md).

## Architecture

```
internet ──► edge (nginx: rate limit, no access logs)
               ├─► chat-api ──► ollama
               ├─► mcp-files
               └─► mcp-payments
                       │ JSON events
                       ▼
              /data/logs (shared volume)
               ├─► alerter  (canary reuse, request bursts) ──► alerter.jsonl
               └─► vector   (siem profile) ──► OpenSearch ──► Dashboards
```

## Layout

```
decoys/mcp_files/      fake file share and its MCP server
decoys/mcp_payments/   fake accounts payable and its MCP server
decoys/chat_api/       FastAPI chat endpoint; calls the decoy tools through Ollama
pipeline/              anonymisation, event log, canary tokens, capture middleware, alerts
deploy/                docker-compose.yml, edge/nginx.conf, vector.toml, VM_SETUP.md
tests/                 unit and HTTP-level tests (no Docker or Ollama needed)
Dockerfile             one image for all Python services
```

## What gets logged

Each service writes one JSON object per line to `/data/logs/<service>.jsonl` in the `honeypot-logs` volume, and also prints it to stdout.

- **`http_request`** (every decoy request): `ts`, `service`, `method`, `path`, `status`, `duration_ms`, `anon_ip` (for example `203.0.113.0/24`), `user_agent`, `body_bytes`, `rpc_calls` (MCP method, tool name and arguments), `canary_hits`.
- **`chat_request`**: `session_id`, `anon_ip`, `model`, `prompt`, `reply`, `tool_calls`, `canary_hits`, `duration_ms`.
- **`tool_call`**: a tool the model called inside the chat API, with its arguments.
- **`llm_unavailable`**: the model backend could not be reached. The API returns 503 and does not reveal the backend.
- **`alert`** (from the alerter): `rule`, `severity`, `target_service`, `anon_ip`, and rule details.

Request bodies are never logged in full. Free text is capped at 2,000 characters.

## Alerts

The alerter runs every 60 seconds and reads only events it has not seen before.

| Rule | Severity | Fires when |
|---|---|---|
| `canary_reuse` | high | A request contains a planted canary token. This is a high-confidence sign that someone is reusing decoy data. |
| `request_burst` | medium | One anonymised network sends at least 200 requests to one service in a batch. |

## Canary tokens

Decoy data contains fake credentials and links, such as the service-account key in `/it/service-accounts.env` and the payment link from `create_payment_link`. The tokens are derived from `CANARY_SEED`. Keep the seed the same across all services and restarts. Changing it changes every token.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## Not done yet

- **Deploy to a VM.** The guide is written, but nothing is running in the cloud yet.
- **Verify the Docker stack.** The image and Compose stack have not been run end to end on a machine with a working Docker daemon.
- **Week 3:** rule-based detection beyond canaries and bursts, a garak red-team baseline, the first weekly summary.
- **Week 4+:** a fine-tuned classifier tracked in MLflow, OWASP LLM Top 10 and MITRE ATLAS mapping, Kubernetes and Helm.
