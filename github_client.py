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


