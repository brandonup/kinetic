#!/usr/bin/env python3
"""Pre-commit scanner for the brain repo (BRA-79).

Blocks a commit when the staged changes hold:
  - keys: Brain's 64-hex access key or anything shaped like it, JWTs (Supabase
    keys), common API key and token formats, private keys, and `key=` values
    in URLs;
  - phone numbers (US and international formats);
  - message exports and other personal-data files: anything under
    messages_export/ or an ops-scripts/local/ folder, chat.db and other
    databases, .vcf contact cards, .env files, *.local.md files, and any file
    over 1 MB.

Only lines the commit adds are checked, so old content does not block a
commit. Findings are printed masked; a secret is never printed in full.

False positive? Add `secret-scan: allow` to the end of that line. Fictional
phone numbers (555 exchange or 000 area code) and lock files' hashes are
already allowed. To check without committing: python3 .githooks/secret_scan.py

Tuned on 2026-12-03 from a full-history scan of the Son of Anton repos:
  - uv.lock counts as a lock file;
  - `sk-` inside a word (a URL slug like "action-risk-...") is not a key;
  - .env files named *.example, *.template or *.sample pass by name (their
    lines are still checked);
  - a token holding a placeholder word (your, example, test, fake, dummy, ...)
    passes, except 64-hex keys, JWTs and private keys, which stay strict.
    The word must stand alone: no letter touches it on either side, so
    "your-key" counts but "QtestQ" inside a random token does not;
  - .githooks/allow-paths.txt lists test fixtures where one rule is expected
    (for files that can't carry the allow marker, like JSON).
"""
from __future__ import annotations

import re
import subprocess
import sys

MAX_BYTES = 1_000_000
ALLOW_MARK = "secret-scan: allow"
LOCK_FILES = re.compile(r"(^|/)(deno\.lock|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|go\.sum|Cargo\.lock|poetry\.lock|uv\.lock)$")
PLACEHOLDER = re.compile(r"(?<![A-Za-z])(?:your|example|placeholder|dummy|fake|test|sample|changeme|x{4,})(?![A-Za-z])", re.I)
STRICT = ("64-hex", "JWT", "private key")  # placeholder words never excuse these
ALLOW_FILE = ".githooks/allow-paths.txt"

CONTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("64-hex key (Brain access key format)", re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])")),
    ("JWT (Supabase anon/service key format)", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI API key", re.compile(r"(?<![A-Za-z0-9_-])sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}")),
    ("Slack token", re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("GitHub token", re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})")),
    ("Supabase key or access token", re.compile(r"(?:sb_secret_[A-Za-z0-9_-]{20,}|sbp_[0-9a-f]{40})")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("key in a URL", re.compile(r"[?&](?:key|apikey|api_key|access_key|token)=[A-Za-z0-9_-]{20,}")),
]

# Phone numbers. Fictional ones (555 exchange, 000 area code) are allowed.
PHONE_RULES = [
    re.compile(r"\+1[ .-]?\(?(?P<area>[2-9]\d{2})\)?[ .-]?(?P<exch>[2-9]\d{2})[ .-]?\d{4}(?!\d)"),
    re.compile(r"(?<!\d)\((?P<area>\d{3})\)[ .-]?(?P<exch>\d{3})[ .-]\d{4}(?!\d)"),
    re.compile(r"(?<![\d-])(?P<area>[2-9]\d{2})[.-](?P<exch>[2-9]\d{2})[.-]\d{4}(?![\d-])"),
    re.compile(r"\+(?!1)(?P<intl>\d{10,14})(?!\d)"),
]

PATH_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("message export folder", re.compile(r"(^|/)messages_export/")),
    ("local personal-data folder", re.compile(r"(^|/)ops-scripts/local/")),
    ("Messages database", re.compile(r"(^|/)chat\.db(-wal|-shm)?$")),
    ("database file", re.compile(r"\.(db|sqlite|sqlite3)$")),
    ("message export file", re.compile(r"(^|/)(messages|imessages?|chat)[^/]*\.(csv|json|txt|html|xml)$", re.I)),
    ("contact cards", re.compile(r"\.vcf$", re.I)),
    ("environment file", re.compile(r"(^|/)\.env(?!(\.[^/]*)?\.(example|template|sample)$)(\.[^/]*)?$")),
    ("local-only file", re.compile(r"\.local\.md$")),
]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def mask(s: str) -> str:
    return s[:4] + "…" + f"({len(s)} chars)" if len(s) > 8 else s[:2] + "…"


def allow_paths() -> list[tuple[str, str]]:
    """Entries of .githooks/allow-paths.txt: (path, or folder ending in /; rule name start)."""
    try:
        top = git("rev-parse", "--show-toplevel").strip()
        with open(f"{top}/{ALLOW_FILE}", encoding="utf-8") as fh:
            rows = [ln.split() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        return []
    return [(r[0], " ".join(r[1:])) for r in rows if len(r) >= 2]


def allowed_here(path: str, label: str, entries: list[tuple[str, str]]) -> bool:
    return any(label.startswith(rule) and (path == p or (p.endswith("/") and path.startswith(p)))
               for p, rule in entries)


def phone_hits(line: str) -> list[str]:
    hits = []
    for rule in PHONE_RULES:
        for m in rule.finditer(line):
            d = m.groupdict()
            if d.get("exch") == "555" or d.get("area") in ("000", "555"):
                continue
            hits.append(m.group(0))
    return hits


def main() -> int:
    findings: list[str] = []
    entries = allow_paths()

    for entry in filter(None, git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").split("\0")):
        for label, rule in PATH_RULES:
            if rule.search(entry):
                findings.append(f"{entry}: {label}")
                break
        size = int(git("cat-file", "-s", f":{entry}").strip() or 0)
        if size > MAX_BYTES:
            findings.append(f"{entry}: file is {size:,} bytes (limit {MAX_BYTES:,})")

    diff = git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--diff-filter=ACMR")
    path, lineno = "", 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else raw[4:]
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            lineno = int(m.group(1)) if m else 0
            continue
        if not raw.startswith("+") or raw.startswith("+++"):
            continue
        line = raw[1:]
        if ALLOW_MARK not in line:
            for label, rule in CONTENT_RULES:
                if label.startswith("64-hex") and LOCK_FILES.search(path):
                    continue
                if allowed_here(path, label, entries):
                    continue
                for m in rule.finditer(line):
                    if not label.startswith(STRICT) and PLACEHOLDER.search(m.group(0)):
                        continue
                    findings.append(f"{path}:{lineno}: {label}: {mask(m.group(0))}")
            if not allowed_here(path, "phone number", entries):
                for hit in phone_hits(line):
                    findings.append(f"{path}:{lineno}: phone number: {mask(hit)}")
        lineno += 1

    if not findings:
        return 0
    print("secret-scan: commit blocked. The staged changes hold:", file=sys.stderr)
    for f in findings:
        print(f"  - {f}", file=sys.stderr)
    print("Remove these from the commit. If one is a false positive, add "
          f"`{ALLOW_MARK}` to that line. See .githooks/README.md.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
