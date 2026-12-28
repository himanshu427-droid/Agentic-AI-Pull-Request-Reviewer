"""The review itself. No FastAPI or Celery here; errors are raised, not swallowed."""
import json

import github_client
import llm


def run_review(installation_id: int, repo: str, pr_number: int, head_sha: str) -> None:
    token = github_client.installation_token(installation_id)
    if github_client.head_sha(token, repo, pr_number) != head_sha:
        print(f"Skipping {repo}#{pr_number}: newer commits exist", flush=True)
        return
    base = github_client.base_sha(token, repo, pr_number)
    comments = llm.review_diff(github_client.compare_diff(token, repo, base, head_sha))
    print(f"\n=== Review of {repo}#{pr_number} @ {head_sha[:7]} ===")
    print(json.dumps(comments, indent=2), flush=True)
