"""Made-up publishing places for the tests of the core: the site, the shelf, the feed and a store with tracks."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import places  # noqa: E402
import speech  # noqa: E402

FILES = {f"publish/{name}": (HERE / name).read_text(encoding="utf-8") for name in ("demo-a.json", "demo-b.json")}

WORDS: dict = {}  # words of other languages: the core knows only English


def book(files: dict = FILES, words: dict | None = None) -> places.Book:
    words = WORDS if words is None else words
    return places.Book({path: json.loads(text) for path, text in files.items()},
                       speech.Speech(*((path, speech.parse(path, text)) for path, text in words.items())))


def connect(hub: Path, files: dict = FILES, words: dict | None = None) -> None:
    """Put the descriptions into a temporary workshop and list them in its hub.json; the commit is up to the test."""
    words = WORDS if words is None else words
    for path, text in {**files, **words}.items():
        (hub / path).parent.mkdir(parents=True, exist_ok=True)
        (hub / path).write_text(text, encoding="utf-8")
    (hub / "hub.json").write_text(json.dumps({"places": list(files), "words": list(words)}), encoding="utf-8")
