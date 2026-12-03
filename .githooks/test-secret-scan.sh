#!/bin/bash
# Tests for the pre-commit scanner. Builds a throwaway repo in a temp folder,
# installs this hook there, and tries commits that must be blocked or allowed.
# Fake secrets are generated at run time, so this file holds none.
# Run: bash .githooks/test-secret-scan.sh
set -u
HOOKS="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$TMP" || exit 1
git init -q .
git config user.email test@example.invalid
git config user.name "secret-scan test"
mkdir -p .githooks && cp "$HOOKS/pre-commit" "$HOOKS/secret_scan.py" .githooks/
[ -f "$HOOKS/allow-paths.txt" ] && cp "$HOOKS/allow-paths.txt" .githooks/
chmod +x .githooks/pre-commit   # the temp copy only
git config core.hooksPath .githooks
git add .githooks && git commit -qm "hook" || { echo "FAIL: could not commit the hook itself"; exit 1; }

pass=0 fail=0
try() { # expect(blocked|allowed) label path content
  local expect=$1 label=$2 path=$3 content=$4 got
  mkdir -p "$(dirname "$path")"
  printf '%s\n' "$content" > "$path"
  git add -f "$path"
  if git commit -qm "$label" >/dev/null 2>&1; then got=allowed; else got=blocked; fi
  if [ "$got" = "$expect" ]; then echo "PASS  $label ($got)"; pass=$((pass+1))
  else echo "FAIL  $label (expected $expect, got $got)"; fail=$((fail+1)); fi
  git reset -q --hard HEAD 2>/dev/null; git clean -qfdx -e .githooks >/dev/null
}

hex64=$(openssl rand -hex 32)
digits() { LC_ALL=C tr -dc '0-9' < /dev/urandom | head -c "$1"; }
# No vowels and no x, so a random run can never spell a placeholder word.
consonants() { LC_ALL=C tr -dc 'BCDFGHJKLMNPQRSTVWZbcdfghjklmnpqrstvwz0-9' < /dev/urandom | head -c "$1"; }
phone="+1 650 $((RANDOM % 700 + 200)) $(digits 4)"
jwt="eyJ$(digits 12).eyJ$(digits 16).$(digits 20)"

try blocked "fake Brain key in a doc"            notes/handoff.md  "MCP key: $hex64"
try blocked "fake key in a connector URL"        notes/url.md      "https://x.supabase.co/functions/v1/brain-mcp?key=$(digits 32)"
try blocked "fake JWT"                           config.ts         "const k = \"$jwt\";"
try blocked "fake phone number"                  contacts.sql      "SELECT seed('Someone', ARRAY['$phone']);"
try blocked "fake phone, (xxx) format"           people.md         "| Someone | (650) $((RANDOM % 700 + 200))-$(digits 4) |"
try blocked "message export folder"              messages_export/2026.csv "date,handle,text"
try blocked "Messages database"                  backup/chat.db    "not really a database"
try blocked "message export file"                imessages-dump.json "[]"
try blocked "env file"                           .env              "X=1"
try blocked "local personal-data folder"         supabase/ops-scripts/local/tracked_contacts.csv "group,name"
try allowed "clean code"                         src/app.ts        "export const x = 1;"
try allowed "fictional 555 number"               docs/example.md   "Call (206) 555-1234 or +12065550123."
try allowed "hash in a lock file"                deno.lock         "\"integrity\": \"$hex64\""
try allowed "allow marker"                       docs/sha.md       "sha256: $hex64 secret-scan: allow"
try allowed "dates and ids"                      docs/dates.md     "2026-12-03 run 20260425120001, id d7711d6a-c6e2-4938-b5d9-1b9b7e6e6290"

# Tuning from the 2026-12-03 scan of the Son of Anton repos.
try allowed "hash in a nested uv.lock"           tools/mcp/uv.lock "{ url = \"https://files.example/x.whl\", hash = \"sha256:$hex64\" }"
try allowed "sk- inside a URL slug"              docs/links.md     "https://example.com/p/action-risk-assessment-framework-for-ai-agents"
try allowed "env template, by name"              .env.dev.template "SUPABASE_URL=https://YOUR_PROJECT.supabase.co"
try allowed "env example in a subfolder"         packages/web/.env.local.example "NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key"
try allowed "placeholder Slack token"            docs/setup.md     "supabase secrets set SLACK_BOT_TOKEN=xoxb-your-token-from-step-3"
try allowed "placeholder key in a URL"           docs/connect.md   "https://x.supabase.co/functions/v1/brain-mcp?key=your-access-key-from-step-5"
try allowed "test-fixture key in a test file"    tests/test_profile.py "json={\"provider\": \"anthropic\", \"key\": \"sk-ant-test-key-$(digits 10)abcdef\"}"
try blocked "fake OpenAI key"                    app/config.py     "OPENAI_API_KEY = \"sk-proj-$(consonants 40)\""
try blocked "fake JWT in an env template"        .env.dev.template "SUPABASE_SERVICE_ROLE_KEY=$jwt"
try blocked "env.local file"                     .env.local        "X=1"
try blocked "64-hex next to placeholder words"   docs/example.md   "example key, your test value: $hex64"
try blocked "fake Slack token"                   docs/notes.md     "token xoxb-$(digits 12)-$(digits 12)-$(consonants 24)"

# A placeholder word excuses a token only when it stands alone, not inside a
# run of letters. The key body has no prefix, so this file still holds
# nothing key-shaped.
openai_body="Q7hRw2Lm9TzBn4Vc_RfAkEz8KdJs3Gq6-PbWy1Ht5NbMv0Lr"
try blocked "test inside a GitHub token"         docs/notes.md     "GH_TOKEN=ghp_$(consonants 10)QtestQ$(consonants 24)"
try blocked "mixed-case OpenAI key, fake inside" app/settings.py   "OPENAI_API_KEY = \"sk-proj-$openai_body\""
try blocked "JWT holding a placeholder word"     config.ts         "const k = \"eyJ$(digits 12).eyJ$(digits 16).test$(digits 20)\";"

# This repo's allow-paths.txt: each entry must allow its rule there, and only that rule.
if [ -f "$HOOKS/allow-paths.txt" ]; then
  while read -r prefix rule _; do
    case "$prefix" in ''|'#'*) continue ;; esac
    case "$prefix" in */) fixture="${prefix}secret-scan-fixture.json" ;; *) fixture="$prefix" ;; esac
    case "$rule" in
      64-hex*)
        try allowed "allow-paths: 64-hex in $fixture"        "$fixture" "{\"derived_key_hex\": \"$hex64\"}"
        try blocked "allow-paths: JWT still blocked in $fixture" "$fixture" "{\"k\": \"$jwt\"}" ;;
      *) echo "SKIP  allow-paths: no generated test for rule '$rule' ($prefix)" ;;
    esac
  done < "$HOOKS/allow-paths.txt"
fi

echo "$pass passed, $fail failed"

# Is the hook live in the real repo? Both must hold or git skips it.
REPO="$(cd "$HOOKS/.." && pwd)"
[ -x "$HOOKS/pre-commit" ] && echo "real hook: executable" || echo "real hook: NOT executable (run: chmod +x .githooks/pre-commit)"
[ "$(git -C "$REPO" config --get core.hooksPath)" = ".githooks" ] && echo "real repo: hooksPath set" \
  || echo "real repo: hooksPath NOT set (run: git config core.hooksPath .githooks)"
[ "$fail" -eq 0 ]
