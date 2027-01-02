#!/bin/bash
# Nightly import of bills and what belongs to them, on the parser server
# (parser.congress.dev). It uses a checkout of its own, which it updates to master
# first, so merged changes are used the same night.
#
# Scheduled in mustyoshi's crontab (times are UTC there):
#   0 7 * * * bash /home/mustyoshi/congress-import/scripts/import.sh >> /home/mustyoshi/import.log 2>&1
#
# Settings come from ~/congress-import.env: db_host, db_user, db_pass, db_table,
# CONGRESS_API_KEY and DISCORD_WEBHOOK. Keep them out of this file, the repository is
# public.
#
# backend/.sources needs BioguideProfiles.zip, which can't be downloaded by a script. The
# other legislator files there are updated before each run.
#
# New US Code releases are only imported if the folder ~/usc-archives exists. Their
# archives (108 MB each) are kept there. The first time, this imports every release that
# is still available, which takes about 600 MB of the database each.

ENV_FILE="$HOME/congress-import.env"
IMAGE=congress_import
USC_ARCHIVES="$HOME/usc-archives"

# In a function, so that updating this file doesn't affect the run in progress
main() {
    cd "$(dirname "$0")/.." || exit 1

    exec 9> "$HOME/congress-import.lock"
    if ! flock -n 9; then
        echo "The previous import is still running"
        exit 1
    fi

    echo "=== $(date -u) import started"
    git pull -q --ff-only || echo "Could not update, using $(git log -1 --format=%h)"
    download_members
    docker build -q -t "$IMAGE" -f backend/.docker/Dockerfile backend || exit 1

    # Before the bills, because new bills are compared with the latest release
    [ -d "$USC_ARCHIVES" ] && run releases --all
    run bills
    run bioguide
    run committee_members
    run sponsors
    run sections
    run actions
    run votes
    run statuses
    run cleanup
    echo "=== $(date -u) import finished"

    # Only does something for tasks that are turned on in the admin pages. It can take
    # days, so it has a lock of its own and the next import does not wait for it.
    exec 9>&-
    exec 8> "$HOME/congress-prompts.lock"
    flock -n 8 || return
    run bill_embeddings
    run embeddings
    run prompts
}

# Keeps the previous copy of a file that can't be downloaded
download_members() {
    local site=https://unitedstates.github.io/congress-legislators
    local dir=backend/.sources
    while read -r name file; do
        curl -sf -m 120 -o "$dir/$file.new" "$site/$name" &&
            mv "$dir/$file.new" "$dir/$file" ||
            echo "Could not download $name, using the previous copy"
    done <<END
legislators-current.json legislators-current.json
legislators-historical.json legislators-historical.json
legislators-social-media.json legislators-social.json
END
}

run() {
    echo "=== $(date -u) $1"
    local volume=()
    [ -d "$USC_ARCHIVES" ] &&
        volume=(-v "$USC_ARCHIVES:/usc" --env USC_ARCHIVE_DIR=/usc)
    docker run --rm "${volume[@]}" --entrypoint python3 --env-file "$ENV_FILE" \
        --env PARSE_THREADS="${PARSE_THREADS:-12}" \
        "$IMAGE" -m "congress_parser.importers.$1" "${@:2}" ||
        echo "=== $1 failed"
}

main "$@"
exit
