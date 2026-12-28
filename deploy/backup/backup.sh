#!/bin/sh
# Daily backup: downloads a full database dump from the hub and stores it
# locally. Run daily — the Render free PostgreSQL expires 30 days after
# creation, so this file is the only thing standing between you and data loss.
#
# Usage: HUB_URL=https://hub-backend-xxxx.onrender.com \
#        BACKUP_TOKEN=... ./deploy/backup/backup.sh
# The Muse Agent does this automatically every day at 03:00 (see
# muse-agent/agent.py); this script is the manual equivalent.
set -eu
HUB_URL="${HUB_URL:?set HUB_URL}"
BACKUP_TOKEN="${BACKUP_TOKEN:?set BACKUP_TOKEN}"
OUT_DIR="${OUT_DIR:-$(dirname "$0")}"
mkdir -p "$OUT_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$OUT_DIR/hub-backup-$STAMP.sql"
curl -fsSL -X POST "$HUB_URL/api/admin/backup" -H "X-Backup-Token: $BACKUP_TOKEN" -o "$OUT"
echo "backup saved: $OUT ($(wc -c < "$OUT") bytes)"
# keep the last 14 backups
ls -t "$OUT_DIR"/hub-backup-* 2>/dev/null | tail -n +15 | xargs -r rm --
echo "retention: kept last 14 backups"
