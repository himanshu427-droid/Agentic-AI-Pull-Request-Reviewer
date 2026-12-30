import config
import json

import os
import getpass
import requests

from langchain_groq import ChatGroq

from typing import Annotated, List, Literal
import operator
from pydantic import BaseModel, Field

from typing import TypedDict
from langgraph.graph import StateGraph, START, END


import github_client

from multiagent_reviewer import review_graph


# @lru_cache
# llm = ChatGroq(model=config.GROQ_MODEL, temperature=0.2, api_key = config.GROQ_API_KEY)

Severity = Literal["low", "medium", "high"]
SEVERITY_RANK: dict[Severity, int] = {
    "high": 3,
    "medium": 2,
    "low": 1
}


class Finding(BaseModel):
    file: str = Field(description="Relative file path from the diff.")
    line: int = Field(description="Line number in the new file where the issue occurs.")
    side: Literal["LEFT", "RIGHT"]
    category: str = Field(
        description="Short normalized issue tag, e.g., 'sql-injection', 'high-complexity', 'naming'."
    )
    severity: Severity = Field(description="Severity level of the finding.")
    message: str = Field(description="Clear explanation and actionable fix.")



class ReviewState(TypedDict):
    installation_id: int 
    repo: str
    pr_number: int
    head_sha: str
    base_sha: str
    diff: str
    diff_lines: dict
    repo_patterns: str
    findings: Annotated[list[Finding], operator.add]





def fetch_diff(state: ReviewState) -> dict:
    token = github_client.installation_token(state["installation_id"])
    if github_client.head_sha(token, state["repo"], state["pr_number"]) != state["head_sha"]:
        print(f"Skipping {repo}#{pr_number}: newer commits exist", flush=True)
        state["diff"] = 'NA'
        return
    
    state["base_sha"] = github_client.base_sha(token,  state["repo"], state["pr_number"])

    raw_diff = github_client.compare_diff(token, state["repo"], state["base_sha"], state["head_sha"])

    return { "diff" : raw_diff,
             "diff_lines": github_client.get_diff_lines(raw_diff)
        }



def fetch_repo_pattern(state: ReviewState) -> dict:
    # Fetch CONTRIBUTING.md, linter configs, or style rules
    return {"repo_patterns" : ""  }  #TO-DO


def review_diff(state: ReviewState) -> dict:
    result = review_graph.invoke(state)
    return {"findings": result["final_findings"]}



def validate_findings(findings, diff_lines):
    valid_findings = []
    skipped_findings = []

    for finding in findings:
        file = finding.file.removeprefix("a/").removeprefix("b/")
        side = finding.side

        if file not in diff_lines:
            skipped_findings.append(
                (finding, "File not found in diff")
            )
            continue

        if finding.line not in diff_lines[file][side]:
            skipped_findings.append(
                (finding, "Line/side not present in diff")
            )
            continue

        valid_findings.append(
            finding.model_copy(update={"file": file})
        )

    return valid_findings, skipped_findings



def create_pr_review(state: ReviewState):
    token = github_client.installation_token(state["installation_id"])
    repo, pr_number = state["repo"], state["pr_number"]

    valid_findings, skipped = validate_findings(
        state["findings"], state["diff_lines"]
    )

    comments = []

    for finding in valid_findings:
        comments.append({
            "path": finding.file,
            "line": finding.line,
            "side": finding.side,
            "body": (
                f"**{finding.severity.upper()}** · "
                f"{finding.category}\n\n"
                f"{finding.message}"
            )
        })

    severity_counts = {
        severity: sum(
            f.severity == severity for f in state["findings"]
        )
        for severity in ("high", "medium", "low")
    }

    summary = f"""
        ## PullAI Review

        Found **{len(state["findings"])} issues**.

        | Severity | Count |
        |---|---:|
        | High | {severity_counts["high"]} |
        | Medium | {severity_counts["medium"]} |
        | Low | {severity_counts["low"]} |

        - Inline comments posted: {len(comments)}
        - Findings skipped: {len(skipped)}
        """

    if skipped:
        summary += "\n### Findings without valid inline locations\n"
        for finding, reason in skipped:
            summary += (
                f"- `{finding.file}:{finding.line}` "
                f"({finding.side}): {reason}\n"
            )

    url = (
        f"https://api.github.com/repos/{repo}/pulls/{pr_number}/reviews"
    )

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    payload = {
        "commit_id": state["head_sha"],
        "body": summary,
        "event": "COMMENT",
        "comments": comments
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload
    )

    if not response.ok:
        raise Exception(
            f"GitHub review failed: "
            f"{response.status_code} {response.text}"
        )

    return response.json()



def run_review(installation_id: int, repo: str, pr_number: int, head_sha: str) -> None:

    builder = StateGraph(ReviewState)
    builder.add_node("fetch_diff", fetch_diff)
    builder.add_node("fetch_repo_pattern", fetch_repo_pattern)
    builder.add_node("review_diff", review_diff)

    # Parallel execution of the two fetch steps
    builder.add_edge(START, "fetch_diff")
    builder.add_edge(START, "fetch_repo_pattern")


    # Fan-in to the LLM review step
    builder.add_edge("fetch_diff", "review_diff")
    builder.add_edge("fetch_repo_pattern", "review_diff")

    builder.add_edge("review_diff", END)

    graph = builder.compile()

    init_state = {
        "installation_id": installation_id,
        "repo": repo,
        "pr_number": pr_number,
        "head_sha": head_sha
    }

    res = graph.invoke(init_state)

    print(f"\n=== Review of {repo}#{pr_number} @ {head_sha[:7]} ===")
    print(res["findings"])

    response = create_pr_review(res)

    print("Post repsonse: ", response)


    # return res["findings"]

