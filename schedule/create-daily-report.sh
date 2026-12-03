#!/usr/bin/env bash
# Schedule the "summarise my notes" skill every morning at 7:00.
# It starts with local delivery (the report is written to a file), so you can
# prove the schedule works before Telegram is set up.
#
#   bash schedule/create-daily-report.sh               # notes = ./sample-notes
#   NOTES_DIR=~/Documents/notes bash schedule/create-daily-report.sh
#
# Then:
#   hermes cron run daily-notes-report     # fire it once right now
#   cat reports/daily-notes-brief.md       # the report
#   hermes cron edit daily-notes-report --deliver telegram   # after Telegram setup
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
NOTES_DIR="$(cd "${NOTES_DIR:-$REPO/sample-notes}" && pwd)"
SCHEDULE="${SCHEDULE:-0 7 * * *}"   # cron syntax: minute hour day month weekday
mkdir -p "$REPO/reports"

hermes cron create "$SCHEDULE" \
  "Use the summarise-notes skill on the folder $NOTES_DIR. Save the brief to $REPO/reports/daily-notes-brief.md, then reply with the brief." \
  --skill summarise-notes \
  --name daily-notes-report \
  --deliver local \
  --workdir "$REPO"

hermes cron list
