#!/usr/bin/env python3
"""Loads public pages for a researcher: robots.txt first, an honest signature, a pause between requests to one site.

    fetch.py [--text] [--fresh] <address>…         load; one line per address: result · address → saved file
    fetch.py --found "<what is there>" <address>…  load nothing, only write the address down

Every address goes with its date and result to the list of sources of the task: $UML_STATE/reports/$UML_RUN-sources.md. Results:
ok · forbidden (robots.txt closes the address, it was not requested) · refused (the site answered 401, 403, 429…) · no connection (no network, no
such host, a certificate that is not trusted: says nothing about permission) · not found · site error · later (the site asks for a long pause) ·
bad address. Nothing is repeated by itself, and a refusal is remembered: the same address is not asked again, --fresh included.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
import urllib.request
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dispatch"))
from addresses import Bad, is_local, normal  # noqa: E402
from page_text import text_of, title_of  # noqa: E402
from robots import Rules  # noqa: E402
import workshop  # noqa: E402

SIGNATURE = "page-reader/1.0 (automated; obeys robots.txt)"  # nothing about the person or the project
NAMES = ("page-reader", "claude-user")  # rules for us, and for whoever a page is loaded for: a site that closed itself to Claude is closed
PAUSE, LONGEST_WAIT, TIMEOUT = 2.0, 60, 30  # seconds
CACHE, STOPPED, KEPT = 3600, 600, 2 * 86400  # seconds: a page and rules; a site after 429; files on the disk
MOST_BYTES, MOST_HOPS = 20_000_000, 5
CERTIFICATES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")
REFUSALS = (401, 402, 403, 407, 429, 451)
KINDS = {"text/html": "html", "application/xhtml+xml": "html", "application/pdf": "pdf", "application/json": "json", "text/plain": "txt", "text/csv": "csv"}


class Stop(Exception):
    """The load ends here: (result, why)."""


class AsItIs(urllib.request.HTTPErrorProcessor):
    """Any answer is an answer: a redirect is followed by us, after its own robots.txt."""

    def http_response(self, request, response):
        return response

    https_response = http_response


def trust() -> ssl.SSLContext:
    """Python from python.org comes without certificates: those of the system are added."""
    context = ssl.create_default_context()
    if not os.environ.get("SSL_CERT_FILE") and (found := next(filter(os.path.isfile, CERTIFICATES), None)):
        context.load_verify_locations(found)
    return context


def unpacked(body: bytes, how: str) -> bytes:
    if how.lower() not in ("gzip", "x-gzip", "deflate"):
        return body
    try:
        return zlib.decompressobj(47).decompress(body, MOST_BYTES)  # 47: gzip or zlib, by its first bytes
    except zlib.error:
        return body


class Loader:
    def __init__(self, folder: Path, pause: float = PAUSE, local_pause: float = 0, now=time.time, sleep=time.sleep):
        self.folder, self.pause, self.local_pause, self.now, self.sleep = folder, pause, local_pause, now, sleep
        folder.mkdir(parents=True, exist_ok=True)
        self.opener = urllib.request.build_opener(AsItIs, urllib.request.HTTPSHandler(context=trust()))
        for old in folder.iterdir():
            try:
                if old.stat().st_mtime < time.time() - KEPT:
                    old.unlink()
            except FileNotFoundError:  # another agent cleans at the same moment
                pass

    def file(self, kind: str, key: str, ending: str = "json") -> Path:
        return self.folder / f"{kind}-{hashlib.sha256(key.encode()).hexdigest()[:20]}.{ending}"

    def remembered(self, path: Path) -> dict | None:
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            return found if 0 <= self.now() - found["at"] < CACHE else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def remember(self, path: Path, data: dict) -> dict:
        draft = path.with_suffix(f".{os.getpid()}")
        draft.write_text(json.dumps({**data, "at": self.now()}, ensure_ascii=False), encoding="utf-8")
        draft.replace(path)
        return data

    @contextmanager
    def turn(self, url: str, delay: float):
        """One request to a site at a time, for all agents of this computer, with a pause after the last one."""
        host = urlsplit(url).hostname
        pause = max(self.local_pause if is_local(host) else self.pause, delay)
        with open(self.file("site", urlsplit(url).netloc, "lock"), "a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            try:
                site = json.loads(f.read() or "{}")
            except ValueError:
                site = {}
            now = self.now()
            if site.get("closed", 0) > now:
                raise Stop("refused", f"{host} asked to stop (429); not before {dt.datetime.fromtimestamp(site['closed']):%H:%M}")
            if (wait := min(site.get("last", 0) + pause - now, pause)) > LONGEST_WAIT:
                raise Stop("later", f"{host} asks for {pause:.0f} s between requests; repeat in {wait:.0f} s")
            if wait > 0:
                self.sleep(wait)
            try:
                yield site
            finally:
                site["last"] = self.now()
                f.truncate(0)
                f.write(json.dumps(site))

    def request(self, url: str, delay: float = 0) -> dict:
        """One request, never repeated. No answer — Stop("no connection")."""
        with self.turn(url, delay) as site:
            try:
                with self.opener.open(urllib.request.Request(url, headers={"User-Agent": SIGNATURE, "Accept": "*/*"}), timeout=TIMEOUT) as r:
                    body = r.read(MOST_BYTES + 1)
                    if r.length and len(body) <= MOST_BYTES:
                        raise Stop("no connection", "the answer broke off")
                    head = r.headers
                    status = r.status
            except (OSError, http.client.HTTPException) as e:  # URLError, a timeout and ssl errors are OSError
                why = e.reason if isinstance(e, URLError) else e
                if isinstance(why, ssl.SSLCertVerificationError):
                    raise Stop("no connection", f"the certificate is not trusted: {why.verify_message}") from e
                raise Stop("no connection", f"{type(why).__name__}: {why}") from e
            if status == 429:
                after = head.get("Retry-After", "")
                site["closed"] = self.now() + min(max(int(after) if after.isdecimal() else 0, STOPPED), 86400)
        return {"status": status, "location": head.get("Location"), "type": head.get_content_type(), "charset": head.get_content_charset(),
                "cut": len(body) > MOST_BYTES, "body": unpacked(body[:MOST_BYTES], head.get("Content-Encoding", ""))}

    def next_hop(self, url: str, answer: dict) -> str | None:
        """Where a redirect leads; from the outside never into this computer's own network."""
        if answer["status"] not in (301, 302, 303, 307, 308) or not answer["location"]:
            return None
        try:
            to = normal(urljoin(url, answer["location"]))
        except ValueError as e:
            raise Stop("site error", f"a redirect to a wrong address: {e}") from e
        if is_local(urlsplit(to).hostname) and not is_local(urlsplit(url).hostname):
            raise Stop("site error", "the page redirects to a local address")
        return to

    def rules(self, url: str) -> Rules:
        """The site's robots.txt. No answer is not a ban, and it is not a permission either: the page is not requested."""
        root = urljoin(url, "/robots.txt")
        kept = self.file("robots", root)
        if not (known := self.remembered(kept)):
            at = root
            for _ in range(MOST_HOPS + 1):
                try:
                    answer = self.request(at)
                    to = self.next_hop(at, answer)
                except Stop as e:
                    raise Stop(e.args[0], f"robots.txt was not read: {e.args[1]}") from e
                if not to:
                    break
                at = to
            status = answer["status"]
            known = {"status": status, "text": answer["body"][:1_000_000].decode("utf-8", "replace") if 200 <= status < 300 else ""}
            if status < 500:
                self.remember(kept, known)
        if known["status"] in REFUSALS:
            raise Stop("refused", f"robots.txt itself: {known['status']}")
        if known["status"] >= 500:
            raise Stop("site error", f"robots.txt was not read: {known['status']}")
        return Rules(known["text"])

    def load(self, url: str, fresh: bool = False) -> dict:
        """{result, why, url, final, status, file, title…}; a kept one has cached: True."""
        try:
            url = normal(url)
        except Bad as e:
            return {"result": "bad address", "why": str(e), "url": url}
        kept = self.file("record", url)  # not "page": a page of JSON has that name itself
        known = self.remembered(kept)
        if known and (known["result"] == "refused" or not fresh) and (not known.get("file") or Path(known["file"]).is_file()):
            return {**known, "cached": True}
        at = url
        try:
            for _ in range(MOST_HOPS + 1):
                rules = self.rules(at)
                if rule := rules.forbids(at, NAMES):
                    raise Stop("forbidden", f"robots.txt of {urlsplit(at).netloc}: {rule}")
                answer = self.request(at, rules.delay(NAMES))
                if not (to := self.next_hop(at, answer)):
                    break
                at = to
            else:
                raise Stop("site error", "too many redirects")
        except Stop as e:
            return {"result": e.args[0], "why": e.args[1], "url": url, "final": at}  # not kept: rules and a stopped site are remembered themselves
        status = answer["status"]
        out = {"url": url, "final": at, "status": status, "why": str(status)}
        if not 200 <= status < 300:
            out["result"] = "refused" if status in REFUSALS else "not found" if 400 <= status < 500 else "site error"
            return self.remember(kept, out) if status < 500 else out
        saved = self.file("page", url, KINDS.get(answer["type"], "bin"))
        saved.write_bytes(answer["body"])
        if answer["cut"]:
            out["why"] += f", only the first {MOST_BYTES // 1_000_000} MB"
        return self.remember(kept, {**out, "result": "ok", "file": str(saved), "type": answer["type"], "charset": answer["charset"],
                                    "title": title_of(answer["body"], answer["charset"]) if saved.suffix == ".html" else ""})


def sources(env) -> Path | None:
    return workshop.state_dir(env) / "reports" / f"{env['UML_RUN']}-sources.md" if env.get("UML_RUN") else None


def write_down(path: Path | None, page: dict) -> None:
    """At once, not at the end of the work: a conversation is compacted, a file is not. A page from the cache is written once."""
    if not path:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else "# Sources: when · result · address\n\n"
    if page.get("cached") and re.search(rf" · {re.escape(page['url'])}(?= → | — |$)", text, re.M):
        return
    with path.open("a", encoding="utf-8") as f:
        f.write(("" if path.stat().st_size else text) + f"- {dt.datetime.now():%Y-%m-%d %H:%M} · {line(page)}\n")


def line(page: dict) -> str:
    moved = f" → {page['final']}" if page.get("final", page["url"]) != page["url"] else ""
    title = " ".join((page.get("title") or "").split())[:160]
    return f"{page['result']} ({page['why']}) · {page['url']}{moved}" + (f" — {title}" if title else "")


def main(argv=None, env=os.environ, loader: Loader | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("addresses", nargs="+")
    parser.add_argument("--text", action="store_true", help="print the text of the page too")
    parser.add_argument("--fresh", action="store_true", help="past the cache of an hour; a refusal stays")
    parser.add_argument("--found", metavar="WHAT", help="request nothing, only write the addresses down")
    args = parser.parse_args(argv)
    where, code = sources(env), 0
    if args.found is not None:
        if not where:
            parser.error("--found needs UML_RUN: there is no task to write to")
        for url in args.addresses:
            write_down(where, {"result": "found", "why": "not loaded", "url": " ".join(url.split()), "title": args.found})
        return 0
    loader = loader or Loader(workshop.state_dir(env) / "pages")
    for url in args.addresses:
        page = loader.load(url, args.fresh)
        write_down(where, page)
        print(line(page) + (" [cache]" if page.get("cached") else "") + (f"\n  {page['file']}" if page.get("file") else ""), flush=True)
        if page["result"] != "ok":
            code = 1
        elif args.text:
            print(text_of(Path(page["file"]).read_bytes(), page["type"], page["charset"]) or "  (not a text: open the file)", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
