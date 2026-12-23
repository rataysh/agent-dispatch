"""What a secret looks like, one list for all: secret-guard (writing a file), git-guard and `dispatch merge` (commits), worktree-gc (rescued files), retro (quotes)."""
import re
import sys
from pathlib import Path

ALLOW = Path(__file__).resolve().parents[2] / ".claude/hooks/secret-guard.allow"

KEYS = {kind: re.compile(pattern) for kind, pattern in {
    "AWS key": r"(?<!\w)(?:AKIA|ASIA)[A-Z0-9]{16}(?!\w)",
    "Google key": r"(?<!\w)AIza[\w-]{35}(?!\w)",
    "GitHub token": r"(?<!\w)(?:gh[opusr]_[A-Za-z0-9]{36,}|github_pat_\w{36,})",
    "OpenAI or Anthropic key": r"(?<!\w)sk-[\w-]{20,}",
    "Slack token": r"(?<!\w)(?:xox[abprs]|xapp)-[A-Za-z0-9-]{10,}",
    "Stripe key": r"(?<!\w)[rs]k_live_[A-Za-z0-9]{16,}",
    "GitLab token": r"(?<!\w)glpat-[\w-]{20,}",
    "npm token": r"(?<!\w)npm_[A-Za-z0-9]{36}(?!\w)",
    "PyPI token": r"(?<!\w)pypi-[\w-]{50,}",
    "SendGrid key": r"(?<!\w)SG\.[\w-]{22}\.[\w-]{43}(?!\w)",
    "Hugging Face token": r"(?<!\w)hf_[A-Za-z0-9]{30,}",
    "Telegram bot token": r"(?<!\w)\d{8,10}:AA[\w-]{33}(?!\w)",
    "private key": r"-----BEGIN (?:(?:RSA|EC|DSA|OPENSSH|ENCRYPTED|PGP) )?PRIVATE KEY(?: BLOCK)?-----",
    "JWT token": r"(?<!\w)eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}",
}.items()}

# Files that are secrets by name; .env.example is not one.
KEY_FILES = re.compile(r"(?:^|/)(?:\.env(?:\.(?!(?:example|sample|template)$)[^/]*)?|\.dev\.vars|id_(?:rsa|dsa|ecdsa|ed25519)|credentials\.json"
                       r"|[^/]+\.(?:keystore|jks|pem|key|p12|pfx))$")

NAME = r"(?:pass(?:word|wd|phrase)|secret|(?:api|private|secret[_-]?access)[_-]?key|(?:access|auth)[_-]?token|client[_-]?secret|keystore[_-]?pass)"
VALUE = r"(?P<value>[^\s\"'<>$*{}]{8,})"
PLAIN = re.compile(rf"(?<!\w){NAME}\s*[:=]\s*[\"']?{VALUE}", re.I)
NAMED = re.compile(rf"{NAME}[\"']?(?:\s*:\s*[A-Za-z_][\w.\[\]| ]*?(?==))?\s*(?::=|=>|[:=])\s*[\"'`]?{VALUE}", re.I)
IN_URL = re.compile(r"\w://[^\s/:@\"']+:(?P<value>[^\s/@\"'<>$*{}]{8,})@(?!localhost|127\.)")

MIXED = re.compile(r"\d|[^\w\s.,;:/()\[\]|-]")
STAND_IN = re.compile(r"x{6,}|(?:your[-_]|changeme|example|placeholder|todo)[a-z_.-]*\d{0,4}[,;)]*", re.I)
FROM_CODE = re.compile(r"(?:process\.env|import\.meta\.env|os\.environ|os\.getenv|Deno\.env|System\.getenv)\b|[A-Za-z_.]+\([^\"'`]*\)+[;,]?\s*$")

LITERAL = r"[\"'`](?P<value>[^\s\"'`<>$*{}]{8,})[\"'`]"
OR_ELSE = r"(?:\|\||\?\??|\?[^,;:]*:|\bor\b|\belse\b)"
SPARE = re.compile(rf"[\w.]+\(\s*[\"'][^\"']*[\"']\s*,\s*(?:default\s*=\s*)?{LITERAL}|(?:[^,;()]|\([^()]*\))*?{OR_ELSE}\s*{LITERAL.replace('value', 'other')}")


def allowed() -> list[re.Pattern]:
    try:
        return patterns(ALLOW.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def patterns(text: str) -> list[re.Pattern]:
    out = []
    for line in filter(None, map(str.strip, text.splitlines())):
        if line.startswith("#"):
            continue
        try:
            out.append(re.compile(line))
        except re.error as e:
            print(f"[secret-guard] {ALLOW.name}: \"{line}\" is skipped — {e}", file=sys.stderr)
    return out


def stands_in(value: str) -> bool:
    return bool(STAND_IN.fullmatch(value))


def spare(code: str) -> str:
    """The value written next to the reading: os.getenv("X", "…"), process.env.X || "…"; the next field of the line is not it."""
    m = SPARE.match(code)
    return (m["value"] or m["other"]) if m else ""


def in_line(line: str):
    """(kind, value) — at most one of a kind."""
    for kind, pattern in KEYS.items():
        if m := pattern.search(line):
            yield kind, m.group()
    for pattern in (PLAIN, NAMED, IN_URL):
        for m in pattern.finditer(line):
            value = m["value"]
            quoted = line[m.start("value") - 1] in "\"'`"
            if not quoted and (code := FROM_CODE.match(line, m.start("value"))):
                value = spare(line[code.start():])
            if not value or stands_in(value):
                continue
            if pattern is NAMED and not MIXED.search(value):
                continue  # "password": "Passwort", db_password=self.password — words and names
            yield "password or key", value
            return


def finds(text: str, allow: list[re.Pattern]) -> list[str]:
    return [f"line {n}: {kind} ({value[:4]}…)" for n, line in enumerate(text.splitlines(), 1)
            if not any(a.search(line) for a in allow) for kind, value in in_line(line)]
