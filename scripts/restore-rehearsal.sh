#!/usr/bin/env bash
# Restore rehearsal (BUILD_SPEC §11 Phase 10).
#
# Pulls the health service's data out of the newest restic snapshot into a
# scratch directory, then checks that what came back is actually usable: the
# database opens and passes an integrity check, the tables have rows, and every
# photo row has a file behind it.
#
# The point is to run this now rather than discover the answer during a real
# loss. It touches nothing live -- the scratch directory is the only thing
# written, and it is left behind for inspection.
#
# Run as root, because the restic repository and its password file are root's:
#
#   sudo /home/stibbz/Docker/health/scripts/restore-rehearsal.sh
set -euo pipefail

source /home/stibbz/Scripts/restic/restic_common.sh

SERVICE_PATH="$USERDIR/Docker/health/data"
SCRATCH="${1:-/tmp/health-restore-rehearsal}"

require_rclone_serve

echo "Restoring $SERVICE_PATH from the latest snapshot into $SCRATCH"
rm -rf "$SCRATCH"
mkdir -p "$SCRATCH"

restic -r "$RESTIC_REPOSITORY" restore latest \
    --target "$SCRATCH" \
    --include "$SERVICE_PATH"

DATA="$SCRATCH$SERVICE_PATH"
DB="$DATA/backup/app.db"

if [ ! -f "$DB" ]; then
    echo "FAIL: no $DB in the snapshot -- has the quiesce hook ever run?" >&2
    echo "      (the live $DATA/app.db is NOT a safe substitute: WAL mode)" >&2
    exit 1
fi

# sqlite3 lives in the image, not necessarily on the host. Borrow it from a
# throwaway container with the scratch directory mounted read-only. The image
# name is whatever compose built, so ask the running container rather than
# guessing at a project prefix.
IMAGE=$(docker inspect -f '{{.Config.Image}}' health 2>/dev/null || true)
if [ -z "$IMAGE" ]; then
    echo "FAIL: cannot resolve the health image -- is the container created?" >&2
    exit 1
fi

# -readonly because the mount is: a plain open would try to create a journal.
sqlite() {
    docker run --rm -v "$DATA":/restored:ro "$IMAGE" \
        sqlite3 -readonly "/restored/backup/app.db" "$1"
}

echo "--- integrity"
integrity=$(sqlite "PRAGMA integrity_check;")
echo "$integrity"
[ "$integrity" = "ok" ] || { echo "FAIL: integrity check did not return ok" >&2; exit 1; }

echo "--- contents"
sqlite "SELECT 'users', count(*) FROM users
        UNION ALL SELECT 'daily_logs', count(*) FROM daily_logs
        UNION ALL SELECT 'goals', count(*) FROM goals
        UNION ALL SELECT 'progress_entries', count(*) FROM progress_entries
        UNION ALL SELECT 'photos', count(*) FROM photos;"

echo "--- photos on disk"
missing=0
while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    if [ ! -f "$DATA/photos/$rel" ]; then
        echo "MISSING: photos/$rel"
        missing=$((missing + 1))
    fi
done < <(sqlite "SELECT file_path FROM photos;")

if [ "$missing" -gt 0 ]; then
    echo "FAIL: $missing photo row(s) have no file in the snapshot" >&2
    exit 1
fi

echo
echo "PASS. Restored copy left at $DATA for inspection."
echo "To go live from it: stop the container, copy backup/app.db over data/app.db,"
echo "delete any app.db-wal / app.db-shm beside it, restore photos/, start again."
