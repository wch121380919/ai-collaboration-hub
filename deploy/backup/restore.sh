#!/bin/sh
# Restore a backup into a database.
# Usage (PostgreSQL): DATABASE_URL=postgres://user:pass@host:5432/hub \
#                     ./deploy/backup/restore.sh deploy/backup/hub-backup-YYYYMMDD-HHMMSS.sql
# Usage (local SQLite dev db): ./deploy/backup/restore.sh hub-backup-*.db
# WARNING: restore OVERWRITES the target database. Stop the backend first.
set -eu
FILE="${1:?usage: restore.sh <backup-file>}"
case "$FILE" in
  *.sql)
    DATABASE_URL="${DATABASE_URL:?set DATABASE_URL for a .sql restore}"
    psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$FILE"
    echo "restored $FILE into $DATABASE_URL"
    ;;
  *.db)
    DEST="${SQLITE_PATH:-./hub.db}"
    cp "$FILE" "$DEST"
    echo "restored $FILE to $DEST"
    ;;
  *)
    echo "unknown backup type: $FILE" >&2
    exit 1
    ;;
esac
