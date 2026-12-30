import logging

import httpx
import requests
from github import GithubException, RateLimitExceededException
from sqlalchemy.exc import OperationalError


import db
from celery_app import app
import reviewer_service

log = logging.getLogger(__name__)


class TransientError(Exception):
    """A failure that is worth retrying."""



def is_transient(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TransportError, requests.ConnectionError,
                        requests.Timeout, RateLimitExceededException, OperationalError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        headers = exc.response.headers
        
        if status == 403 and ("retry-after" in headers
                              or headers.get("x-ratelimit-remaining") == "0"):
            return True
    elif isinstance(exc, GithubException):
        status = exc.status
    else:
        return False
    return status == 429 or status >= 500


MAX_DEFERRALS = 10



@app.task(name="review_pr", bind=True, autoretry_for=(TransientError,),
          max_retries=3, retry_backoff=True, retry_jitter=True)
def review_pr(self, event_id: int, deferrals: int = 0) -> None:
    try:
        event = db.claim_for_run(event_id)
        current = None if event else db.get_event(event_id)
    except OperationalError as exc:
        raise TransientError("database unavailable") from exc

    if event is None:
        if current and current.status == "running":
            if deferrals >= MAX_DEFERRALS:
                log.error("Gave up waiting for event %s; redeliver to recover", event_id)
                return
            self.apply_async((event_id, deferrals + 1), countdown=60,
                             retries=self.request.retries)
        return

    log.info("Reviewing event %s, attempt %s", event_id, self.request.retries + 1)

    try:
        reviewer_service.run_review(event.installation_id, event.repo, event.pr_number, event.head_sha)
    except Exception as exc:
        retry = is_transient(exc) and self.request.retries < self.max_retries
        # owned = db.finish_run(event_id, event.run_version, "queued" if retry else "failed")
        if retry and owned:
            raise TransientError(str(exc)) from exc
        raise

    # if not db.finish_run(event_id, event.run_version, "done"):
    #     log.warning("Event %s was taken over; status left unchanged", event_id)
