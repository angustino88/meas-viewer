#!/bin/bash
# Backup of the files and of PostgreSQL to a bucket of MinIO, or of another S3 storage. See "Backup" in README.md.
#
#   schedule         at the times of BACKUP_SCHEDULE, for ever
#   now              one backup at once
#   list             the backups that can be restored
#   restore          the same list
#   restore <name>   the state of this backup, or of the "latest" one
#
# In the bucket, where <name> is the time in UTC:
#   database/<name>.dump   PostgreSQL, one for each backup
#   files/                 the files as they were at the last backup
#   deleted/<name>/        what this backup has removed from files/, or replaced there
set -euo pipefail

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
SCHEDULE="${BACKUP_SCHEDULE:-30 2 * * *}"
FAILED=/tmp/backup-failed # its presence makes the container unhealthy
DUMP=/tmp/meadas.dump
NAME_FORMAT='+%Y-%m-%dT%H%M%SZ' # in UTC, so the order is right when the clocks go back

log() { echo "$(date '+%F %T') $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

# Tells the administrators in the tool how the last backup went, see backend/app/services/server_state.py. An empty
# text says that it is complete. The backup itself never fails because of this, for example before the first update
# with this table.
report() {
  local from next=NULL
  if [[ -z "$1" ]] && (read_schedule) 2> /dev/null; then # "now" also works with a wrong schedule
    read_schedule
    from="$(minute)"
    if find_time "$from" $((from + 31 * 86400)); then next="to_timestamp($FOUND)"; fi
  fi
  # A failure leaves the time of the last complete backup as it was.
  PGCONNECT_TIMEOUT=10 psql -q -v ON_ERROR_STOP=1 -v error="$1" > /dev/null <<SQL || log "The result was not saved for the administrators." >&2
INSERT INTO server_signs (part, at, error, next_at) VALUES ('backup', now(), :'error', $next)
ON CONFLICT (part) DO UPDATE SET at = CASE WHEN excluded.error = '' THEN excluded.at ELSE server_signs.at END,
  error = excluded.error, next_at = excluded.next_at;
SQL
}

setup() {
  local name
  for name in BACKUP_S3_ENDPOINT BACKUP_S3_BUCKET BACKUP_S3_ACCESS_KEY BACKUP_S3_SECRET_KEY; do
    [[ -n "${!name:-}" ]] || fail "Set $name in .env, see Backup in README.md."
  done
  [[ "$KEEP_DAYS" =~ ^[1-9][0-9]*$ ]] || fail "BACKUP_KEEP_DAYS has to be a number of days from 1."
  [[ -z "${TZ:-}" || -f "/usr/share/zoneinfo/$TZ" ]] || fail "BACKUP_TIMEZONE is not known: $TZ. An example is Europe/Berlin."

  # The usual certificates, and the one in ROOT_CA_FILE
  cat /etc/ssl/certs/ca-certificates.crt /etc/root-ca.crt > /tmp/ca.crt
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
  name="$(date -u "$NAME_FORMAT")"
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

  oldest="$(date -u -d "@$(($(date +%s) - KEEP_DAYS * 86400))" "$NAME_FORMAT")"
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
  trap 'touch "$FAILED"; log "ERROR: The backup is not complete." >&2; report "The last backup is not complete."' EXIT
  backup
  trap - EXIT
  rm -f "$FAILED"
  report ""
}

# One field of a cron expression: expand <array> <text> <lowest> <highest>. Sets array[x]=1 for each x that is meant.
expand() {
  local -n chosen="$1"
  local text="$2" low="$3" high="$4" part from to step i parts
  chosen=()
  [[ "$text" =~ ^[^,]+(,[^,]+)*$ ]] || return 1
  IFS=, read -ra parts <<< "$text"
  for part in "${parts[@]}"; do
    [[ "$part" =~ ^(\*|([0-9]{1,2})(-([0-9]{1,2}))?)(/([0-9]{1,2}))?$ ]] || return 1
    from="${BASH_REMATCH[2]:-$low}" to="${BASH_REMATCH[4]}" step="${BASH_REMATCH[6]:-1}"
    # 5 is only 5, but 5/10 begins at 5 and goes on to the end
    [[ -n "$to" ]] || if [[ "$part" == */* || "$part" == '*' ]]; then to="$high"; else to="$from"; fi
    from=$((10#$from)) to=$((10#$to)) step=$((10#$step))
    ((from >= low && to <= high && from <= to && step >= 1)) || return 1
    for ((i = from; i <= to; i += step)); do chosen[i]=1; done
  done
}

read_schedule() {
  local fields
  read -ra fields <<< "$SCHEDULE"
  [[ ${#fields[@]} = 5 ]] && expand MINUTES "${fields[0]}" 0 59 && expand HOURS "${fields[1]}" 0 23 \
    && expand DAYS "${fields[2]}" 1 31 && expand MONTHS "${fields[3]}" 1 12 && expand WEEKDAYS "${fields[4]}" 0 7 \
    || fail "BACKUP_SCHEDULE is not a cron expression: $SCHEDULE. An example for every 2 hours is 0 */2 * * *"
  if [[ -n "${WEEKDAYS[7]:-}" ]]; then WEEKDAYS[0]=1; fi # both are Sunday
  # As in cron: with a day of the month and a day of the week, one of them is enough.
  EITHER_DAY=""
  if [[ "${fields[2]}" != \** && "${fields[4]}" != \** ]]; then EITHER_DAY=1; fi
}

# Whether the schedule has a backup in this minute, in seconds since 1970
is_time() {
  local now minute hour day month weekday
  printf -v now '%(%M %H %d %m %w)T' "$1"
  read -r minute hour day month weekday <<< "$now"
  [[ -n "${MINUTES[10#$minute]:-}" && -n "${HOURS[10#$hour]:-}" && -n "${MONTHS[10#$month]:-}" ]] || return 1
  if [[ -n "$EITHER_DAY" ]]; then
    [[ -n "${DAYS[10#$day]:-}${WEEKDAYS[weekday]:-}" ]]
  else
    [[ -n "${DAYS[10#$day]:-}" && -n "${WEEKDAYS[weekday]:-}" ]]
  fi
}

# The first time of the schedule after $1 and not after $2, in FOUND. Both are full minutes.
find_time() {
  for ((FOUND = $1 + 60; FOUND <= $2; FOUND += 60)); do
    if is_time "$FOUND"; then return 0; fi
  done
  return 1
}

minute() { echo $(($(date +%s) / 60 * 60)); }

log_next() {
  local from
  from="$(minute)"
  if find_time "$from" $((from + 31 * 86400)); then
    log "Next backup: $(date -d "@$FOUND" '+%F %H:%M')"
  else
    log "The schedule has no backup in the next 31 days. Check BACKUP_SCHEDULE."
  fi
}

schedule() {
  local names last done_until
  trap 'exit 0' TERM INT
  read_schedule
  log "Schedule: $SCHEDULE (${TZ:-UTC}), kept for $KEEP_DAYS days"

  # The bucket knows the last backup, so one that was missed while the PC was off is made up for.
  until names="$(backups)"; do
    touch "$FAILED"
    log "ERROR: The bucket cannot be read. Next try in 15 minutes." >&2
    report "The bucket for the backups cannot be read."
    sleep 900 & wait $!
  done
  last="$(tail -n 1 <<< "$names")"
  done_until=0
  if [[ "$last" =~ ^([0-9-]{10})T([0-9]{2})([0-9]{2})[0-9]{2}Z$ ]]; then
    done_until="$(date -u -d "${BASH_REMATCH[1]} ${BASH_REMATCH[2]}:${BASH_REMATCH[3]}:00" +%s)"
  fi
  # The first backup, and one after a long time, do not wait for the schedule.
  if ((done_until < $(minute) - 31 * 86400)); then log "There is no backup of the last 31 days"; done_until=0; else log_next; fi

  while true; do
    if ((done_until == 0)) || find_time "$done_until" "$(minute)"; then
      "$0" now & wait $! || { log "Next try in 15 minutes." >&2; sleep 900 & wait $!; continue; }
      log_next
    fi
    # What the schedule wanted during a long backup is left out.
    done_until="$(minute)"
    sleep 20 & wait $!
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
    echo "Backups, with the time in UTC:"; backups
    echo "Choose one: docker compose run --rm restore <name>, or latest" ;;
  *) echo "Use: schedule, now, list, or restore <name>" >&2; exit 2 ;;
esac
