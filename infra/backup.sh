#!/bin/bash
# Backup of the files and of PostgreSQL to a bucket of MinIO, or of another S3 storage. See "Backup" in README.md.
#
#   schedule         once a day after BACKUP_TIME, for ever
#   now              one backup at once
#   list             the backups that can be restored
#   restore          the same list
#   restore <name>   the state of this backup, or of the "latest" one
#
# In the bucket:
#   database/<name>.dump   PostgreSQL, one for each backup
#   files/                 the files as they were at the last backup
#   deleted/<name>/        what this backup has removed from files/, or replaced there
set -euo pipefail

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
TIME="${BACKUP_TIME:-02:30}"
FAILED=/tmp/backup-failed # its presence makes the container unhealthy
DUMP=/tmp/meadas.dump
NAME_FORMAT='+%Y-%m-%dT%H%M%S'

log() { echo "$(date '+%F %T') $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

setup() {
  local name
  for name in BACKUP_S3_ENDPOINT BACKUP_S3_BUCKET BACKUP_S3_ACCESS_KEY BACKUP_S3_SECRET_KEY; do
    [[ -n "${!name:-}" ]] || fail "Set $name in .env, see Backup in README.md."
  done
  [[ "$TIME" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || fail "BACKUP_TIME has to look like 02:30, not $TIME."
  [[ "$KEEP_DAYS" =~ ^[1-9][0-9]*$ ]] || fail "BACKUP_KEEP_DAYS has to be a number of days from 1."
  [[ -z "${TZ:-}" || -f "/usr/share/zoneinfo/$TZ" ]] || fail "BACKUP_TIMEZONE is not known: $TZ. An example is Europe/Berlin."

  # The usual certificates, and that of the company
  cat /etc/ssl/certs/ca-certificates.crt /etc/company-ca.crt > /tmp/ca.crt
  export SSL_CERT_FILE=/tmp/ca.crt

  # rclone without a file for its settings, so the keys are never on a disk
  export RCLONE_CONFIG=/dev/null RCLONE_CONFIG_STORE_TYPE=s3 RCLONE_CONFIG_STORE_PROVIDER=Minio
  export RCLONE_CONFIG_STORE_ENDPOINT="$BACKUP_S3_ENDPOINT" RCLONE_CONFIG_STORE_REGION="${BACKUP_S3_REGION:-us-east-1}"
  export RCLONE_CONFIG_STORE_ACCESS_KEY_ID="$BACKUP_S3_ACCESS_KEY"
  export RCLONE_CONFIG_STORE_SECRET_ACCESS_KEY="$BACKUP_S3_SECRET_KEY"
  export RCLONE_CONFIG_STORE_NO_CHECK_BUCKET=true # the key needs no right to create buckets
  STORE="store:$BACKUP_S3_BUCKET"
}

# Names of all backups, the oldest first. A bucket that cannot be reached is an error, not an empty list,
# and soon: with all of its usual tries, rclone needs minutes for it.
backups() {
  local found
  found="$(rclone lsf "$STORE" --recursive --files-only --include '/database/*.dump' \
    --contimeout 10s --low-level-retries 2 --retries 1)" || return 1
  sed -nE 's|^database/(.*)\.dump$|\1|p' <<< "$found" | sort
}

# Names of the backups that have moved something to deleted/
removals() {
  local found
  found="$(rclone lsf "$STORE" --recursive --dirs-only --max-depth 2 --include '/deleted/*/**')" || return 1
  sed -nE 's|^deleted/([^/]+)/$|\1|p' <<< "$found" | sort
}

# Unfinished uploads and temporary files are of no use in a backup.
save_files() {
  rclone "$1" /data "$STORE/files" --exclude '/tmp/**' --exclude '/uploads-tmp/**' \
    --backup-dir "$STORE/deleted/$2" --stats 5m --stats-one-line --stats-log-level NOTICE
}

backup() {
  local name oldest old names
  name="$(date "$NAME_FORMAT")"
  log "Backup $name starts"
  # Without the folders of the tool, this is the wrong disk, or one that is not mounted.
  [[ -d /data/originals ]] || fail "There are no recordings in /data. Check DATA_PATH."
  backups > /dev/null || fail "The bucket cannot be read."

  # People can work meanwhile. The database is saved between the files that are there before and those that
  # are new since then, so that each file that it knows is in the backup.
  save_files sync "$name"
  pg_dump --format=custom --file="$DUMP"
  pg_restore --list "$DUMP" > /dev/null # can be read
  save_files copy "$name"
  # Last, so a backup that is in the list is complete
  rclone copyto "$DUMP" "$STORE/database/$name.dump"
  rm -f "$DUMP"

  oldest="$(date -d "@$(($(date +%s) - KEEP_DAYS * 86400))" "$NAME_FORMAT")"
  names="$(backups)"
  for old in $names; do
    if [[ "$old" < "$oldest" ]]; then rclone deletefile "$STORE/database/$old.dump"; fi
  done
  names="$(removals)"
  for old in $names; do
    if [[ "$old" < "$oldest" ]]; then rclone delete "$STORE/deleted/$old"; fi
  done
  log "Backup $name is complete"
}

now() {
  exec 9> /tmp/backup.lock
  flock -n 9 || fail "Another backup is running."
  # Not "if backup": bash would then go on after an error inside.
  trap 'touch "$FAILED"; log "ERROR: The backup is not complete." >&2' EXIT
  backup
  trap - EXIT
  rm -f "$FAILED"
}

schedule() {
  local names
  trap 'exit 0' TERM INT
  log "One backup a day after $TIME (${TZ:-UTC}), kept for $KEEP_DAYS days"
  while true; do
    if [[ ! "$(date +%H:%M)" < "$TIME" ]]; then
      # The bucket knows whether today is done, also after a restart or a night when the PC was off.
      if ! names="$(backups)"; then
        touch "$FAILED"
        log "ERROR: The bucket cannot be read. Next try in 15 minutes." >&2
        sleep 900 & wait $!
        continue
      elif ! grep -q "^$(date +%F)T" <<< "$names"; then
        "$0" now & wait $! || { log "Next try in 15 minutes." >&2; sleep 900 & wait $!; continue; }
      fi
    fi
    sleep 30 & wait $!
  done
}

restore() {
  local name="$1" names removed newer
  names="$(backups)" || fail "The bucket cannot be read."
  [[ "$name" != latest ]] || name="$(tail -n 1 <<< "$names")"
  [[ -n "$name" ]] && grep -qxF -- "$name" <<< "$names" || fail "There is no backup $name. See: docker compose run --rm restore"
  [[ "$(psql -d postgres -tAc "SELECT count(*) FROM pg_stat_activity WHERE datname = '$PGDATABASE'")" = 0 ]] \
    || fail "Meadas is still running. Stop it first: docker compose stop"

  log "Restoring $name: database"
  rclone copyto "$STORE/database/$name.dump" "$DUMP"
  # Into a new database first, so a damaged backup leaves the present one alone
  dropdb --maintenance-db=postgres --if-exists "${PGDATABASE}_restore"
  createdb --maintenance-db=postgres "${PGDATABASE}_restore"
  pg_restore --exit-on-error --no-owner --dbname="${PGDATABASE}_restore" "$DUMP"
  rm -f "$DUMP"

  log "Restoring $name: files"
  rclone copy "$STORE/files" /data --stats 5m --stats-one-line --stats-log-level NOTICE
  # Back in time: what later backups have removed or replaced, the oldest last
  removed="$(removals)"
  for newer in $(sort -r <<< "$removed"); do
    if [[ "$newer" > "$name" ]]; then rclone copy "$STORE/deleted/$newer" /data; fi
  done

  dropdb --maintenance-db=postgres --if-exists "$PGDATABASE"
  psql -d postgres -qc "ALTER DATABASE \"${PGDATABASE}_restore\" RENAME TO \"$PGDATABASE\""
  log "Restored $name. Start Meadas: docker compose up -d"
}

case "${1:-}" in
  schedule | now) setup; "$1" ;;
  list) setup; backups ;;
  restore)
    setup
    if [[ -n "${2:-}" ]]; then restore "$2"; exit; fi
    echo "Backups:"; backups
    echo "Choose one: docker compose run --rm restore <name>, or latest" ;;
  *) echo "Use: schedule, now, list, or restore <name>" >&2; exit 2 ;;
esac
