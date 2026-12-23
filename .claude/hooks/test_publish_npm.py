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

    def closed(self, sends, why="no project describes"):
        for who in ({}, {"role": None, "session": "D"}):  # the lead and the dispatcher
            for cmd, said in zip(sends, side_by_side(lambda c: self.ask(c, **who), sends)):
                with self.subTest(cmd=cmd, who=who):
                    self.assertIn(why, said or "")

    def free(self, cmds):
        for who in ({}, {"role": None, "session": "D"}):
            for cmd, said in zip(cmds, side_by_side(lambda c: self.ask(c, **who), cmds)):
                with self.subTest(cmd=cmd, who=who):
                    self.assertIsNone(said)

    def test_npm_publishing_nobody_described_is_closed(self):
        self.closed((
            "npm publish", "npm publish --access public", "npm --prefix lib publish", "npm publish ./lib --tag next", "npm -w lib publish", "npm --registry https://r.example publish",
            "pnpm publish", "pnpm -r publish", "pnpm --filter lib publish", "yarn publish", "yarn npm publish", "yarn workspace lib npm publish",
            "bun publish", "npx npm publish", "npm exec -- npm publish", "npm unpublish lib@1", "npm deprecate lib old",
            "npm dist-tag add lib@1 latest", "npm run deploy", "npm run deploy:prod", "npm run-script publish", "npm run release", "npm run site-deploy", "npm run deployProd",
            "npm --prefix web run deploy", "npm run deploy -- --dry-run", "yarn deploy", "yarn run release", "pnpm run deploy", "pnpm deploy", "bun run deploy", "node --run deploy",
            "npm run build && npm run deploy", "CI=1 npm publish", "bash -c 'npm publish'", "npm run build-and-deploy"))
        self.assertIsNone(self.ask("npm publish", role=None), "an ordinary chat is not ours")

    def test_a_word_of_sending_stops_whatever_is_around_it(self):
        self.closed((
            "npm run deploy:test", "npm run redeploy", "npm run deployprod", "npm run deploy -- --help", "corepack pnpm publish",  # the audit of 0.4.2
            "npm run deploy:check", "npm run build:release", "npm run test:deploy", "npm run published-list", "npm run RELEASE", "npm run deploy --dry-run", "pnpm run deploy --help",
            "corepack pnpm@9 -r publish", "corepack yarn deploy", "node /opt/npm/bin/npm-cli.js publish", "node .yarn/releases/yarn-4.5.0.cjs npm publish", "npx npm@10 publish",
            "NPM publish", "yarnpkg publish", "npm publ", "npm unpub lib@1", "npm depr lib old", "npm distTag add lib@1 latest", "yarn tag add lib@1 latest", "node --run=deploy:test",
            "npm publish --dry-run=false", "npm publish --dry-run false", "npm publish --no-dry-run", "npm publish --dry-run --no-dry-run", "npm publish -- --dry-run", "npm publish --tag --dry-run",
            "npm publish --help false", "npm dist-tag add lib@1 latest --dry-run", "npm deprecate lib old --dry-run", "yarn publish --dry-run", "npm exec npm publish --dry-run",
            "npx semantic-release", "npx lerna publish", "npx nx release", "npm exec -- changeset publish", "pnpm dlx release-it", "npx tsx tools/deploy.ts", "bun tools/deploy.ts",
            "npm run ship -- deploy", "pnpm run ship -F deploy", "npx tsx x.ts -p deploy", "npx -c 'npm publish'", "npm exec --call='npm run deploy'", "npm run build deploy", "pnpm -w publish test", "pnpm deploy ./out", "npm run deploy > test.log", "npm > test.log publish", "xargs npm publish"))

    def test_the_line_of_npx_is_judged_as_run_by_npx(self):
        self.closed((
            "npm exec --call='lerna publish'", "npx -c 'semantic-release --ci'", "npx --call='semantic-release'",  # the audit of 0.4.4
            "npx --call 'lerna publish'", "npx -c='lerna publish'", "npx --cal='lerna publish'", "npm --call='lerna publish' exec", "npm x -c 'release-it'", "npx -c release-it", "npm@10 exec -c 'lerna publish'",
            "npx -y -p lerna -c 'lerna publish'", "npx -c 'eslint . && lerna publish'", "npx -c 'CI=1 lerna publish'", "npx -c 'cd lib; lerna publish'", "npx -c \"sh -c 'lerna publish'\"",
            "npx -c \"npx -c 'lerna publish'\"", "npx -c \"npx -c 'npm publish'\"", "npx npm@10 exec -c 'lerna publish'", "corepack pnpm exec -c 'lerna publish'", "pnpm exec -c 'lerna publish'",
            "xargs npx -c 'lerna publish'", "find . -exec npx -c 'npm publish' ;", "npx -c 'find . -exec lerna publish'", "npx -c 'gulp deploy'", "npx -c 'nx release'", "npx -c 'npm run deploy:test'",
            "npx -c 'vercel deploy'", "npx -c vercel", "NPX -c 'lerna publish'"))
        self.free((
            "npx -c 'eslint src/release'", "npm exec --call='eslint src/release'", "npx -c 'vitest deploy && prettier --check docs/deploy.md'", "npx -c 'cat release.md | grep publish'",
            "npx -c 'cd release && tsc -p .'", "npx -c 'echo deploy'", "npx -c 'npm publish --dry-run'", "npx -c 'npm test -- publish'", "npx -c 'npm view lib dist-tags'", "npx -c 'node tools/check.js deploy'",
            "npx -c 'tsc > release.log'", "npx -c 'mkdir -p dist/release'", "npx -c 'webpack build'", "npx jest -c 'release config.js'", "npm install -c 'lerna publish'", "npx -c 'wrangler deploy --dry-run'"))

    def test_a_word_given_to_an_ordinary_command_is_not_the_tool(self):
        self.free((
            "npx jest -c vercel", "npx jest vercel", "npx jest -c vercel --prod", "npx vitest run vercel", "npx eslint vercel", "npm exec -- jest -c vercel", "pnpm exec jest vercel", "yarn jest vercel",
            "npx -c 'jest -c vercel'", "npx create-x vercel", "npx jest netlify firebase wrangler", "npx jest -c shipctl", "npx -y prettier --check vercel", "yarn dev vercel", "node tools/check.js docs/vercel",
            "find . -name vercel -exec cat {} +", "npx jest -- vercel",
            "npm test -c vercel", "npm run test -c vercel", "npm run lint -c vercel", "npm install -c vercel", "npm test -- -c 'vercel config'", "npm run build -- -c 'vercel config'",  # the audit of 0.4.6
            "npx jest -c 'vercel config'", "npx jest -- -c 'vercel config'", "script -q /dev/null jest -c vercel", "NPM test -- vercel --prod"))
        self.assertIsNone(self.ask("npx eslint tools/deploy.mjs"), "a described script is only read here")
        self.closed((
            "npx vercel", "npx -y vercel", "npx vercel@latest --prod", "npx --foo vercel", "npm exec vercel", "npm exec -- vercel --prod", "npm x vercel", "pnpm exec vercel", "pnpm dlx vercel", "pnpm vercel", "yarn vercel",
            "yarn run vercel", "yarn dlx vercel", "yarn workspace web vercel --prod", "bunx vercel", "bun x vercel", "npm run vercel", "npm run --foo vercel", "npx -p vercel vercel", "npx -c 'npx vercel'", "corepack pnpm dlx vercel",
            "npx cross-env CI=1 vercel", "npx dotenv -e .env vercel", "npx dotenv -- vercel", "npx unknown vercel --prod", "npx unknown -- vercel", "pnpm exec -c vercel", "npm --prefix web run vercel", "npx nodemon --exec vercel",
            "npx tsx node_modules/.bin/vercel", "find . -exec npx vercel ;", "xargs -0 vercel", "xargs -I {} npm publish {}",
            "node node_modules/vercel/dist/vercel.js", "node -r dotenv/config node_modules/.bin/vercel", "script -qc 'npx vercel' /dev/null", "script -q /dev/null vercel -c x", "NPM run vercel", "npx -yc vercel", "git rebase -x 'npm publish' main"))

    def test_when_it_is_not_clear_what_runs_it_is_closed(self):
        self.closed(("npm --fetch-retries 3 publish", "npm --fetch-retries 3 run deploy", "npm --otp 1 deprecate lib old", "npm --foo test publish", "npm run --foo test deploy", "npm --silent false publish",
                     "npm --prefix --json publish test", "pnpm --reporter silent publish", "yarn workspaces foreach -A npm publish", "npx --foo wrangler deploy --dry-run", "npm --foo 3 publ", "script -q /dev/null npm -c x publish"),
                    "cannot tell what")

    def test_ordinary_work_reading_and_a_real_dry_run_pass(self):
        self.free((
            "npm publish --dry-run", "npm publish --help", "npm publish -h", "npm --dry-run publish", "npm publish ./lib --dry-run", "npm publish --access public --dry-run",
            "npm unpublish lib@1 --dry-run", "pnpm publish --dry-run", "bun publish --dry-run", "npx npm publish --dry-run", "npm exec -- npm publish --dry-run",
            "npm pack", "npm view lib dist-tags", "npm dist-tag ls lib", "npm dist-tag ls release", "npm run", "npm run build", "npm run build:web",
            "npm test", "npm test -- publish", "npm t release", "npm run test -- --grep deploy", "npm run test:unit -- deploy", "npm run lint deploy", "yarn lint deploy", "pnpm test release",
            "npm run build -- --release", "npm run build -- --mode release", "npm run build -- --release > release.log", "npm run dev > deploy.log", "npm run build 2>&1 | tee release.log",
            "npm --prefix apps/release run dev", "npm run dev --workspace=release-notes", "pnpm --filter deploy-tools run dev", "yarn workspace release-notes build", "npm -w deploy-tools test",
            "npm install publish", "npm i -D semantic-release", "npm install --foo release", "npm ci", "yarn add release", "pnpm add release-it", "bun add deploy-tool", "npm uninstall release-it",
            "npm explain deploy", "npm help publish", "npm audit", "npm version patch", "npm version prerelease", "npm pkg get scripts.deploy", "npm search deploy", "npm --fetch-retries 3 install",
            "npm --fetch-retries 3 test", "npm --loglevel warn run build", "npx eslint src/release", "npx --yes prettier --check docs/deploy.md", "npx vitest deploy", "npx tsc -p release", "npx http-server", "npx -c 'eslint src/release'", "npx --prefix apps/release vite build",
            "corepack enable", "corepack pnpm install", "node --run build", "node --run test -- deploy", "node tools/check.js deploy", "grep -n publish package.json", "npm run dist", "npm run display"))

    def test_the_refusal_says_what_to_do(self):
        self.assertIn("--name=value", self.ask("npm --fetch-retries 3 publish"))
        self.assertIn("npm run build:release", self.ask("npm run build:release"))
        self.assertIn("run what the script does directly", self.ask("npm run build:release"))

    def test_a_described_npm_script_is_judged_by_its_description(self):
        path = self.hub / "publish/demo-a.json"
        path.write_text(path.read_text().replace('"npm": "site"', '"npm": "deploy"'))
        self.card("publish: [site]")
        for cmd in ("npm run deploy", "npm run deploy -- --dry-run", "yarn deploy"):
            self.assertIsNone(self.ask(cmd), cmd)
        self.closed(("npm run release", "npm run deploy:test", "npm publish deploy", "npm run release deploy", "npm publish"))
        self.closed(("npm --fetch-retries 3 run deploy",), "cannot tell what")

    def test_consent_opens_the_described_script_only(self):
        path = self.hub / "publish/demo-a.json"
        path.write_text(path.read_text().replace('"npm": "site"', '"npm": "deploy:test"'))
        self.card("publish: none")
        for cmd in ("npm run deploy:test", "corepack yarn deploy:test", "node --run=deploy:test"):
            self.assertIn('"site"', self.ask(cmd) or "", cmd)
        self.approve(targets=["site"])
        for cmd in ("npm run deploy:test", "corepack yarn deploy:test", "node --run=deploy:test"):
            self.assertIsNone(self.ask(cmd), cmd)
        self.closed(("npm run deploy", "npm publish", "npm run release"))


if __name__ == "__main__":
    unittest.main()
