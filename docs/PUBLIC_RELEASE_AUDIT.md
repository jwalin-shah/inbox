# Local database hygiene

On December 12, 2026, a review found that Git tracked
`state/connector_state.db` and lacked ignore rules for two local stores,
`.inbox_identity_links.sqlite3` and `.inbox_people.sqlite3`.
These databases can contain sync cursors, identity links and contacts.

The cleanup removes the connector database from the Git index and ignores
all three paths, including SQLite journal, WAL and shared-memory files.
Removing a file from the current tree leaves prior commits intact.

## Before updating an existing installation

Stop local writers and back up your state directory outside the checkout.
Git may delete an unchanged tracked database on update or refuse to update
a locally modified file. Keep the backup until you verify your local state.

## Verification

Run `uv run pytest tests/test_public_repo_hygiene.py -q --no-cov`.
The tests check tracked filenames and Git ignore rules. They cannot detect
sensitive content embedded in source or establish that prior commits are clean.
