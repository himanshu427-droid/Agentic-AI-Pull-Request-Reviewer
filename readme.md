# AI Pull Request Reviewer 

A GitHub App that reviews new pull requests with an LLM. The webhook returns immediately and a Celery worker runs the review. 

## How it works

    GitHub PR opened
      -> FastAPI: verify signature, deduplicate (PostgreSQL)
      -> Redis queue
      -> Celery worker: fetch diff for that commit, call Groq model, print JSON
      -> Langgraph agents give reviews and comments of diff
      -> Findings are merged and posted as comments On PR

## Requirements

- Python 3.10+
- Docker with Compose
- ngrok
- Groq API key
- A GitHub App with:
  - Permissions: Pull requests (read and write), Contents (read)
  - Event: Pull request
  - Webhook URL: `https://<ngrok-host>/webhooks/github`, with a secret

Install the App on a test repository and keep its private key outside the project.

## Setup

    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    setup .env
    docker compose up -d
    python init_db.py


## Configuration (`.env`)

| Variable | Purpose |
|---|---|
| `GITHUB_APP_ID` | App ID |
| `GITHUB_PRIVATE_KEY_PATH` | Path to the `.pem` file |
| `GITHUB_WEBHOOK_SECRET` | Same secret as in the App settings |
| `GROQ_API_KEY` | Groq API key |
| `GROQ_MODEL` | Defaults to `gpt-6-luna` |
| `DATABASE_URL` | `postgresql+psycopg://user:password@localhost:5432/appdb` |
| `REDIS_URL` | `redis://localhost:6379/0` |

The database user, password and name must match your Compose file.

## Run

Use three terminals:

    celery -A celery_app worker --loglevel=info --pool=solo
    uvicorn main:app --port 8000
    ngrok http 8000

Then open a pull request in the test repository.

## Test

With PostgreSQL running and `.env` filled in:

    pytest test_reliability.py

The tests create and delete their own rows. Use a development database.

## Project layout

| File | Role |
|---|---|
| `main.py` | Webhook endpoint |
| `tasks.py` | Celery task, retries, status changes |
| `celery_app.py` | Celery settings |
| `db.py` | Table, claims and leases |
| `init_db.py` | Creates or upgrades the table |
| `reviewer_service.py` | Script for fetching and reviewing diff and posting comments |
| `multiagent_reviewer.py` | Langgraph multi-agent reviewer |
| `github_client.py` | GitHub API calls |
| `config.py` | Environment settings |


## Event states

| Status | Meaning |
|---|---|
| `pending` | Recorded, not yet confirmed in the queue |
| `queued` | Waiting for a worker or a retry |
| `running` | Claimed by a worker |
| `done` | Finished, or skipped because the PR had newer commits |
| `failed` | Could not be published or reviewed |

Redelivering a webhook from the App's **Recent Deliveries** page republishes a `failed` event, or one stuck in `pending` (over 60 s), `running` (over 330 s) or `queued` (over 20 mins).

## V1->V2
- Added langgraph multi-agent review 
- Storing findings, merging, processing and posting as comments to PR

## Known limitations

- Currently giving similar overlapping findings by seperate agents
- Limitations of groq model(stopping due to token, length, etc.)

## Security

- Never commit `.env` or `.pem` files.
- Keep PostgreSQL and Redis bound to `127.0.0.1`.
- PR diffs are sent to OpenAI. Do not install the App on repositories where that is not allowed.
