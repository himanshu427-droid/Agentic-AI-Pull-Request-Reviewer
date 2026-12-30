import hashlib
import hmac
import json
import logging

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

import config
import db
from tasks import review_pr

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")
app = FastAPI()



def valid_signature(body: bytes, header: str | None) -> bool:
    if not header:
        return False
    expected = "sha256=" + hmac.new(
        config.WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())




def record_and_enqueue(values: dict) -> JSONResponse:
    event_id, is_new = db.insert_event(**values)

    # if not is_new and not db.claim_for_enqueue(event_id):
    #     log.info("Duplicate delivery %s ignored", values["delivery_id"])
    #     return JSONResponse({"status": "duplicate"}, 200)

    try:
        review_pr.delay(event_id)
    except Exception:
        log.exception("Could not enqueue event %s", event_id)
        db.set_status(event_id, "failed", only_if=("pending",))
        return JSONResponse({"status": "queue unavailable"}, 503)


    db.set_status(event_id, "queued", only_if=("pending",))
    return JSONResponse({"status": "accepted"}, 202)



@app.post("/webhooks/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(None),
    x_github_event: str | None = Header(None),
    x_github_delivery: str | None = Header(None),
):
    body = await request.body()
    if not valid_signature(body, x_hub_signature_256):
        raise HTTPException(401, "Invalid signature")

    if x_github_event != "pull_request":
        return {"status": "ignored"}
    
    payload = json.loads(body)

    if payload["action"] not in config.ACTIONS:
        return {"status": "ignored"}
    
    if not x_github_delivery:
        raise HTTPException(400, "Missing delivery ID")

    pr = payload["pull_request"]

    return await run_in_threadpool(record_and_enqueue, {
        "delivery_id": x_github_delivery,
        "installation_id": payload["installation"]["id"],
        "repo": payload["repository"]["full_name"],
        "pr_number": pr["number"],
        "head_sha": pr["head"]["sha"],
    })
