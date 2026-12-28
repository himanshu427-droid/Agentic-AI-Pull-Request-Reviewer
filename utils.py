import re
import os
from dotenv import load_dotenv
import hmac 
import hashlib


load_dotenv()

WEBHOOK_SECRET = os.environ["GITHUB_WEBHOOK_SECRET"]


def valid_signature(body: bytes, header: str | None) -> bool:
    if not header:
        return False
    expected = "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def number_lines(diff: str) -> str:
    """Prefix new-file line numbers so the model doesn't have to count them."""
    out, line_no, in_hunk = [], 0, False
    for line in diff.split("\n"):
        hunk = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
        if hunk:
            line_no, in_hunk = int(hunk.group(1)), True
        elif line.startswith("diff --git"):
            in_hunk = False
        elif in_hunk and line.startswith(("+", " ")):
            line = f"{line_no:>5} {line}"
            line_no += 1
        out.append(line)
    return "\n".join(out)


