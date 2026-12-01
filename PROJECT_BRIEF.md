# AI-Agent Honeypot: threat intelligence for AI agents and MCP servers

## One-line pitch
Deploy realistic **decoy MCP servers and AI-agent tools** on the internet, record how real attackers try to abuse
AI agents (prompt injection, tool poisoning, data theft, credential harvesting), classify the attacks, and publish
a monthly **"AI Agent Threat Report"** with a SOC-style dashboard.

## Why it matters (the story for recruiters)
- Companies are connecting AI agents to real tools via MCP right now, and almost nobody has data on how attackers
  target them. You would produce **new, real data**, which makes this research, not a demo.
- It combines your rarest asset, **3 years in a bank SOC at IBM**, with modern agent technology.
- Directly relevant for SAP's AI-cybersecurity roles, Allianz, Siemens, Bosch and every company running a SOC.

## Scope
**MVP (weeks 1–3)**
1. 2–3 decoy MCP servers that look real: e.g. "corp-file-search", "invoice-payments", "hr-employee-lookup".
   They return convincing **fake** data and canary tokens, and log every request.
2. A decoy "AI assistant" web endpoint (chat API) that accepts prompts and calls the decoy tools.
3. Central logging: every request, prompt, tool call, IP (anonymised), user agent, timing.
4. Dashboard: attacks over time, top techniques, top tools targeted.

**v2 (weeks 4–6)**
- Attack **classifier** (rules + fine-tuned small transformer) mapped to the **OWASP Top 10 for LLM
  Applications** and **MITRE ATLAS** techniques.
- Run on **Kubernetes** (Helm chart), classifier versions tracked in **MLflow**.
- Red-team your own honeypot with **garak** / **PyRIT** to create a labelled baseline.
- Monthly public report (blog/LinkedIn + PDF) with numbers and example attack chains (sanitised).

## Architecture
```
Internet ──► Decoy MCP servers (Python MCP SDK, FastAPI) ─┐
         ──► Decoy chat-assistant API (FastAPI + small LLM) ─┤──► Event pipeline (Vector/Fluent Bit or simple queue)
                                                              │
                     canary tokens (fake keys, URLs, docs) ───┘
                                     ▼
              Storage: OpenSearch (events) + Postgres (cases)
                                     ▼
       Enrichment: IP anonymisation, GeoIP (country only), technique classifier (MLflow-tracked)
                                     ▼
       SOC dashboard: OpenSearch Dashboards or Grafana + alert rules  →  monthly threat report
Deployment: Docker → Kubernetes (k3s on a cheap cloud VM), Helm chart, GitHub Actions CI
```

## Tech stack
| Area | Tools |
|---|---|
| Decoys | Python **MCP SDK**, FastAPI, a small local LLM (Ollama) for the fake assistant |
| Detection | Regex/rule engine + Hugging Face transformer fine-tuned on public prompt-injection datasets |
| Red teaming | **garak**, **PyRIT**, your own attack scripts |
| Data / SOC | OpenSearch + Dashboards or Grafana, Postgres, alert rules (your QRadar experience) |
| MLOps / ops | **MLflow**, Docker, **Kubernetes (k3s) + Helm**, GitHub Actions, Terraform (optional) |
| Frameworks | OWASP Top 10 for LLM Applications, MITRE ATLAS, GDPR |

## Data
- **Live data** from your honeypots (start collecting early; attacks build up over weeks).
- **Training data** for the classifier: public prompt-injection datasets on Hugging Face (check each licence),
  plus your own red-team runs.

## Milestones
| Week | Deliverable |
|---|---|
| 1 | Two decoy MCP servers + decoy chat API running locally; structured logging |
| 2 | Deploy to a cloud VM (Hetzner or AWS free tier); canary tokens; OpenSearch dashboard |
| 3 | Rule-based detection + first weekly summary; red-team baseline with garak |
| 4 | Fine-tuned classifier tracked in MLflow; OWASP / MITRE ATLAS mapping |
| 5 | Kubernetes + Helm deployment; alert rules; README + architecture diagram |
| 6 | First public "AI Agent Threat Report" (30 days of data) |

## Numbers to aim for
- Days online and number of real interactions captured (e.g. "2,400 requests from 310 IPs in 30 days").
- Share of attempts by technique (prompt injection, tool poisoning, credential theft, recon).
- Classifier precision/recall on the labelled set (target ≥ 0.9 F1).
- Mean time from attack to alert.

## Risks and rules (read before deploying)
- **Never** use real credentials, real customer data or real company names. Everything must be fake and clearly
  yours.
- **No hacking back** and no active interaction beyond logging and fake responses.
- **GDPR:** IP addresses are personal data. Anonymise/truncate them before storing, keep raw logs short, publish
  only aggregates.
- Respect your cloud provider's terms of service (honeypots are usually allowed, scanning others is not).
- Rate-limit and isolate the VM so the honeypot can't be used to attack anyone else.
- If unsure, ask your university's IT security team for a quick review. It also makes a good conversation.

## Repo layout
```
ai-agent-honeypot/
  decoys/mcp_files/  decoys/mcp_payments/  decoys/chat_api/
  pipeline/          enrichment, anonymisation
  detection/         rules, classifier training (MLflow)
  redteam/           garak / PyRIT configs, attack scripts
  dashboards/        OpenSearch/Grafana exports, alert rules
  deploy/helm/  deploy/docker-compose.yml
  reports/           monthly threat reports
  README.md   README.de.md
```

## Kickoff prompt for the first Cowork chat in this folder
> Read PROJECT_BRIEF.md. Build Week 1: two decoy MCP servers (fake file search and fake payments) using the
> official Python MCP SDK, plus a FastAPI decoy chat API backed by Ollama. All data must be fake. Log every request
> as structured JSON (timestamp, anonymised IP, tool, arguments, prompt) and run everything with Docker Compose.
> Add tests and a README explaining the safety rules.

## CV bullet (fill in real numbers when done)
**AI-Agent Honeypot** — decoy MCP servers capturing real-world attacks on AI agents; XX attacks from XX sources in
30 days, classified to OWASP LLM Top 10 / MITRE ATLAS with a fine-tuned model (F1 0.XX); Kubernetes, MLflow,
OpenSearch SOC dashboard.
