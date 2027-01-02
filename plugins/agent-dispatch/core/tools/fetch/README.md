# fetch — public pages for a researcher

One way to load a page of an outside site: robots.txt is read first and obeyed, the signature is honest and generic (`page-reader/1.0`), requests to one site go one at a time with a pause.

```bash
python3 "$UML_HUB/tools/fetch/fetch.py" https://a.example/price https://b.example/   # result · address → saved file
python3 "$UML_HUB/tools/fetch/fetch.py" --text https://a.example/price               # and the words of the page
python3 "$UML_HUB/tools/fetch/fetch.py" --found "prices, read with the web tool" https://c.example/   # request nothing, only write down
```

| Result | What it means |
| --- | --- |
| `ok` | loaded; the file is named in the next line |
| `forbidden` | robots.txt closes this address; it was not requested |
| `refused` | the site answered 401, 402, 403, 407, 429 or 451, to the page or to robots.txt; it is not asked again for an hour, with `--fresh` neither, and after 429 the whole site rests for at least 10 minutes |
| `no connection` | no network, no such host, no answer in time, a certificate that is not trusted. Says nothing about permission |
| `not found`, `site error` | another 4xx; 5xx or a broken redirect. robots.txt with 5xx — the page is not requested |
| `later` | the site asks for a pause longer than a minute; the line says when to repeat |
| `bad address` | not http(s), or a login in the address |

- **Rules:** RFC 9309 with `*` and `$`; those for `page-reader`, for `Claude-User` (the page is read for Claude, a general name is not a way round) and for `*`. Every redirect is checked against the rules of where it leads; from outside it never leads into this computer's own network. No robots.txt (404) — the site is open.
- **Pause:** 2 seconds or the site's `Crawl-delay`, common for all agents of this computer; none for local addresses.
- **Cache:** pages and rules for an hour in `$UML_STATE/pages/`, the page as the site gave it is `page-….<kind>`, the service record beside it `record-….json`; both are deleted after two days. `--fresh` loads the page again. No connection is not kept.
- **Sources:** each address with date and result goes at once to `$UML_STATE/reports/$UML_RUN-sources.md`; without `UML_RUN` it is not written.
- **Certificates:** Python's own and those of the system's file; the ones added only to the keychain of macOS are not seen.
- Code 0 — everything is loaded, 1 — something is not. Nothing is repeated by itself. No cookies, no scripts of the page: what a page draws only in a browser is not there.

A researcher's direct `curl` and `wget` to outside sites are refused by [web-guard](../../.claude/hooks/web-guard.py). It reads the text of the command and does not see a request inside a script of the researcher's own (`requests`, `urllib`, `fetch`), in `python3 -c` neither, nor a browser opened on an outside page.

Files: `fetch.py`, `robots.py` (rules), `addresses.py` (one spelling, what is local; the guard uses it too), `page_text.py`. Tests, only against a server on this computer: `python3 -B -m unittest discover tools/fetch`.
