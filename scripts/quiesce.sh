#!/usr/bin/env bash
# Consistent SQLite snapshot, for the nightly restic run (BUILD_SPEC §10).
#
# `daily_home_backup.sh` copies files live, and the database runs in WAL mode --
# so the app.db it captures is a torn copy often enough to matter. `.backup`
# takes a proper snapshot through SQLite itself, into a file that sits inside the
# same tree the backup is about to walk.
#
# The container ships `sqlite3` for exactly this. Running it in there rather than
# on the host also means the dump is written by the same uid that owns the data.
#
# Restore reads data/backup/app.db, NOT the live data/app.db beside it -- see the
# runbook in README.md.
set -uo pipefail

CONTAINER=health
DEST=/data/backup/app.db

if ! docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null | grep -q true; then
    # A stopped container has already quiesced the database, so the live file the
    # snapshot picks up is consistent on its own. Nothing to do, and this is not
    # a failure.
    echo "quiesce: $CONTAINER is not running; the live database is already consistent"
    exit 0
fi

if ! docker exec "$CONTAINER" sh -c \
    "mkdir -p $(dirname $DEST) && sqlite3 /data/app.db \".backup $DEST\""; then
    # Deliberately non-fatal: last night's dump is still in the tree, and losing
    # the whole home backup over one database would be the worse outcome. The
    # caller logs the failure.
    echo "quiesce: FAILED to snapshot $CONTAINER's database" >&2
    exit 1
fi

echo "quiesce: wrote $DEST"
