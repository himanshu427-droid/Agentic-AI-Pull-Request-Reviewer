import json
import  logging
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request

from reviewer import fetch_diff, review_diff
from utils import valid_signature


load_dotenv()


ACTIONS = {"opened", "reopened", "synchronize"}

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


app = FastAPI()




def process_pr(installation_id: int, repo: str, number: int) -> None:
    try:
        comments = review_diff(fetch_diff(installation_id, repo, number))
        print(f"\n=== Review of {repo}#{number} ===")
        print(json.dumps(comments, indent=2), flush=True)
    except Exception:
        log.exception("Review failed for %s#%s", repo, number)




@app.post("/webhooks/github", status_code=202)
async def github_webhook(
    request: Request,
    background: BackgroundTasks,
    x_hub_signature_256: str | None = Header(None),
    x_github_event: str | None = Header(None),
):
    body = await request.body()  
    if not valid_signature(body, x_hub_signature_256):
        raise HTTPException(401, "Invalid signature")

    if x_github_event != "pull_request":
        return {"status": "ignored"}

    payload = json.loads(body)
    if payload["action"] not in ACTIONS:
        return {"status": "ignored"}
    
    print(payload["installation"]["id"])

    background.add_task(
        process_pr,
        payload["installation"]["id"],
        payload["repository"]["full_name"],
        payload["pull_request"]["number"],
    )

    return {"status": "accepted"}



@app.get("/")
async def home():
    return "Hello"