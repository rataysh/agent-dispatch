"""The words of a page without its markup."""
from __future__ import annotations

from html.parser import HTMLParser
import re

HIDDEN = ("script", "style", "noscript", "template", "svg")
BLOCKS = ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol", "dt", "dd", "pre", "blockquote", "header", "footer")


class Words(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.title, self.hidden, self.in_title = [], "", 0, False

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in HIDDEN
        self.in_title = tag == "title" and not self.hidden and not self.title
        if tag in BLOCKS:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if tag not in HIDDEN:  # <svg/> hides nothing after it
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        self.hidden = max(0, self.hidden - (tag in HIDDEN))
        self.in_title = False
        if tag in BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.hidden:
            self.out.append(data)


def decoded(body: bytes, charset: str | None) -> str:
    named = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
    for name in (charset, named and named[1].decode()):
        try:
            return body.decode(name, "replace") if name else body.decode("utf-8")
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


def words(body: bytes, charset: str | None) -> Words:
    page = Words()
    page.feed(decoded(body, charset))
    page.close()
    return page


def title_of(body: bytes, charset: str | None) -> str:
    return " ".join(words(body, charset).title.split())


def text_of(body: bytes, kind: str, charset: str | None) -> str:
    if "html" in kind:
        lines = (" ".join(x.split()) for x in "".join(words(body, charset).out).splitlines())
        return "\n".join(x for x in lines if x)
    return decoded(body, charset) if kind.startswith("text/") or re.search(r"json|xml", kind) else ""
