# Agentic AI Code Review & Bug-Fix Bot

![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-orange)
![Groq](https://img.shields.io/badge/Groq-LLM_Inference-purple)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57)

An AI-powered GitHub pull request reviewer that uses specialized agents to identify potential security vulnerabilities, missing test cases, and code quality issues. The bot automatically reviews changed code, prioritizes findings, and generates suggested patches for serious issues directly within GitHub.

The goal is to reduce repetitive manual code review effort while keeping developers in control of code changes.

> **Project status:** Working local prototype. The FastAPI server, ngrok tunnel, GitHub webhook, live PR review comments, and AI-generated fix proposals have been tested manually. Automated evaluation, RAG integration, and production deployment are planned improvements.

## Key Features

- **Multi-agent code review:** Three specialized LLM reviewers run concurrently using LangGraph.
- **Automated GitHub integration:** Reviews are triggered by pull request events and posted as a consolidated PR comment.
- **Intelligent coordination:** Filters low-confidence findings, removes overlapping findings, and ranks issues by severity.
- **AI-generated fix proposals:** Generates unified diff patches for up to three high or critical findings by default.
- **Secure webhook handling:** Verifies incoming requests using HMAC-SHA256.
- **Structured LLM responses:** Uses Pydantic validation, API retries, and JSON repair requests.
- **Diff chunking:** Splits changes by file and hunk to manage LLM input size.
- **Duplicate review tracking:** Uses SQLite to skip previously reviewed PR commits.
- **Asynchronous processing:** Accepts webhook requests immediately and runs reviews in background tasks.
- **Human-in-the-loop:** Suggested fixes are never automatically applied or committed.

## Architecture

```mermaid
flowchart TD
    GH[GitHub pull request event] --> API[FastAPI webhook]
    API --> AUTH[HMAC signature verification]
    AUTH --> DB[SQLite duplicate check]
    DB -->|New eligible revision| BG[Background review task]
    BG --> DIFF[Fetch PR diff via GitHub API]
    subgraph LG[LangGraph review workflow]
        DIFF --> C[Diff chunking]
        C --> S[Security Agent]
        C --> T[Test Agent]
        C --> Y[Style Agent]
        S --> CO[Coordinator]
        T --> CO
        Y --> CO
        CO --> F[Fixer Agent]
    end
    F --> M[Markdown formatting]
    M --> P[Post GitHub PR comment]
    P --> L[Record reviewed commit in SQLite]
```

### Agent Responsibilities

| Agent | Responsibility |
|---|---|
| Security | Identifies potential vulnerabilities and unsafe coding practices. |
| Test | Identifies potentially missing test cases and untested edge cases. |
| Style | Reviews readability, maintainability, and code quality. |
| Coordinator | Filters, deduplicates, ranks, and summarizes reviewer findings. |
| Fixer | Generates suggested patches for high and critical findings. |

The reviewer agents use the same configurable LLM with different specialized prompts. LangGraph manages their execution and merges their findings through shared state. The coordinator combines deterministic Python rules with LLM-assisted selection and summarization.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.11+ | Application development |
| FastAPI / Uvicorn | Backend and webhook endpoints |
| LangGraph | Stateful multi-agent orchestration |
| Groq / Llama 3.3 70B | LLM inference (configurable model) |
| OpenAI Python SDK | Groq-compatible API client |
| GitHub REST API / HTTPX | Fetching diffs and posting comments |
| Pydantic | Configuration and response validation |
| SQLite | Persistent reviewed-commit tracking |
| ngrok | Public HTTPS tunnel for local webhook testing |
| uv | Dependency management |
| Docker / Compose | Container configuration (runtime verification pending) |

## Project Structure

```text
code-review-bot/
├── app/
│   ├── main.py                 # FastAPI endpoints and SQLite ledger
│   ├── config.py               # Environment configuration
│   ├── schemas.py              # Pydantic data models
│   ├── formatting.py           # Markdown review comments
│   ├── logging_utils.py        # Structured logging
│   ├── agents/
│   │   ├── reviewers.py        # Security, test and style agents
│   │   ├── coordinator.py      # Filtering and ranking
│   │   └── fixer.py            # Suggested patch generation
│   ├── github/
│   │   ├── client.py           # GitHub REST API integration
│   │   ├── diff.py             # Diff parsing and chunking
│   │   └── webhook.py          # Event parsing and HMAC verification
│   ├── graph/
│   │   └── review_graph.py     # LangGraph workflow
│   └── llm/
│       ├── client.py           # LLM calls, retries and validation
│       └── prompts.py          # Specialized agent prompts
├── scripts/
│   └── send_test_webhook.py    # Signed webhook smoke test
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- A [Groq API key](https://console.groq.com/)
- A GitHub token with access to the target repository and permission to read pull requests and write PR comments
- [ngrok](https://ngrok.com/) for live local webhook testing

### 1. Install dependencies

Clone this repository, open the project directory containing `pyproject.toml`, and run:

```powershell
uv sync --extra dev
Copy-Item .env.example .env
```

On Linux or macOS, use `cp .env.example .env` instead.

### 2. Configure environment variables

Edit `.env` with your own credentials:

```dotenv
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=llama-3.3-70b-versatile
GITHUB_TOKEN=your_github_token
GITHUB_WEBHOOK_SECRET=your_webhook_secret
```

Replace all placeholders with real values. Use a strong random webhook secret.

| Variable | Default / requirement |
|---|---|
| `GROQ_API_KEY` | Required |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` |
| `GITHUB_TOKEN` | Required for authenticated GitHub operations |
| `GITHUB_WEBHOOK_SECRET` | Required; must match GitHub configuration |
| `SKIP_DRAFTS` | `true` |
| `CHUNK_TOKEN_BUDGET` | `6000` estimated tokens |
| `MIN_CONFIDENCE` | `0.5` |
| `MAX_FIXES` | `3` |
| `LEDGER_PATH` | `review_ledger.sqlite3` |
| `LOG_LEVEL` | `INFO` |
| `QDRANT_URL`, `QDRANT_API_KEY` | Reserved for future retrieval; leave empty locally |

**Security:** Never commit `.env`, API keys, tokens, or webhook secrets. Use least-privilege GitHub credentials.

### 3. Start the backend

```powershell
uv run uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000/health`. Expected response:

```json
{"status":"ok"}
```

Interactive API documentation: `http://localhost:8000/docs`.

### 4. Connect GitHub using ngrok

In a separate terminal:

```powershell
ngrok http 8000
```

Copy the public HTTPS forwarding URL. In the target GitHub repository, open **Settings → Webhooks → Add webhook** and configure:

| Setting | Value |
|---|---|
| Payload URL | `https://<your-ngrok-url>/webhook/github` |
| Content type | `application/json` |
| Secret | Same value as `GITHUB_WEBHOOK_SECRET` |
| Events | Select individual events → Pull requests |
| Active | Enabled |

Open or update a pull request. Keep both the local server and ngrok running while testing.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Basic application health check |
| POST | `/webhook/github` | Receives signed GitHub webhook events |

The webhook supports `opened`, `synchronize`, and `reopened` pull request actions. Eligible requests receive HTTP `202 Accepted`; ignored events, skipped drafts, and previously reviewed commits receive `200`. Invalid signatures receive `401`.

## Demo and Manual Testing

1. Create a feature branch in a test repository.
2. Add a small code change containing a known issue, such as unsafe database query construction.
3. Push the branch and open a pull request.
4. Check the GitHub webhook delivery and local application logs.
5. Inspect the bot's PR comment for findings, severity, confidence, file locations, explanations, and any proposed patches.

A signed webhook smoke-test script is also available:

```powershell
uv run python scripts/send_test_webhook.py
```

Set `TEST_REPO` and `TEST_PR` to an existing PR you own for a complete review. A `202` response alone confirms acceptance, not successful completion of the background review.

### Docker (experimental)

Container configuration is included but has not been validated end to end:

```powershell
docker compose up --build
```

Compose defines the application on port 8000 and Qdrant on port 6333. Qdrant retrieval is not implemented. If SQLite cannot open its database inside the container, configure `LEDGER_PATH` to a writable location.

## Current Limitations

- LLM findings may contain false positives or miss real issues; accuracy has not yet been benchmarked.
- Reviews use PR diffs rather than full repository context. Reported line locations are not yet programmatically grounded against added lines.
- Fix proposals receive basic structural checks, not full applicability or test validation.
- SQLite tracking does not fully prevent simultaneous duplicate requests.
- Background tasks are not durable across server restarts.
- The latest fetched PR diff may differ from the revision that triggered an event.
- The application sends code changes to an external LLM provider; review repository confidentiality requirements before use.

## Roadmap

- [ ] Add automated unit and integration tests with mocked GitHub and LLM APIs.
- [ ] Build a 50-sample evaluation dataset (30 buggy and 20 clean samples).
- [ ] Measure detection rate, false positives, latency, and token usage.
- [ ] Compare single-agent and multi-agent review performance.
- [ ] Integrate Qdrant-based RAG for repository-specific coding guidelines.
- [ ] Improve finding grounding, patch validation, and prompt injection defenses.
- [ ] Add atomic duplicate prevention and persistent background jobs.
- [ ] Add GitHub Actions CI and verify container deployment.
- [ ] Support inline review comments and permanent cloud hosting.

## Design Decisions

**Why multiple agents?** Specialized prompts separate review responsibilities and allow concurrent analysis. Accuracy and latency benefits will be measured against a single-agent baseline.

**Why LangGraph?** Explicit nodes, edges, shared state, and fan-out/fan-in orchestration make the review workflow modular and extensible.

**Why Groq?** Hosted inference avoids running a large model locally, and its OpenAI-compatible API simplifies integration.

**Why human approval?** AI-generated fixes can be incorrect. The bot provides recommendations without automatically modifying the repository.

---

Built as a practical Agentic AI and backend engineering project focused on automated code review and developer productivity.
