import config
import json

import os
import getpass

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
    repo_patterns: str
    findings: Annotated[list[Finding], operator.add]





def fetch_diff(state: ReviewState) -> dict:
    token = github_client.installation_token(state["installation_id"])
    if github_client.head_sha(token, state["repo"], state["pr_number"]) != state["head_sha"]:
        print(f"Skipping {repo}#{pr_number}: newer commits exist", flush=True)
        state["diff"] = 'NA'
        return
    
    state["base_sha"] = github_client.base_sha(token,  state["repo"], state["pr_number"])

    return { "diff" : github_client.compare_diff(token, state["repo"], state["base_sha"], state["head_sha"])}



def fetch_repo_pattern(state: ReviewState) -> dict:
    # Fetch CONTRIBUTING.md, linter configs, or style rules
    return {"repo_patterns" : ""  }  #TO-DO


def review_diff(state: ReviewState) -> dict:
    # result = review_graph.invoke(state)
    # return {"findings": result["findings"]}

    return {"findings": ""}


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
    # print(res["findings"])

    # return res["findings"]

