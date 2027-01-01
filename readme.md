# AI Pull Request Reviewer (V2)

A GitHub App that reviews pull requests with a Groq-hosted language model. FastAPI receives and verifies GitHub webhooks, PostgreSQL tracks deliveries and event state, and a Celery worker runs a LangGraph review workflow and posts a GitHub pull request review.

> **V2 is in progress.** See [Known limitations](#known-limitations) before deploying it beyond a test repository.

## Review flow

```text
GitHub pull_request webhook
    -> FastAPI validates the signature and records/deduplicates the delivery
    -> Celery task is published to Redis
    -> Worker fetches the PR diff pinned to the event's head commit
    -> Four LangGraph reviewer agents analyze the diff in parallel
    -> Findings are merged and checked against changed diff lines
    -> A summary and valid inline comments are posted as a GitHub PR review
```

The reviewer agents focus on static analysis, security, architecture, and style/maintainability. Findings include a file, line, diff side, category, severity, and explanation. GitHub only receives inline comments whose locations match lines in the diff; skipped findings are listed in the review summary.

## Requirements

- Python 3.10 or newer
- Docker Compose
- ngrok or another public HTTPS endpoint for local webhook testing
- A Groq API key and a model supported by Groq
- A GitHub App installed on a test repository, with:
  - **Pull requests:** Read and write
  - **Contents:** Read
  - **Webhook event:** Pull request

Configure the webhook URL as `https://<your-tunnel-host>/webhooks/github` and set a webhook secret. Keep the App's private key outside the repository.

## Setup

Run these commands from the project directory. PowerShell example:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install langgraph langchain-groq
```

`requirements.txt` currently does not include the LangGraph and LangChain Groq packages imported by V2, so install them separately as shown above.

Create a `.env` file in the project directory using the template below. Start PostgreSQL and Redis, then initialize the database:

```powershell
docker compose up -d
python init_db.py
```

`init_db.py` creates missing tables; it does not migrate existing tables. Use a fresh development database unless you have applied any required schema changes yourself.

## Configuration

The application loads settings from `.env`. The database setting is named **`DB_URL`** in the current code (not `DATABASE_URL`).

```dotenv
GITHUB_APP_ID=123456
GITHUB_PRIVATE_KEY_PATH=C:/Users/your-name/.secrets/github-app.pem
GITHUB_WEBHOOK_SECRET=replace-with-the-webhook-secret
GROQ_API_KEY=replace-with-your-groq-api-key
GROQ_MODEL=openai/gpt-oss-120b
DB_URL=postgresql+psycopg://user:password@localhost:5432/appdb
REDIS_URL=redis://localhost:6379/0
```

`GITHUB_PRIVATE_KEY_PATH` must point to the GitHub App's PEM private key. `GROQ_MODEL` must be set to a model available to your Groq account; the code does not currently provide a default.

The Compose file creates a development database using `user` / `password` / `appdb`, matching the sample `DB_URL`. Replace these credentials for any non-local use.

## Run locally

Start each process in a separate terminal, with the virtual environment activated and the working directory set to the project root.

**Terminal 1 - Celery worker**

```powershell
celery -A celery_app worker --loglevel=info --pool=solo
```

**Terminal 2 - API**

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 3 - HTTPS tunnel**

```powershell
ngrok http 8000
```

Set the GitHub App webhook URL to the HTTPS URL shown by ngrok, followed by `/webhooks/github`. Open or reopen a pull request in the installed test repository and inspect the API, Celery, and GitHub delivery logs.

## Events and recovery

Events are deduplicated by GitHub delivery ID and by repository, PR number, and head SHA. The database tracks these states:

| Status | Meaning |
|---|---|
| `pending` | Recorded but not confirmed published to Redis |
| `queued` | Waiting for a worker or retry |
| `running` | Claimed by a worker |
| `done` | Review completed |
| `failed` | Queue publication or review failed |

The current recovery leases are 60 seconds for `pending`, 330 seconds for `running`, and 20 minutes for `queued`. A failed or stale event can be retried by redelivering it from the GitHub App's **Recent Deliveries** page.

## Tests

The reliability tests use the configured PostgreSQL database; Redis is not needed for the database tests. Use a disposable development database:

```powershell
pytest test_reliability.py
```

The current test file still imports the earlier `review` module, which is not present in the V2 project layout. Update that legacy test reference before expecting the test module to run successfully.

## Project layout

| File | Purpose |
|---|---|
| `main.py` | GitHub webhook endpoint and queue publication |
| `tasks.py` | Celery review task, retries, and event status transitions |
| `celery_app.py` | Celery and Redis configuration |
| `db.py` | PostgreSQL event table, claims, and leases |
| `init_db.py` | Creates database tables |
| `reviewer_service.py` | Fetches the PR diff, invokes the reviewer graph, validates findings, and posts the review |
| `multiagent_reviewer.py` | LangGraph workflow and specialized reviewer agents |
| `github_client.py` | GitHub App authentication and GitHub API helpers |
| `config.py` | Environment and webhook action configuration |
| `docker-compose.yml` | Local PostgreSQL and Redis services |

## Known limitations and incomplete work

- The configured pull request action set currently contains the misspelling `synchronyze`; GitHub sends `synchronize`, so new commits pushed to an existing PR are currently ignored. Open and reopen events are accepted.
- Reviewer output is currently requested as JSON text and parsed manually. The model can return malformed or truncated JSON, causing the review task to fail.
- Multiple agents can produce overlapping findings; merging only removes findings with matching file, line, and category.
- A PR whose head SHA changes before review is processed should be skipped, but the current stale-commit branch in `reviewer_service.py` still needs correction.
- `test_reliability.py` contains a reference to the removed V1 `review` module.
- `init_db.py` creates tables but is not a migration system.

## Security and privacy

- Never commit `.env` or private keys. Do not paste API keys into issues, logs, or source code.
- PR diffs and repository code are sent to Groq for analysis. Only install the App on repositories whose code may be processed by that service.
- The worker currently logs complete model messages; those logs may contain review text and model reasoning. Restrict access to worker logs.
- The Compose file publishes PostgreSQL and Redis ports on the host. Keep this setup local to a trusted development machine; bind the ports to loopback and use proper credentials before exposing services to a network.
