"""Web addresses: one spelling for the request and for the rules, and which of them are on this computer or in its own network."""
from __future__ import annotations

import ipaddress
import posixpath
import re
from urllib.parse import quote, urlsplit, urlunsplit

KEEP = "%/:?#[]@!$&'()*+,;=~-._"
PLAIN = re.compile(r"[A-Za-z0-9._~-]")


class Bad(ValueError):
    """An address that is not loaded; the text says why."""


def is_local(host: str | None) -> bool:
    """localhost, an address of this computer or of a private network. A name is not looked up."""
    host = (host or "").rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified


def one_spelling(text: str) -> str:
    """/%7Ea, /~a and /%7ea are one path: otherwise a rule could be missed because of the spelling."""
    def one(m: re.Match) -> str:
        char = chr(int(m[1], 16))
        return char if PLAIN.fullmatch(char) else m[0].upper()
    return re.sub(r"%([0-9A-Fa-f]{2})", one, quote(text, safe=KEEP))


def normal(url: str) -> str:
    """The address as it is asked and compared with robots.txt: no fragment, no `..`, the host in small letters."""
    url = url.strip()
    if not re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", url):
        url = "https://" + url
    try:
        parts = urlsplit(url)
        port, host = parts.port, (parts.hostname or "").encode("idna").decode()
    except ValueError as e:  # UnicodeError is one too
        raise Bad(f"not a web address: {e}") from e
    if parts.scheme.lower() not in ("http", "https") or not re.fullmatch(r"[A-Za-z0-9._-]+|[0-9A-Fa-f:.]+", host):
        raise Bad("only http and https addresses with a plain host name are loaded")
    if "@" in parts.netloc:
        raise Bad("a login in the address: only public pages are loaded")
    scheme = parts.scheme.lower()
    site = f"[{host}]" if ":" in host else host
    if port and port != {"http": 80, "https": 443}[scheme]:
        site += f":{port}"
    path = one_spelling(parts.path) or "/"
    if re.search(r"(^|/)\.\.?(/|$)", path):
        path = posixpath.normpath(path).replace("//", "/", 1) + ("/" if path.endswith(("/", "/.", "/..")) and posixpath.normpath(path) != "/" else "")
    return urlunsplit((scheme, site, path, one_spelling(parts.query), ""))
