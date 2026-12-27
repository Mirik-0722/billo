#!/bin/bash
# Billo "backup" service (Coolify): one backup of the panel and of every firm each night
# (scripts/saas/backup-all.sh) into /var/lib/billo/backups.
#
# BILLO_BACKUP_AT         time of day, HH:MM in the time zone of the container (TZ), default 03:30
# BILLO_BACKUP_KEEP_DAYS  0 keeps everything; N removes nightly backups older than N days,
#                         never the newest one of a firm
# The volume is on the same disk as the databases: copy it to another machine as well.
set -uo pipefail
AT="${BILLO_BACKUP_AT:-03:30}"
[[ "$AT" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || { echo "error: BILLO_BACKUP_AT must be HH:MM" >&2; exit 1; }
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }
while true; do
    now="$(date +%s)"
    next="$(date -d "today $AT" +%s)"
    (( next <= now )) && next="$(date -d "tomorrow $AT" +%s)"
    say "next backup at $(date -d "@$next" '+%Y-%m-%d %H:%M')"
    sleep "$(( next - now ))"
    say "backup started"
    /opt/billo/scripts/saas/backup-all.sh && say "backup finished" || say "backup finished WITH FAILURES"
done
