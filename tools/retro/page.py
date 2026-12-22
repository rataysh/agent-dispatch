"""The review page for the owner: from the agent's JSON, with limits and without secrets."""
import html
import json
import sys

from redact import redact

KINDS = ("hook", "script", "skill", "drop a rule")
MAX_PROBLEMS, MAX_WINS = 7, 3
CSS = """
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--ink:#1a1f2b;--soft:#5b6475;--line:#dfe3ea;--mark:#1f5fd1;--good:#1d7a4a}
@media(prefers-color-scheme:dark){:root{--bg:#12151b;--card:#1b2029;--ink:#e9ecf2;--soft:#9ba5b7;--line:#2e3542;--mark:#82aefc;--good:#6ccb98}}
:root[data-theme=light]{color-scheme:light;--bg:#f6f7f9;--card:#fff;--ink:#1a1f2b;--soft:#5b6475;--line:#dfe3ea;--mark:#1f5fd1;--good:#1d7a4a}
:root[data-theme=dark]{color-scheme:dark;--bg:#12151b;--card:#1b2029;--ink:#e9ecf2;--soft:#9ba5b7;--line:#2e3542;--mark:#82aefc;--good:#6ccb98}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 system-ui,sans-serif}
main{max-width:720px;margin:0 auto;padding:32px 18px 64px}h1{font-size:28px;line-height:1.2;margin:0 0 8px;text-wrap:balance}
h2{font-size:20px;margin:40px 0 12px}h3{font-size:18px;line-height:1.3;margin:0 0 8px}p{margin:0 0 10px}.soft{color:var(--soft);font-size:15px}
article{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin:0 0 14px}
blockquote{margin:0 0 10px;padding:0 0 0 12px;border-left:3px solid var(--line);color:var(--soft);font-size:15px;overflow-wrap:anywhere}
.do{border-top:1px solid var(--line);padding-top:10px;margin:12px 0 0}.do b{color:var(--mark)}.win h3{color:var(--good)}
"""


TEXT = {  # fixed words of the page; the agent gives them in the owner's language as "text" in the JSON
    "title": "Review of chats", "note": "Pick the numbers to fix. Nothing changes without your choice.", "fixes": "Did the earlier fixes help",
    "problems": "What got in the way", "price": "Cost", "offer": "Proposal", "check": "We will check in a week", "wins": "What is worth keeping",
    "keep": "Keep", "cost": "Cost of this review", **{k: k for k in KINDS},
    "about": "Review of agents' chats for a period: what got in the way, what it cost, what to fix and what to keep. The owner picks the numbers."}


def check(data):
    """Mistakes of the review in words; empty — ready to print."""
    bad = []
    problems, wins = data.get("problems") or [], data.get("wins") or []
    if len(problems) > MAX_PROBLEMS:
        bad.append(f"problems: {len(problems)}, the limit is {MAX_PROBLEMS}")
    if len(wins) > MAX_WINS:
        bad.append(f"wins: {len(wins)}, the limit is {MAX_WINS}")
    for i, p in enumerate(problems, 1):
        bad += [f"problem {i}: no field {k}" for k in ("title", "what", "quote", "place", "cost", "kind", "fix", "check") if not p.get(k)]
        if p.get("kind") and p["kind"] not in KINDS:
            bad.append(f"problem {i}: kind is one of: {', '.join(sorted(KINDS))}")
    for i, w in enumerate(wins, 1):
        bad += [f"win {i}: no field {k}" for k in ("title", "what", "place", "keep") if not w.get(k)]
    bad += [f"no field {k}" for k in ("period", "read", "cost") if not data.get(k)]
    if not isinstance(data.get("text", {}), dict) or set(data.get("text", {})) - set(TEXT):
        bad.append(f"text: an object with the keys {', '.join(TEXT)}")
    return bad


def render(data):
    def t(x):
        return html.escape(redact(x))

    say = {k: t(v) for k, v in {**TEXT, **data.get("text", {})}.items()}
    out = [f"<!DOCTYPE html><html lang=\"{t(data.get('lang') or 'en')}\"><head><meta charset=\"utf-8\">",
           "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
           f"<title>{say['title']}</title><meta name=\"claude:search\" content=\"{say['about']}\">",
           f"<style>{CSS}</style></head><body><main>",
           f"<h1>{say['title']}: {t(data['period'])}</h1>",
           f"<p class=\"soft\">{t(data['note']) if data.get('note') else say['note']}</p>"]
    if data.get("fixes"):
        out.append(f"<h2>{say['fixes']}</h2>")
        out += [f"<article><h3>{t(f['what'])}</h3><p>{t(f['verdict'])}</p></article>" for f in data["fixes"]]
    out.append(f"<h2>{say['problems']}</h2>")
    for i, p in enumerate(data.get("problems") or [], 1):
        out.append(f"<article><h3>{i}. {t(p['title'])}</h3><p>{t(p['what'])}</p><blockquote>“{t(p['quote'])}”<br>{t(p['place'])}</blockquote>"
                   f"<p><b>{say['price']}:</b> {t(p['cost'])}</p><p class=\"do\"><b>{say['offer']} — {say[p['kind']]}:</b> {t(p['fix'])}</p>"
                   f"<p class=\"soft\">{say['check']}: {t(p['check'])}</p></article>")
    if data.get("wins"):
        out.append(f"<h2>{say['wins']}</h2>")
        out += [f"<article class=\"win\"><h3>{t(w['title'])}</h3><p>{t(w['what'])}</p><p class=\"soft\">{t(w['place'])}</p>"
                f"<p class=\"do\"><b>{say['keep']}:</b> {t(w['keep'])}</p></article>" for w in data["wins"]]
    out.append(f"<h2>{say['cost']}</h2><p>{t(data['read'])}</p><p>{t(data['cost'])}</p></main></body></html>")
    return "\n".join(out)


def main(source, target):
    with open(source, encoding="utf-8") as fh:
        data = json.load(fh)
    bad = check(data)
    if bad:
        print("The page is not built:\n- " + "\n- ".join(bad), file=sys.stderr)
        return 1
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(render(data))
    print(target)
    return 0
