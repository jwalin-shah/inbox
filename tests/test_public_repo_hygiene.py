"""Guards against the specific public-repo exposure risks found in the
2026-12-12 audit (docs/PUBLIC_RELEASE_AUDIT.md). This repo is public on
GitHub and syncs real iMessage/Gmail/Calendar/Notes/Drive data locally, so
these checks are narrow and literal rather than a general secret scanner.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.safe

REPO_ROOT = Path(__file__).resolve().parent.parent

# Runtime data files that must never be tracked in git. Each holds real
# personal data once the server has run (contacts, identity links, sync
# cursors, message content) even though they're empty in a fresh checkout.
DATABASES = [
    "state/connector_state.db",
    ".inbox_identity_links.sqlite3",
    ".inbox_people.sqlite3",
    ".inbox_memory.sqlite3",
    ".inbox_scheduler.sqlite3",
    ".inbox_capture_health.sqlite3",
    ".inbox_egress_audit.sqlite3",
    ".inbox_approvals.sqlite3",
    ".inbox_index.sqlite3",
    ".inbox_event_log.sqlite3",
]

UNTRACKABLE_RUNTIME_FILES = [
    path + suffix
    for path in DATABASES
    for suffix in ("", "-wal", "-shm", "-journal")
]

# Filename fragments that should never appear as tracked files.
FORBIDDEN_TRACKED_PATTERNS = (
    ".pem",
    "credentials.json",
    "token.json",
    "github_token.txt",
    ".env",
    "_rsa",
    ".netrc",
)


def _tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.splitlines()


def test_runtime_data_files_are_not_tracked():
    tracked = set(_tracked_files())
    leaked = [f for f in UNTRACKABLE_RUNTIME_FILES if f in tracked]
    assert not leaked, f"runtime data files must stay untracked: {leaked}"


def test_runtime_data_files_are_gitignored():
    # Ask Git itself so anchored paths, globs, and negation rules are handled
    # the same way they will be during a future `git add`.
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "check-ignore", "--no-index", *UNTRACKABLE_RUNTIME_FILES],
        capture_output=True,
        text=True,
        check=False,
    )
    ignored = set(result.stdout.splitlines())
    missing = [f for f in UNTRACKABLE_RUNTIME_FILES if f not in ignored]
    assert not missing, f"add runtime data files to .gitignore: {missing}"


def test_no_forbidden_credential_files_tracked():
    tracked = _tracked_files()
    leaked = [
        f
        for f in tracked
        if any(p in f for p in FORBIDDEN_TRACKED_PATTERNS) and not f.endswith(".example")
    ]
    assert not leaked, f"credential-shaped files must never be tracked: {leaked}"
