docker-compose -f .docker/docker-compose.yml -f .docker/docker-compose.prod.yml build
docker-compose -f .docker/docker-compose.yml -f .docker/docker-compose.prod.yml down
docker-compose -f .docker/docker-compose.yml -f .docker/docker-compose.prod.yml up -d || exit 1

# The viewer builds and publishes the site, then exits. Fail the deploy if it failed.
if [ "$(docker wait congress_viewer_app)" != "0" ]; then
    docker logs --tail 50 congress_viewer_app
    echo "The frontend build failed, so the previous version is still live"
    exit 1
fi
