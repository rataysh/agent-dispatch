"""Hides secrets and personal data in quotes. Hide first, cut later: otherwise half of a key stays."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/dispatch"))
from secret_search import KEYS  # noqa: E402
import speech  # noqa: E402

MASK = "[hidden]"
RULES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY[A-Z ]*-----.*?(?:-----END [A-Z ]*PRIVATE KEY[A-Z ]*-----|\Z)", re.S),
    *KEYS.values(),
    re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}|\bgithub_pat_[0-9A-Za-z_]{20,}"),  # a quote may have cut the key: softer than in the common list
    re.compile(r"\beyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}(?:\.[0-9A-Za-z_\-]*)?"),
    re.compile(r"\b(?:act|rft)\.[0-9A-Za-z!.\-]{20,}"),
    re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{32,}(?![0-9A-Za-z])"),  # a long key or a commit hash: a quote needs neither
]
# an inner address: a private zone, a private IP or a word like internal in the name
INNER = re.compile(r"(?i)(?<![\w.@\-])(?:[a-z][a-z0-9+.\-]*://)?(?:"
                   r"(?:[\w\-]+\.)+(?:internal|intranet|intra|corp|lan|local|home\.arpa)(?![\w.\-]*\w)"
                   r"|(?=[\w.\-]*(?:internal|intranet|corp|vpn))[\w\-]+(?:\.[\w\-]+)*\.(?:[a-z]{2,})(?=[/:\s\"']|$)"
                   r"|(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+)(?::\d+)?(?:/[^\s\"'<>]*)?")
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
