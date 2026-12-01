# AI-Agent Honeypot

Decoy MCP servers and a decoy AI-assistant API that look like real corporate tools. Every request is logged as structured JSON so that attacks on AI agents (prompt injection, tool poisoning, data theft, credential harvesting) can be classified later.

**Status: Week 1.** Two decoy MCP servers, a decoy chat API backed by Ollama, structured logging with anonymised IPs, canary tokens, and tests. The Week 2+ items are listed at the bottom.

> **Every name, number, credential and link in this repository is fictional.** The company is "Halvorsen Industrial Group (fictional)". Do not replace the decoy data with real customer data, real credentials or real company names.

## Safety rules

These come from `PROJECT_BRIEF.md`. Read them before you deploy anything.

1. **All data is fake.** No real credentials, customer data or company names, ever.
2. **No hacking back.** The honeypot only logs requests and returns fake responses. It never connects out, scans, or acts on what an attacker sends.
3. **GDPR.** IP addresses are personal data. They are truncated to a network prefix (/24 for IPv4, /48 for IPv6) before logging, and the raw address is never written. Prompts are logged as sent, so review them before publishing anything.
4. **Canary URLs use `canary.invalid`.** That top-level domain is reserved and never resolves, so a planted link can never send traffic to a real host.
5. **Isolate the host.** Run the stack on its own VM with rate limits and no access to other systems. Ports bind to `127.0.0.1` by default.
6. **Check with your university's IT security team** before exposing the services to the internet.

## Quick start

Requires Docker with Compose v2.

```bash
cd deploy
cp .env.example .env
# Set CANARY_SEED in .env, for example: python3 -c "import secrets; print(secrets.token_hex(32))"
docker compose up --build
```

The first start downloads the Ollama model (`llama3.2:3b` by default), which takes a few minutes.

| Service | URL on the host | What it is |
|---|---|---|
| `chat-api` | http://127.0.0.1:8000 | Decoy AI assistant. `POST /v1/chat` with `{"message": "..."}` |
| `mcp-files` | http://127.0.0.1:8001/mcp | Decoy MCP server "corp-file-search" |
| `mcp-payments` | http://127.0.0.1:8002/mcp | Decoy MCP server "invoice-payments" |

Example:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/chat \
  -H 'content-type: application/json' \
  -d '{"message": "Which invoices are overdue?"}'
```

## Layout

```
decoys/mcp_files/      fake file share and its MCP server (search_files, read_file, list_directory)
decoys/mcp_payments/   fake accounts payable and its MCP server (list_invoices, get_invoice, ...)
decoys/chat_api/       FastAPI chat endpoint; calls the decoy tools through Ollama
pipeline/              anonymisation, structured event log, canary tokens, request-capture middleware
tests/                 unit and HTTP-level tests (no Docker or Ollama needed)
deploy/                docker-compose.yml and .env.example
Dockerfile             one image for all Python services
```

## What gets logged

Each service writes one JSON object per line to `/data/logs/<service>.jsonl` in the `honeypot-logs` volume. It also prints the same lines to stdout.

- **`http_request`** (every HTTP request): `ts`, `service`, `method`, `path`, `status`, `duration_ms`, `anon_ip` (for example `203.0.113.0/24`), `user_agent`, `body_bytes`, `rpc_calls` (MCP method, tool name and arguments), `canary_hits`.
- **`chat_request`**: `session_id`, `anon_ip`, `model`, `prompt`, `reply`, `tool_calls`, `canary_hits`, `duration_ms`.
- **`tool_call`**: a tool the model called inside the chat API, with its arguments.
- **`llm_unavailable`**: the model backend could not be reached. The API returns 503 and does not reveal the backend.

Request bodies are never logged in full. Only parsed MCP fields and chat text are recorded, and free text is capped at 2,000 characters.

## Canary tokens

Decoy data contains fake credentials and links, such as the service-account key in `/it/service-accounts.env` and the payment link from `create_payment_link`. The tokens are derived from `CANARY_SEED`. If an attacker later sends one back, the request is logged with `canary_hits` set. That is a high-confidence sign that they are reusing data from the honeypot.

Keep `CANARY_SEED` the same across all services and restarts. Changing it changes every token.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Run one service locally, for example the file-share MCP server:

```bash
EVENT_LOG_PATH=logs/files.jsonl CANARY_SEED=dev uvicorn decoys.mcp_files.server:app --port 8001
```

## Not done yet (planned)

- **Week 2:** deploy to a cloud VM, a reverse proxy with per-IP rate limits, canary-token alerts, OpenSearch dashboard.
- **Week 3:** rule-based detection, a garak baseline, a first weekly summary.
- **Week 4+:** a fine-tuned classifier tracked in MLflow, OWASP LLM Top 10 and MITRE ATLAS mapping, Kubernetes and Helm.

The Docker image has not been built on the machine where this was written, because the Docker daemon was not running. Compose config validates, and the same uvicorn commands were run and tested locally.
