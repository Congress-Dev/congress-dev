#!/bin/bash
# Imports the Congressional Record days that aren't in the database yet. It runs
# inside the deployed FastAPI container, so it uses the current code and database
# settings. A day that fails is tried again on the next run.
#
# Scheduled on the web server, in mustyoshi's crontab (times are UTC there):
#   30 12 * * * bash /home/mustyoshi/Github/congress-dev/scripts/import_record.sh >> /home/mustyoshi/import_record.log 2>&1

exec docker exec congress_parser_fastapi \
    python3 -m congress_parser.importers.congressional_record
