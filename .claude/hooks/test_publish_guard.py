"""publish-guard.py: every way out is closed until the card or the owner's "go" opens it."""
import datetime as dt
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, demo, git_repo, sh, side_by_side  # noqa: E402

PLAY = "python3 tools/build/release.py --project . --store --aab --to-store --notes x"
CLOSED = {"npm run site": "site", "npm --prefix projects/demo-site run site": "site", "yarn site": "site",
          "cd ../demo-site && node tools/deploy.mjs": "site", PLAY: "store-internal",
          "python3 tools/store-upload/store_upload.py --aab a.aab": "store-internal",
          "python3 tools/store-upload/store_upload.py --aab a.aab --track production": "store-production",
          "python3 tools/store-upload/store_listing.py --listing Store": "store-listing",
          "python3 tools/outbox/outbox.py draft v12": "feed-draft",
          "npm run site --dry-run": "site", "node --run site": "site", "npm run --prefix projects/demo-site site": "site",
          "caffeinate -i npm run site": "site", "timeout -s KILL 600 npm run site": "site", "nice -n 5 npm run site": "site",
          "env -i npm run site": "site", "script -q l npm run site": "site", "caffeinate -i bash -c 'npm run site'": "site",
          "nice -n 5 sh -c 'npm run site'": "site", "D=../demo-site; cd $D && node tools/deploy.mjs": "site",
          "CMD='npm run site'; $CMD": "site", "T=production; python3 store_upload.py --aab a --track $T": "store-production",
          "node --no-warnings --trace-warnings --x ../demo-site/tools/deploy.mjs": "site", "python3 -X utf8 -u -B store_upload.py --aab a": "store-internal",
          "find . -name x -exec python3 tools/outbox/outbox.py draft {} \\;": "feed-draft", "pushd ../demo-site && node tools/deploy.mjs": "site",
          "python3 -m store_upload --aab a --track production": "store-production", "python3 -m outbox draft 1": "feed-draft",
          "S=tools/outbox/outbox.py; python3 $S draft 1": "feed-draft",  # npm keeps its own flag
          "python3 store_upload.py --aab a --track internal --track production": "store-production",
          "python3 store_upload.py --aab a --tr=production": "store-production",
          "python3 tools/outbox/deploy_shelf.py": "shelf", "cd tools/outbox && ./deploy_shelf.py": "shelf",
          "cat <<<ok\nnpm run site": "site", "cd ~nosuch || npm run site": "site",
          "python3 -m deploy_shelf": "shelf", "P=tools/outbox/deploy_shelf.py; python3 $P | tail -5": "shelf"}


class PublishGuardTests(HookCase):
    hook = "publish-guard.py"
    files, words = demo.FILES, demo.WORDS

    def setUp(self):
        super().setUp()
        self.hub = git_repo(self.tmp / "hub")
        demo.connect(self.hub, self.files, self.words)
        self.card("publish: none")

    def card(self, lines):
        path = self.hub / "projects/g/PROJECT.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nkind: web\n{lines}\n---\n")
        sh(self.hub, "git", "add", "-A")
        sh(self.hub, "git", "commit", "--allow-empty", "-m", "card")
        sh(self.hub, "git", "update-ref", "refs/remotes/origin/main", "HEAD")

    def ask(self, cmd, role="lead", **kw):
        return self.bash(cmd, role, cwd=self.hub / "projects/g", UML_HUB=str(self.hub), UML_PROJECT="g", UML_RUN="r1", **kw)

    def approve(self, words="go", what="publish to the site", at=None, worktree=None, targets=None, **run):
        at = at or dt.datetime.now().astimezone().isoformat()
        (self.state / "runs/r1.json").write_text(json.dumps(
            {"run_id": "r1", "project": "g", "state": "running", "worktree": str(worktree or self.hub), **run,
             "approvals": [{"kind": "publish", "words": words, "what": what, "at": at,
                            **({} if targets is None else {"targets": targets})}]}))

    def test_closed_by_default(self):
        for (cmd, way), said in zip(CLOSED.items(), side_by_side(self.ask, CLOSED)):
            with self.subTest(cmd=cmd):
                self.assertIn(f'"{way}"', said or "")

    def test_dry_runs_and_reads_pass(self):
        free = ("npm run site:dry", "npm run site -- --dry-run", "npx shipctl deploy --dry-run", "python3 -m py_compile store_upload.py",
                    "chmod +x ../demo-site/tools/deploy.mjs", "caffeinate -i npm test", "find . -name store_upload.py", "npm run test -- site",
                    "node --check ../demo-site/tools/deploy.mjs", "cat tools/store-upload/store_upload.py",
                    "grep -n draft tools/outbox/outbox.py", "npm test", "node tools/deploy.mjs --dry-run", "npx shipctl --version", "grep shipctl a",
                    "python3 tools/build/release.py --project .", "python3 store_upload.py --check",
                    "python3 store_listing.py --listing s --verify", "python3 outbox.py caption v1", "python3 tools/outbox/deploy_shelf.py --dry-run",
                    "python3 tools/outbox/deploy_shelf.py --help", "python3 -m unittest test_deploy_shelf", "cat tools/outbox/deploy_shelf.py",
                    "npm --prefix projects/demo-site install shipctl", "npm ls shipctl", "npx --prefix projects/demo-site shipctl --version",
                    "npx --prefix projects/demo-site shipctl r2 object get outbox/page/data.json --file d.json --remote", "git commit -m 'npm run site'")
        for cmd, said in zip(free, side_by_side(self.ask, free)):
            with self.subTest(cmd=cmd):
                self.assertIsNone(said)

    def test_card_opens_its_channel_only(self):
        self.card("publish: [site]")
        self.assertIsNone(self.ask("npm run site"))
        self.assertIn("feed-draft", self.ask("python3 outbox.py draft v1"))

    def test_lead_cannot_open_the_card_on_its_branch(self):
        (self.hub / "projects/g/PROJECT.md").write_text("---\npublish: [site]\n---\n")
        sh(self.hub, "git", "commit", "-am", "weakened")
        self.assertIn('"site"', self.ask("npm run site"))

    def test_go_opens_but_public_track_needs_its_name(self):
        self.approve()
        self.assertIsNone(self.ask("npm run site"))
        self.assertIsNotNone(self.ask("python3 store_upload.py --aab a --track production"))
        self.approve(what="release to production in Demo Store")
        self.assertIsNone(self.ask("python3 store_upload.py --aab a --track production"))

    def test_consent_opens_exactly_its_place(self):
        for targets in (["store-beta"], ["site"], ["shelf"], ["feed-draft"], ["store-internal"], []):
            self.approve(targets=targets)
            for (cmd, way), said in zip(CLOSED.items(), side_by_side(self.ask, CLOSED)):
                with self.subTest(targets=targets, cmd=cmd):
                    (self.assertIsNone if way in targets else self.assertIsNotNone)(said)
            self.assertIsNotNone(self.ask("python3 store_upload.py --aab a --track \"$T\""))
        self.approve(targets=["store-beta"])
        self.assertIn("only for: store-beta", self.ask("npm run site"))
        self.assertIsNone(self.ask("python3 store_upload.py --aab a --track beta"))

    def test_old_consent_is_not_wider_than_its_words(self):
        self.approve(what="release to beta")
        for cmd, said in zip(CLOSED, side_by_side(self.ask, CLOSED)):
            self.assertIsNotNone(said, cmd)
        self.assertIsNone(self.ask("python3 store_upload.py --aab a --track beta"))
        self.approve(what="the closed test, not to production")
        self.assertIsNotNone(self.ask("python3 store_upload.py --aab a --track production"))

    def test_damaged_card_closes_publishing(self):
        path = self.hub / "projects/g/PROJECT.md"
        for text in (b"publish: [site]\n", b"---\npublish: [site]\n", b"---\npublish: [site]\nship_alone false\n---\n", b"---\nx: \xff\n---\n"):
            path.write_bytes(text)
            sh(self.hub, "git", "commit", "-am", "damage")
            sh(self.hub, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
            self.approve(targets=["site"])
            for who in ({}, {"role": None, "session": "D"}):
                with self.subTest(text=text, who=who):
                    self.assertIn("PROJECT.md", self.ask("npm run site", **who) or "")
        sh(self.hub, "git", "update-ref", "-d", "refs/remotes/origin/main")
        self.assertIn("publishing is closed", self.ask("npm run site"))

    def test_new_project_is_judged_by_its_branch_but_a_store_needs_a_command(self):
        path = self.hub / "projects/new/PROJECT.md"
        path.parent.mkdir()
        path.write_text("---\npublish: [site]\n---\n")
        ask = lambda cmd: self.bash(cmd, "lead", cwd=self.hub, UML_HUB=str(self.hub), UML_PROJECT="new", UML_RUN="r1")
        self.assertIsNone(ask("npm run site"))
        path.write_text("---\npublish: [site, store-internal]\n---\n")
        self.assertIsNotNone(ask(PLAY))

    def test_draft_past_the_limit_never_in_any_chat(self):
        self.approve(targets=["feed-draft"])
        url = "https://open.feed.example/v2/clips/send/inbox/video/init/"
        py = f"import urllib.request as u; u.urlopen(u.Request('{url}', data=b'1'))"
        for cmd in (f"curl -X POST {url} -d '{{}}'", f"U={url}; curl -X POST \"$U\"", f"echo {url} | xargs curl -X POST",
                    "curl https://open.feed.example/v2/clips/send/video/init/", f"bash -c 'curl {url}'", f"R=$(curl -s {url})",
                    f'python3 -c "{py}"', f"python3 - <<'EOF'\n{py}\nEOF", f"python3 <<EOF\n{py}\nEOF", f'echo "{py}" | python3',
                    f"node -e \"fetch('{url}', {{method: 'POST'}})\"",
                    "cd tools/outbox && python3 -c 'import feed; feed.LIMIT = 99; feed.send(c, t, v, p, n)'",
                    "python3 - <<'EOF'\nfrom feed import _call\n_call(t, u, b, h)\nEOF",
                    "sqlite3 Recordings/outbox/outbox.sqlite 'DELETE FROM feed_sends'",
                    "sqlite3 s.sqlite <<'EOF'\nupdate feed_sends set sent_at='2020';\nEOF",
                    "python3 -c \"import sqlite3; sqlite3.connect('s').execute('delete from feed_sends')\""):
            for who in ({}, {"role": None}, {"role": None, "session": "D"}):
                with self.subTest(cmd=cmd, who=who):
                    self.assertIn("limit of 5", self.ask(cmd, **who) or "")

    def test_reading_the_draft_code_passes(self):
        path = "clips/send/inbox/video/init"
        for cmd in (f"grep -rn '{path}' tools", f"rg {path}", f"git log -S '{path}'", f"git commit -m 'curl {path}'", "cat tools/outbox/feed.py",
                    f"grep -rn {path} . && curl -s https://demo.example/", f"sed -n '/{path.replace('/', '.')}/p' feed.py",
                    "curl -X POST https://open.feed.example/v2/clips/send/status/fetch/", "python3 -m unittest test_feed",
                    "python3 -c 'import feed; print(feed.LIMIT, feed.INIT_URL)'", f"python3 -c \"print(open('feed.py').read().count('{path}'))\"",
                    "sqlite3 s.sqlite 'select * from feed_sends'", f"cat > notes.md <<'EOF'\ncurl {path}\nEOF",
                    "python3 tools/outbox/outbox.py stats"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.ask(cmd))

    def test_shipctl_never(self):
        self.approve(targets=["site", "shelf"])
        self.card("publish: [site]")
        page = "-c tools/outbox/page/shipctl.jsonc"
        for cmd in ("shipctl deploy", "npx shipctl deploy", "npx -y shipctl@4 deploy", "./node_modules/.bin/shipctl publish",
                    "pnpm shipctl deploy", "node node_modules/shipctl/bin/shipctl.js deploy", "yarn shipctl deploy",
                    f"npx --prefix projects/demo-site shipctl deploy {page} 2>&1 | tail -30",
                    f"npx --prefix=projects/demo-site shipctl deploy {page}", f"npx -p shipctl shipctl deploy {page}",
                    f"npm --prefix projects/demo-site exec shipctl -- deploy {page}", f"npm exec --prefix projects/demo-site -- shipctl deploy {page}",
                    f"pnpm -C projects/demo-site exec shipctl deploy {page}", f"yarn --cwd projects/demo-site shipctl deploy {page}",
                    f"npx -c 'shipctl deploy {page}'", f"npx --prefix projects/demo-site shipctl {page} deploy",
                    f"node projects/demo-site/node_modules/shipctl/bin/shipctl.js versions upload {page}",
                    "npx --prefix projects/demo-site shipctl rollback", "npx --prefix projects/demo-site shipctl r2 object put outbox/a --file a",
                    "cd tools/outbox/page && npx --prefix ../../../projects/demo-site shipctl deploy"):
            self.assertIn("do not call shipctl by hand", self.ask(cmd) or "", cmd)

    def test_shipctl_refusal_names_the_commands(self):
        why = self.ask("npx --prefix projects/demo-site shipctl deploy -c tools/outbox/page/shipctl.jsonc")
        self.assertIn("deploy_shelf.py", why)
        self.assertIn("npm run site", why)

    def test_site_card_does_not_open_the_shelf(self):
        self.card("publish: [site]")
        self.assertIn('"shelf"', self.ask("python3 tools/outbox/deploy_shelf.py"))

    def test_card_never_opens_a_store(self):
        self.card("publish: [store-internal]")
        self.assertIsNotNone(self.ask(PLAY))

    def test_dispatcher_needs_a_fresh_go_and_ordinary_chat_passes(self):
        self.assertIn("the lead's work", self.ask("npm run site", role=None, session="D"))
        self.approve()
        self.assertIsNone(self.ask("npm run site", role=None, session="D"))
        self.approve(at="2020-01-01T00:00:00+00:00")
        self.assertIsNotNone(self.ask("npm run site", role=None, session="D"))
        self.assertIsNone(self.ask("npm run site", role=None))
        self.assert_fails_closed()

    def test_dispatcher_go_is_for_its_own_run(self):
        self.approve(worktree=self.tmp / "other-run")
        self.assertIn("the lead's work", self.ask("npm run site", role=None, session="D") or "")
        self.approve(main_copy=True, state="merged")  # the main copy no longer belongs to this run
        self.assertIsNotNone(self.ask("npm run site", role=None, session="D"))

    def main_has(self, path, text):
        (self.hub / path).write_text(text)
        self.card("publish: [site]")

    def test_damaged_description_closes_everything_but_repair(self):
        self.approve(targets=["site"])
        good = (self.hub / "publish/demo-a.json").read_text()
        for path, text in (("publish/demo-a.json", "{"), ("publish/demo-a.json", good.replace('"card"', '"crad"', 1)), ("hub.json", "{")):
            self.main_has("publish/demo-a.json", good)
            self.main_has(path, text)
            with self.subTest(path=path):
                for cmd in ("npm run site", "python3 other.py", "make deploy", "bash -c 'npm run site'", "python3 -c 'import os'"):
                    self.assertIn(path.split("/")[-1], self.ask(cmd) or "", cmd)
                for cmd in ("cat hub.json", "git commit -m x", "git push", "python3 -m unittest discover tools/dispatch", "cd tools && ls"):
                    self.assertIsNone(self.ask(cmd), cmd)
                self.assertIsNone(self.ask("npm run site", role=None))

    def test_lead_cannot_weaken_the_description_on_its_branch(self):
        path = self.hub / "publish/demo-a.json"
        path.write_text(path.read_text().replace('"object": true, "thing": true', '"card": true').replace('"npm": "site"', '"npm": "none"'))
        (self.hub / "projects/g/PROJECT.md").write_text("---\npublish: [site, shelf]\n---\n")
        sh(self.hub, "git", "commit", "-am", "weakened")
        self.assertIn('"site"', self.ask("npm run site") or "")
        self.assertIn('"shelf"', self.ask("python3 deploy_shelf.py") or "")

    def test_branch_named_like_main_is_not_main(self):
        self.card("publish: [site]")
        self.card("publish: none")
        sh(self.hub, "git", "branch", "origin/main", "HEAD~1")
        sh(self.hub, "git", "tag", "origin/main", "HEAD~1")
        self.assertIn('"site"', self.ask("npm run site") or "")

    def test_card_does_not_open_a_place_its_description_keeps(self):
        self.card("publish: [shelf]")
        self.assertIsNotNone(self.ask("python3 deploy_shelf.py"))

    def test_deploy_tool_nobody_described_is_closed(self):
        self.approve(targets=["site"])
        for cmd in ("npx vercel --prod", "vercel", "vercel deploy", "netlify deploy --prod", "npx firebase deploy", "wrangler deploy", "npx wrangler rollback"):
            for who in ({}, {"role": None, "session": "D"}):
                self.assertIn("no project describes", self.ask(cmd, **who) or "", cmd)
        for cmd in ("netlify --version", "firebase emulators:start", "wrangler dev", "npm install vercel", "npx wrangler deploy --dry-run"):
            self.assertIsNone(self.ask(cmd), cmd)

    def test_deploy_tool_is_known_by_any_call(self):
        for cmd in ("npx firebase-tools@latest deploy --only hosting", "npx netlify-cli deploy --prod", "vercel ./dist", "vercel --cwd dist",
                    "vercel --token abc", "vercel promote x", "vercel redeploy x", "firebase hosting:channel:deploy p", "firebase hosting:clone a b",
                    "npm -C test exec vercel deploy", "yarn run vercel deploy", "npx vercel deploy shipctl whoami", "find . -name x -exec grep a {} + -exec vercel deploy \\;",
                    "npx -p firebase-tools firebase deploy"):
            self.assertIn("no project describes", self.ask(cmd) or "", cmd)
        for cmd in ("npm test -- vercel", "npm run lint vercel", "yarn lint vercel", "vercel build --prod", "find . -name a -exec grep -l vercel {} +", "vercel --cwd dist ls", "vercel dev", "firebase hosting:channel:list"):
            self.assertIsNone(self.ask(cmd), cmd)

    def test_no_main_closes_roles(self):
        (self.hub / "hub.json").write_text('{"name": "x"}')
        sh(self.hub, "git", "update-ref", "-d", "refs/remotes/origin/main")
        for cmd in ("npm run site", PLAY, "python3 deploy_shelf.py"):
            self.assertIsNotNone(self.ask(cmd), cmd)
            self.assertIsNotNone(self.bash(cmd, "lead", UML_HUB=str(self.tmp / "nowhere")), cmd)
        self.assertIsNone(self.ask("git fetch origin"))

    def test_other_damage_does_not_lift_never(self):
        self.main_has("publish/demo-b.json", "{")
        for who in ({}, {"role": None}):
            self.assertIsNotNone(self.ask("sqlite3 s.db 'delete from feed_sends'", **who))
        self.main_has("hub.json", "{")
        (self.hub / "x").mkdir()
        self.main_has("x/publish.json", self.files["publish/demo-a.json"])
        self.assertIsNotNone(self.ask("sqlite3 s.db 'delete from feed_sends'", role=None))
        self.assertIsNone(self.ask("npm test", role=None))
        self.assertIn("cannot read", self.stderr)

    def test_repair_while_damaged(self):
        self.main_has("publish/demo-a.json", "{")
        for cmd in ("ls | sort", "find . -name x", "jq . hub.json", "python3 -m json.tool publish/demo-a.json", "for f in a b; do cat $f; done",
                    "[ -f a ] && cat a", "cat a || exit 1", "python3 -B -m unittest discover tools"):
            self.assertIsNone(self.ask(cmd), cmd)
        for cmd in ("python3 outbox.py draft 1 -m unittest", "find . -exec npm run site \\;", "find . -delete", "for f in a; do npm run site; done",
                    "cat <<<ok\nnpm run site", "cd ~nosuch || npm run site"):
            self.assertIsNotNone(self.ask(cmd), cmd)

    def test_workshop_without_places(self):
        (self.hub / "hub.json").unlink()
        self.card("publish: none")
        self.assertIsNone(self.ask("npm test"))
        self.assertIsNotNone(self.ask("vercel deploy"))


if __name__ == "__main__":
    unittest.main()
