#!/bin/bash
# Imports bill amendments that are new or have changed. It runs inside the deployed
# FastAPI container, so it uses the current code and database settings. Senate
# amendments get their text from the Congressional Record, so it runs after
# import_record.sh. Anything that fails is tried again on the next run.
#
# Scheduled on the web server, in mustyoshi's crontab (times are UTC there):
#   0 13 * * * bash /home/mustyoshi/Github/congress-dev/scripts/import_amendments.sh >> /home/mustyoshi/import_amendments.log 2>&1

exec docker exec congress_parser_fastapi \
    python3 -m congress_parser.importers.amendments
