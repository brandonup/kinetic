# Git hooks

`pre-commit` runs `secret_scan.py`, which blocks a commit whose staged changes
hold a key, a phone number or a message export (BRA-79). The file's own header
lists exactly what it checks.

This copy came from the brain repo on 2026-12-03, tuned after a full-history
scan of the Son of Anton repos (see "Tuned" in the header). `allow-paths.txt`
lists this repo's test fixtures where one rule is expected.

## Install (once per clone)

```bash
git config core.hooksPath .githooks
```

## Test

```bash
bash .githooks/test-secret-scan.sh
```

It builds a throwaway repo in a temp folder and checks that fake keys, fake
phone numbers and export files are blocked while ordinary changes, fictional
555 numbers, lock-file hashes, placeholders and this repo's allowed fixtures
go through.

## Limits

- A hook runs on this Mac only. `git commit --no-verify` skips it, and a fresh
  clone needs the install line above before the hook runs.
- A worktree runs the hook only once its branch has this folder.
- It checks the lines a commit adds. Anything already in history stays there.
- A false positive can be passed by adding `secret-scan: allow` to that line.
  For a fixture that can't hold a comment (JSON), add a line to
  `allow-paths.txt` instead.

## allow-paths.txt

One entry per line: a path (a folder ends in `/`), a space, then the start of
a rule name as the scanner prints it, such as `64-hex`. Every other rule still
applies to that path.

- Make the rule name specific enough to pick one rule: `A` would cover both
  the Anthropic and the AWS rules.
- Put comments on their own lines, starting with `#`. A comment after an
  entry breaks that entry, and the fixture stays blocked.
