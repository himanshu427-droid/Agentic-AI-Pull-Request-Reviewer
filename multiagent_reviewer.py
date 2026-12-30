import operator
import re
import json
import os
from functools import lru_cache
from typing import Annotated, Literal, TypedDict

from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

import config



# --- 1. Schemas ---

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


class AgentOutput(BaseModel):
    findings: list[Finding] = Field(default_factory=list)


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
    final_findings: Annotated[list[Finding], operator.add]





# --- 2. LLM Helper ---



# @lru_cache(maxsize=1)
# def get_structured_llm():
#     llm = ChatGroq(model=config.GROQ_MODEL, temperature=0, api_key = config.GROQ_API_KEY)
#     return llm.with_structured_output(AgentOutput)


# def _run_reviewer(role_prompt: str, state: ReviewState) -> dict:
#     prompt = ChatPromptTemplate.from_messages([
#         ("system", role_prompt),
#         (
#             "human",
#             "Repository Patterns (if any):\n{repo_patterns}\n\n"
#             "Git Diff:\n```diff\n{diff}\n```",
#         ),
#     ])

#     chain = prompt | get_structured_llm()
#     result: AgentOutput = chain.invoke({
#         "diff": state["diff"],
#         "repo_patterns": state.get("repo_patterns", ""),
#     })

#     print(f'''\n\n---
#         {result}\n\n''')


#     return {"findings": result.findings}




@lru_cache(maxsize=1)
def get_llm():
    return ChatGroq(
        model=config.GROQ_MODEL,
        temperature=0,
        api_key=config.GROQ_API_KEY,
    )



def _run_reviewer(role_prompt: str, state: ReviewState) -> dict:
    try:
        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                role_prompt +
                """
                Return ONLY a valid JSON object.

                Rules:
                - LEFT refers to the old version of the file.
                - RIGHT refers to the new version of the file.
                - For deleted lines, use LEFT and the old line number.
                - For added lines, use RIGHT and the new line number.
                - For unchanged context lines, prefer not to report findings unless
                the changed code directly exposes the issue.
                - Never invent line numbers or file paths.
                - Only report findings that are relevant to the pull request changes.

                Required format:
                {{
                    "findings": [
                        {{
                            "file": "example.py",
                            "line": 10,
                            "side" : "LEFT",
                            "category": "security",
                            "severity": "high",
                            "message": "Explanation and suggested fix"
                        }}
                    ]
                }}

                If no issues exist, return {{"findings": []}}.
                Do not use markdown code fences.
                """
            ),
            (
                "human",
                "Repository Patterns:\n{repo_patterns}\n\n"
                "Git Diff:\n{diff}"
                "Git diff_lines: \n{diff_lines}"
            )
        ])

        chain = prompt | get_llm()

        response = chain.invoke({
            "diff": state["diff"],
            "repo_patterns": state.get("repo_patterns", ""),
            "diff_lines": state.get("diff_lines", "")
        })

        print("AI MESSAGE:", response)
        print("CONTENT:", response.content)

        content = response.content

        if not content:
            raise ValueError("Groq returned an empty response")

        if isinstance(content, list):
            content = "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict)
            )

        # Remove accidental markdown fences
        content = content.strip()

        if content.startswith("```"):
            content = content.split("\n", 1)[1]
            content = content.rsplit("```", 1)[0].strip()

        data = json.loads(content)

        output = AgentOutput.model_validate(data)

        return {"findings": output.findings}
    
    except Exception as e:
        print(f"Reviewer failed: {e}", flush=True)
        raise


# --- 3. Four Specialized Reviewer Agents ---

def static_agent(state: ReviewState) -> dict:
    system_prompt = (
        "You are a Static Analysis code reviewer. Focus strictly on code smells, "
        "code duplication, cyclomatic/cognitive complexity, dead code, and overly long functions. "
        "Ignore security, architecture, and formatting/naming issues. "
        "Only report issues introduced or modified in the diff."
    )
    return _run_reviewer(system_prompt, state)


def security_agent(state: ReviewState) -> dict:
    system_prompt = (
        "You are an Application Security code reviewer aligned with the OWASP Top 10. "
        "Focus strictly on injection flaws (SQL, command, XSS, SSRF), hardcoded secrets/credentials, "
        "unsafe deserialization, broken access control, and insecure cryptography. "
        "Only report issues introduced or modified in the diff."
    )
    return _run_reviewer(system_prompt, state)


def architecture_agent(state: ReviewState) -> dict:
    system_prompt = (
        "You are a Software Architecture reviewer. Focus strictly on design patterns, "
        "tight coupling, low cohesion, SOLID principle violations, and layering/boundary violations "
        "(e.g., DB queries inside HTTP handlers or circular dependencies). "
        "Only report issues introduced or modified in the diff."
    )
    return _run_reviewer(system_prompt, state)


def style_agent(state: ReviewState) -> dict:
    system_prompt = (
        "You are a Code Style & Maintainability reviewer. Focus strictly on variable/function naming clarity, "
        "readability, missing or misleading type hints/docstrings, and import hygiene (unused, wildcard, or unsorted imports). "
        "Only report issues introduced or modified in the diff."
    )
    return _run_reviewer(system_prompt, state)


# --- 4. Fan-out & Merge Nodes ---

def fanout_node(state: ReviewState) -> dict:
    # Pass-through node used as the branching point for Send()
    return {}


def dispatch_reviewers(state: ReviewState) -> list[Send]:
    agents = ["static", "security", "architecture", "style"]
    return [Send(agent, state) for agent in agents]


def merge_findings(state: ReviewState) -> dict:
    deduped: dict[tuple[str, int, str], Finding] = {}

    for finding in state.get("findings", []):
        key = (
            finding.file.strip(),
            finding.line,
            finding.category.strip().lower(),
        )
        existing = deduped.get(key)
        if existing is None or SEVERITY_RANK[finding.severity] > SEVERITY_RANK[existing.severity]:
            deduped[key] = finding

    sorted_findings = sorted(
        deduped.values(),
        key=lambda f: SEVERITY_RANK[f.severity],
        reverse=True,
    )

    return {"final_findings": sorted_findings}


# --- 5. Build & Compile Graph ---

workflow = StateGraph(ReviewState)

workflow.add_node("fanout", fanout_node)
workflow.add_node("static", static_agent)
workflow.add_node("security", security_agent)
workflow.add_node("architecture", architecture_agent)
workflow.add_node("style", style_agent)
workflow.add_node("merge_findings", merge_findings)


workflow.add_edge(START, "fanout")
workflow.add_conditional_edges(
    "fanout",
    dispatch_reviewers,
    ["static", "security", "architecture", "style"],
)

for agent_name in ("static", "security", "architecture", "style"):
    workflow.add_edge(agent_name, "merge_findings")

workflow.add_edge("merge_findings", END)

review_graph = workflow.compile()

