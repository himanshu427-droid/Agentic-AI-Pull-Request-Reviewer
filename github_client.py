import httpx
from github import Auth, GithubIntegration

import config

import requests
import re
from collections import Counter


GITHUB_API = "https://api.github.com"



def installation_token(installation_id: int) -> str:
    integration = GithubIntegration(auth=Auth.AppAuth(config.APP_ID, config.PRIVATE_KEY))
    return integration.get_access_token(installation_id).token


def _get(token: str, repo: str, number: int, accept: str) -> httpx.Response:
    response = httpx.get(
        f"{GITHUB_API}/repos/{repo}/pulls/{number}",
        headers={"Authorization": f"Bearer {token}", "Accept": accept},
        timeout=30,
    )
    response.raise_for_status()
    return response


def head_sha(token: str, repo: str, number: int) -> str:
    return _get(token, repo, number, "application/vnd.github+json").json()["head"]["sha"]


def base_sha(token: str, repo: str, number: int) -> str:
    return _get(token, repo, number, "application/vnd.github+json").json()["base"]["sha"]


def compare_diff(token: str, repo: str, base: str, head: str) -> str:
    response = httpx.get(
        f"https://api.github.com/repos/{repo}/compare/{base}...{head}",
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github.v3.diff"},
        timeout=30,
    )
    response.raise_for_status()
    # with open("temp.txt", "w") as f:
    #     f.write(response.text)

    # print("Response:", response.text)

    return response.text





def get_diff_lines(diff: str):
    """
    Returns:
    {
        "file.py": {
            "LEFT": {old line numbers},
            "RIGHT": {new line numbers}
        }
    }

    LEFT  = old version (deletions and context)
    RIGHT = new version (additions and context)
    """

    files = {}

    old_path = None
    new_path = None
    current_path = None

    old_line = None
    new_line = None

    for line in diff.splitlines():

        # Start of a new file
        if line.startswith("diff --git "):
            old_path = None
            new_path = None
            current_path = None
            old_line = None
            new_line = None
            continue

        # Old file path
        if line.startswith("--- "):
            path = line[4:].split("\t", 1)[0]

            if path == "/dev/null":
                old_path = None
            else:
                old_path = path.removeprefix("a/")

            continue

        # New file path
        if line.startswith("+++ "):
            path = line[4:].split("\t", 1)[0]

            if path == "/dev/null":
                new_path = None
            else:
                new_path = path.removeprefix("b/")

            # Use the new path when it exists.
            # For deleted files, retain the old path.
            current_path = new_path or old_path

            if current_path is not None:
                files.setdefault(
                    current_path,
                    {"LEFT": set(), "RIGHT": set()}
                )

            continue

        # Hunk header
        if line.startswith("@@"):
            match = re.search(
                r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@",
                line
            )

            if match:
                old_line = int(match.group(1))
                new_line = int(match.group(3))

            continue

        # Ignore metadata and lines outside hunks
        if current_path is None or old_line is None:
            continue

        if not line:
            continue

        if line.startswith("\\"):
            continue

        # Added line
        if line.startswith("+"):
            files[current_path]["RIGHT"].add(new_line)
            new_line += 1

        # Deleted line
        elif line.startswith("-"):
            files[current_path]["LEFT"].add(old_line)
            old_line += 1

        # Unchanged context line
        elif line.startswith(" "):
            files[current_path]["LEFT"].add(old_line)
            files[current_path]["RIGHT"].add(new_line)

            old_line += 1
            new_line += 1

    return files

