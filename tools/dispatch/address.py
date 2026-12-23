"""Is there a password or a token in the address of a git server, and the same text without it."""
from __future__ import annotations

import json
import re

ADDRESS = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://([^\s/?#'\"]*)([^\s'\"]*)")


SECRET_PART = re.compile(r"(?i)token|key|secret|pass|auth|sig|credential")


def keyed(url: str) -> bool:
    """The address carries a password or a token. A bare name before @ counts too, except over ssh: a token is often written there."""
    for scheme, host, rest in ADDRESS.findall(url):
        name, at, server = host.rpartition("@")
        if not re.fullmatch(r"(\[[^\]]*\]|[^:\[\]]*)(:\d*)?", server):  # user:pa/ss@host: what looks like a port is a password
            return True
        if ":" in name if "ssh" in scheme.lower() else at or "?" in rest:
            return True
    return False


def hide(text: str) -> str:
    """The same text for a person or a log: what an address has before @ is not shown, after ? — only a link without anything like a key."""
    def bare(m: re.Match) -> str:
        path, _, query = m[3].partition("?")
        if not keyed(f"{m[1]}://{m[2]}{path}"):
            return m[0] if not SECRET_PART.search(query) else f"{m[1]}://{m[2]}{path}?***"
        if "@" not in m[2] and ":" in m[2]:  # a slash or a quote inside the password: where the server begins is not clear
            return f"{m[1]}://***"
        return f"{m[1]}://***@{m[2].rpartition('@')[2]}{path}"
    return ADDRESS.sub(bare, text)


def refusal(url: str) -> str:
    """Why this address is not written down; '' — it may be."""
    if not keyed(url):
        return ""
    return (f"the address {hide(url)} holds a password, a token or a user name, and it would be copied into records and history. Take it out: "
            "`git remote set-url origin <the address without it>`, and let git keep the key (`git config --global credential.helper osxkeychain`, "
            "or ssh). A key that has already been written into a file is better replaced")


def refusal_of_list(text: str) -> str:
    """The same for repos.json before it is copied anywhere. What else is wrong with the list, repos.parse says."""
    try:
        urls = [row["url"] for row in json.loads(text).get("repos", {}).values() if isinstance(row.get("url"), str)]
    except (ValueError, AttributeError, KeyError, TypeError):
        urls = [m[0] for m in ADDRESS.finditer(text)]
    return next((why for url in urls if (why := refusal(url))), "")
