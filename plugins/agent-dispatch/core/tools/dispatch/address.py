"""Is there a password or a token in the address of a git server, and the same text without it."""
from __future__ import annotations

import json
import re

ADDRESS = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://([^\s/?#'\"]*)([^\s?#'\"]*)([?#]\S*)?")
PARAMETER = re.compile(r";|[^/;]*=")  # https://server.example/x;name=value: parameters may stand in the path too
CLOSING = re.compile(r"['\")\]:;,.]*$")
# The only parameters that are shown: a server's link that opens a pull request for the branch just sent
OPENS = re.compile(r"/(?:merge_requests|pull-requests|pulls?)/(?:new|create)")
BRANCH = re.compile(r"\?(?:(?:merge_request(?:\[|%5B)(?:source|target)_branch(?:\]|%5D)|source|dest|expand)=[^&=#;]*(?:&|$))+", re.I)


def keyed(url: str) -> bool:
    """The address carries a password or a token. A bare name before @ counts too, except over ssh: a token is often written there.
    Any parameter counts, whatever its name: only the server knows which of them is a key."""
    for scheme, host, path, more in ADDRESS.findall(url):
        name, at, server = host.rpartition("@")
        if not re.fullmatch(r"(\[[^\]]*\]|[^:\[\]]*)(:\d*)?", server):  # user:pa/ss@host: what looks like a port is a password
            return True
        if ":" in name if "ssh" in scheme.lower() else at:
            return True
        if "?" in more or scheme.lower() != "file" and (more or PARAMETER.search(path)):
            return True
    return False


def hide(text: str) -> str:
    """The same text for a person or a log: what an address has before @ and its parameters are not shown."""
    def bare(m: re.Match) -> str:
        path, more = m[3], m[4] or ""
        if OPENS.search(path) and "@" not in m[2] and BRANCH.fullmatch(CLOSING.sub("", more)):
            return m[0]
        if cut := m[1].lower() != "file" and PARAMETER.search(path):
            path, more = path[:cut.start()], path[cut.start():] + more
        shown = path + (f"{more[0] if more[0] in '?#;' else ''}***{CLOSING.search(more)[0]}" if more else "")
        if not keyed(f"{m[1]}://{m[2]}{path}"):
            return f"{m[1]}://{m[2]}{shown}"
        if "@" not in m[2] and ":" in m[2]:  # a slash or a quote inside the password: where the server begins is not clear
            return f"{m[1]}://***"
        return f"{m[1]}://***@{m[2].rpartition('@')[2]}{shown}"
    return ADDRESS.sub(bare, text)


def refusal(url: str) -> str:
    """Why this address is not written down; '' — it may be. The address itself is not in the text, not even in part."""
    if not keyed(url):
        return ""
    return ("the address of its server (origin) holds a password, a token, a user name or parameters; it is not shown here, and it would be copied into records and "
            "history. Take them out: `git remote set-url origin <the address without them>`, and let git keep the key (`git config --global credential.helper "
            "osxkeychain`, or ssh). A key that has already been written into a file is better replaced")


def refusal_of_list(text: str) -> str:
    """The same for repos.json before it is copied anywhere. What else is wrong with the list, repos.parse says."""
    try:
        urls = {name: row["url"] for name, row in json.loads(text).get("repos", {}).items() if isinstance(row.get("url"), str)}
    except (ValueError, AttributeError, KeyError, TypeError):
        urls = {"": text}
    return next((f"{name}: {why}" if name else why for name, url in urls.items() if (why := refusal(url))), "")
