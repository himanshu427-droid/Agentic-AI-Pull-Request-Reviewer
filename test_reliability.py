"""Run against your local Postgres (Redis not needed): pytest test_reliability.py"""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, func, update

import db
import main
import review
import tasks



@pytest.fixture
def values():
    repo = f"test/{uuid.uuid4()}"
    yield {"delivery_id": repo, "installation_id": 1, "repo": repo,
           "pr_number": 1, "head_sha": "abc"}
    with db.engine.begin() as conn:
        conn.execute(delete(db.events).where(db.events.c.repo == repo))



def together(fn, count=10):
    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(lambda _: fn(), range(count)))



def test_duplicates_publish_once(values, monkeypatch):
    sent = []
    monkeypatch.setattr(main.review_pr, "delay", sent.append)
    together(lambda: main.record_and_enqueue(values))
    assert len(sent) == 1



def test_only_one_worker_claims(values):
    event_id, _ = db.insert_event(**values)
    wins = together(lambda: db.claim_for_run(event_id))
    assert sum(w is not None for w in wins) == 1


def test_publish_failure_is_recoverable(values, monkeypatch):
    def down(_):
        raise ConnectionError
    monkeypatch.setattr(main.review_pr, "delay", down)
    assert main.record_and_enqueue(values).status_code == 503
    event_id, _ = db.insert_event(**values)
    assert db.get_event(event_id).status == "failed"
    sent = []
    monkeypatch.setattr(main.review_pr, "delay", sent.append)
    together(lambda: main.record_and_enqueue(values))
    assert sent == [event_id]


def test_abandoned_run_is_reclaimed(values):
    event_id, _ = db.insert_event(**values)
    assert db.claim_for_run(event_id)
    assert db.claim_for_run(event_id) is None
    with db.engine.begin() as conn:
        conn.execute(update(db.events).where(db.events.c.id == event_id)
                     .values(updated_at=func.now() - db.RUN_LEASE * 2))
    assert db.claim_for_run(event_id)


@pytest.mark.parametrize("late_status", ["done", "failed", "queued"])
def test_old_worker_cannot_overwrite(values, late_status):
    event_id, _ = db.insert_event(**values)
    old = db.claim_for_run(event_id)
    with db.engine.begin() as conn:
        conn.execute(update(db.events).where(db.events.c.id == event_id)
                     .values(updated_at=func.now() - db.RUN_LEASE * 2))
    new = db.claim_for_run(event_id)
    assert not db.finish_run(event_id, old.run_version, late_status)
    assert db.get_event(event_id).status == "running"
    assert db.finish_run(event_id, new.run_version, "done")


def test_diff_is_pinned_to_event_commit(monkeypatch):
    asked = []
    gh = review.github_client
    monkeypatch.setattr(gh, "installation_token", lambda i: "t")
    monkeypatch.setattr(gh, "head_sha", lambda *a: "head1")
    monkeypatch.setattr(gh, "base_sha", lambda *a: "base1")
    monkeypatch.setattr(gh, "compare_diff", lambda t, r, b, h: asked.append((b, h)) or "")
    monkeypatch.setattr(review.llm, "review_diff", lambda d: [])
    review.run_review(1, "o/r", 1, "head1")
    assert asked == [("base1", "head1")]


@pytest.mark.parametrize("deferrals,expected", [(0, 1), (tasks.MAX_DEFERRALS, 0)])
def test_waiting_is_bounded(values, monkeypatch, deferrals, expected):
    event_id, _ = db.insert_event(**values)
    db.claim_for_run(event_id)
    sent = []
    monkeypatch.setattr(tasks.review_pr, "apply_async", lambda *a, **k: sent.append(a))
    tasks.review_pr.run(event_id, deferrals)
    assert len(sent) == expected
