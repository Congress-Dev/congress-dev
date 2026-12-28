#!/bin/bash
# Builds the production site, then publishes it to the folder mounted at LIVE.
# LIVE isn't touched until the build has succeeded, so the site stays up while
# building and keeps the previous version if the build fails.
set -euo pipefail

LIVE=${LIVE:-/usr/src/app/live}
STAGED=$(mktemp -d)

BUILD_PATH="$STAGED" yarn build
test -s "$STAGED/index.html"

# index.html refers to the other files, so it goes last and in one step
tar -C "$STAGED" --exclude=./index.html -cf - . | tar -C "$LIVE" --no-overwrite-dir -xf -
cp "$STAGED/index.html" "$LIVE/.index.html.new"
mv -f "$LIVE/.index.html.new" "$LIVE/index.html"

# Remove what the previous build left behind
cd "$LIVE"
find . -type f -print0 | while IFS= read -r -d '' file; do
    if [ ! -e "$STAGED/$file" ]; then
        rm -f -- "$file"
    fi
done
find . -mindepth 1 -type d -empty -delete

echo "Published to $LIVE"
