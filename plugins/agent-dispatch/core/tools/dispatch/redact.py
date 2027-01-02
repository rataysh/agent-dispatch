"""Hides secrets and personal data in quotes (retro) and on the screens of agents (`dispatch screen`, events). Hide first, cut later: otherwise half of a key stays."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from secret_search import KEYS  # noqa: E402
import speech  # noqa: E402

MASK = "[hidden]"
FRAME = " \t│┃╭╮╰╯"
EDGE = 40  # a screen narrower than this breaks every line: nothing is guessed there
RULES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY[A-Z ]*-----.*?(?:-----END [A-Z ]*PRIVATE KEY[A-Z ]*-----|\Z)", re.S),
    *KEYS.values(),
    re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}|\bgithub_pat_[0-9A-Za-z_]{20,}"),  # a quote may have cut the key: softer than in the common list
    re.compile(r"\beyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}(?:\.[0-9A-Za-z_\-]*)?"),
    re.compile(r"\b(?:act|rft)\.[0-9A-Za-z!.\-]{20,}"),
    re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{32,}(?![0-9A-Za-z])"),  # a long key or a commit hash: a quote needs neither
]
# an inner address: a private zone, a private IP or a word like internal in the name
INNER = re.compile(r"(?i)(?<![\w.@\-])(?:[a-z][a-z0-9+.\-]*://)?(?:[\w.\-]+@)?(?:"
                   r"(?:[\w\-]+\.)+(?:internal|intranet|intra|corp|lan|local|home\.arpa|ts\.net)(?![\w.\-]*\w)"
                   r"|(?=[\w.\-]*(?:internal|intranet|corp|vpn))[\w\-]+(?:\.[\w\-]+)*\.(?:[a-z]{2,})(?=[/:\s\"']|$)"
                   r"|fd7a:115c:a1e0:[0-9a-f:]+"  # Tailscale gives every computer this one, 100.64–100.127 and a name in ts.net
                   r"|(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d+\.\d+)(?::\d+)?(?:/[^\s\"'<>]*)?")
BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[0-9A-Za-z_\-.=+/]{12,}")
# the name of a secret field and its value: token=…, "client_secret": "…", X-Amz-Signature=…; --password … after a space
SECRET_NAME = (r"(?:secret|token|api[_-]?key|access[_-]?key|private[_-]?key|signature|credential|" + speech.local().any("secret_name") + r")"
               r"(?:[_-]?(?:id|key|value))?")
NAMED = re.compile(r"(?i)([\w\-]*" + SECRET_NAME + r"[\"']?\s*[:=]\s*[\"']?)([^\s\"'&,;<>(){}$\[]{8,})")
FLAG = re.compile(r"(?i)(--[\w\-]*" + SECRET_NAME + r"\s+[\"']?)([^\s\"'$\-][^\s\"'$]{5,})")
EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w+])\+\d[\d\s()\-]{8,16}\d(?!\w)|(?<![\w+.\-/:])[78][ \-]?\(?\d{3}\)?[ \-]?\d{3}[ \-]?\d{2}[ \-]?\d{2}(?![\w.\-/])"
                   r"|(?<![\w+.\-/:])0\d{2,4}[ \-/]\d{6,8}(?![\w.\-/])")
BLOB = re.compile(r"(?<![\w/.\-])(?=[0-9A-Za-z_+=\-]*[a-z])(?=[0-9A-Za-z_+=\-]*[A-Z])(?=[0-9A-Za-z_+=\-]*\d)[0-9A-Za-z_+=\-]{36,}(?![\w/])")
HOME = re.compile(r"/(?:Users|home)/[^/\s\"']+")


def redact(text):
    text = str(text or "")
    for rx in RULES:
        text = rx.sub(MASK, text)
    text = BEARER.sub(lambda m: m.group(1) + " " + MASK, text)
    text = NAMED.sub(lambda m: m.group(1) + MASK, text)
    text = FLAG.sub(lambda m: m.group(1) + MASK, text)
    text = EMAIL.sub("[email]", text)
    text = INNER.sub("[inner address]", text)
    text = PHONE.sub("[phone]", text)
    text = BLOB.sub(MASK, text)
    return HOME.sub("~", text)


def quote(text, limit=200):
    """One line not longer than limit, already without secrets."""
    text = " ".join(redact(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def screen(lines: list[str]) -> list[str]:
    """The lines of a terminal without secrets. A key or an address that the edge has cut is put together first: neither half looks like one."""
    lines = [re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", x) for x in lines]
    width = max((len(x.rstrip(FRAME)) for x in lines), default=0)
    for at in range(len(lines)):
        words = lines[at].strip(FRAME).split()
        pieces, last = [(at, words[-1])] if words else [], at
        while pieces and width >= EDGE and len(lines[last].rstrip(FRAME)) >= width - 2 and last + 1 < len(lines):
            last += 1
            words = lines[last].strip(FRAME).split()
            if not words:
                break
            pieces.append((last, words[0]))
            if len(words) > 1:
                break
        if len(pieces) > 1 and any(mark in redact("".join(word for _, word in pieces)) for mark in (MASK, "[email]", "[inner address]")):
            for no, word in pieces:
                head, _, tail = lines[no].rpartition(word) if no == at else lines[no].partition(word)
                lines[no] = head + MASK + tail
    return redact("\n".join(lines)).split("\n")
