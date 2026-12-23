"""publish-guard.py, ways out no project described: npm, pnpm, yarn and bun publish without any tool of their own; the names of scripts are judged too."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import side_by_side  # noqa: E402
import test_publish_guard  # noqa: E402


class UndescribedTests(test_publish_guard.Asked):
    def test_deploy_tool_nobody_described_is_closed(self):
        self.approve(targets=["site"])
        for cmd in ("npx vercel --prod", "vercel", "vercel deploy", "netlify deploy --prod", "npx firebase deploy", "wrangler deploy", "npx wrangler rollback"):
            for who in ({}, {"role": None, "session": "D"}):
                self.assertIn("no project describes", self.ask(cmd, **who) or "", cmd)
        for cmd in ("netlify --version", "firebase emulators:start", "wrangler dev", "npm install vercel", "npx wrangler deploy --dry-run"):
            self.assertIsNone(self.ask(cmd), cmd)

    def test_npm_publishing_nobody_described_is_closed(self):
        sends = ("npm publish", "npm publish --access public", "npm --prefix lib publish", "npm publish ./lib --tag next", "npm -w lib publish", "npm --registry https://r.example publish",
                 "pnpm publish", "pnpm -r publish", "pnpm --filter lib publish", "yarn publish", "yarn npm publish", "yarn workspace lib npm publish",
                 "yarn workspaces foreach -A npm publish", "bun publish", "npx npm publish", "npm exec -- npm publish", "npm unpublish lib@1", "npm deprecate lib old",
                 "npm dist-tag add lib@1 latest", "npm run deploy", "npm run deploy:prod", "npm run-script publish", "npm run release", "npm run site-deploy", "npm run deployProd",
                 "npm --prefix web run deploy", "npm run deploy -- --dry-run", "yarn deploy", "yarn run release", "pnpm run deploy", "pnpm deploy", "bun run deploy", "node --run deploy",
                 "npm run build && npm run deploy", "CI=1 npm publish", "bash -c 'npm publish'", "npm run build-and-deploy")
        for cmd, said in zip(sends, side_by_side(self.ask, sends)):
            with self.subTest(cmd=cmd):
                self.assertIn("no project describes", said or "")
        self.assertIn("no project describes", self.ask("npm publish", role=None, session="D") or "")
        self.assertIsNone(self.ask("npm publish", role=None), "an ordinary chat is not ours")
        free = ("npm publish --dry-run", "npm publish --help", "npm pack", "npm view lib dist-tags", "npm dist-tag ls lib", "npm run build", "npm run build:release", "npm run deploy:check",
                "npm run deploy:dry-run", "npm test -- publish", "npm install publish", "npm run lint deploy", "npm run test -- --grep deploy", "pnpm deploy ./out", "yarn add release", "npm ci",
                "npm explain deploy", "npm help publish", "grep -n publish package.json", "npm run published-list", "yarn workspace lib build", "npm version patch")
        for cmd, said in zip(free, side_by_side(self.ask, free)):
            with self.subTest(cmd=cmd):
                self.assertIsNone(said)

    def test_a_described_npm_script_is_judged_by_its_description(self):
        path = self.hub / "publish/demo-a.json"
        path.write_text(path.read_text().replace('"npm": "site"', '"npm": "deploy"'))
        self.card("publish: [site]")
        for cmd in ("npm run deploy", "npm run deploy -- --dry-run", "yarn deploy"):
            self.assertIsNone(self.ask(cmd), cmd)
        self.assertIn("no project describes", self.ask("npm run release") or "")


if __name__ == "__main__":
    unittest.main()
