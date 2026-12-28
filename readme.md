# GitHub PR Code Reviewer

An automated pull request code reviewer built with FastAPI and Python. When a pull request is opened or updated on GitHub, a webhook triggers a local FastAPI server that fetches the PR diff, sends it to an AI model for structured code review, and logs the line-by-line review feedback in the terminal.

## Features

- **Webhook Integration:** Listens to GitHub `pull_request` webhook events via FastAPI.
- **Line-Numbered Diff Parsing:** Automatically numbers diff lines so the AI can reference exact file lines.
- **Structured AI Review:** Uses OpenAI-compatible structured JSON outputs (e.g., Groq / OpenAI) to flag bugs, security flaws, and logic errors.
- **Extensible:** Currently prints reviews to the terminal and can be easily extended to post inline review comments directly back onto the GitHub PR.

---

## Prerequisites

- Python 3.10+
- [ngrok](https://ngrok.com) (to expose your local FastAPI server to GitHub webhooks)
- A GitHub account with a test repository
- An API key for your LLM provider (e.g., Groq or OpenAI)

---

## Setup & Installation

### 1. Clone the Repository & Install Dependencies

```bash
git clone https://github.com/himanshu427-droid/Agentic-AI-Pull-Request-Reviewer.git
cd Agentic-AI-Pull-Request-Reviewer

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install required packages
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Create a `.env` file in the root directory and configure the required credentials:

```env
# GitHub App Credentials
GITHUB_APP_ID=your_github_app_id
GITHUB_WEBHOOK_SECRET=your_webhook_secret
GITHUB_PRIVATE_KEY_PATH=path/to/your-app.private-key.pem

# LLM Configuration (e.g., Groq)
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

*(Note: Ensure `.env`, `.venv/`, and your `.pem` private key file are listed in `.gitignore`.)*

### 3. Start the Local Server & ngrok Tunnel

1. Start your local FastAPI server:
   ```bash
   uvicorn main:app --reload
   ```
   *(By default, this runs on `http://127.0.0.1:8000`.)*

2. In a separate terminal, start an ngrok tunnel pointing to port `8000`:
   ```bash
   ngrok http 8000
   ```
   Copy the generated HTTPS forwarding URL (e.g., `https://ngrok-free.app`).

### 4. Create and Configure the GitHub App

1. Go to **GitHub Settings** > **Developer settings** > **GitHub Apps** > **New GitHub App**.
2. Fill in the basic details:
   - **GitHub App name:** Choose a unique name (e.g., `local-pr-reviewer`).
   - **Homepage URL:** `https://github.com` (or your repo URL).
   - **Webhook URL:** `<your-ngrok-url>/webhooks/github` (update this to match your FastAPI route).
   - **Webhook secret:** Match the `GITHUB_WEBHOOK_SECRET` in your `.env` file.
3. Set **Repository permissions**:
   - **Pull requests:** `Read & write` (or `Read-only` while testing terminal output).
   - **Contents:** `Read-only`.
4. Under **Subscribe to events**, check **Pull request**.
5. Click **Create GitHub App**, generate and download a **Private key** (`.pem`), and copy the **App ID** into your `.env` file.
6. Go to **Install App** on the left sidebar and install it onto your **test repository**.

---

## Usage

1. Ensure both `uvicorn` and `ngrok` are running.
2. Create a new branch, make code changes, and **open a Pull Request** in your connected test repository.
3. Watch your FastAPI terminal output—you will see the incoming webhook event, diff processing logs, and the AI-generated code review comments printed in the console.

---

## Future Extensions

- **Post Comments to GitHub:** Use `PyGithub` or the GitHub REST API (`POST /repos/{owner}/{repo}/pulls/{pull_number}/reviews`) to publish the parsed JSON review comments directly onto the PR diff lines.
- **Background Tasks:** Offload LLM calls to FastAPI `BackgroundTasks` so webhook responses return `202 Accepted` immediately without risking GitHub's 10-second webhook timeout.
