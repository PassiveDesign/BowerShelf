# Upgrading

## From 1.0.0 to 1.1.0

BowerShelf backs up by itself before it changes the database, and does not start if that fails: the log
says why, and nothing has been changed.

**1.0.0 cannot open the database afterwards.** See "Going back" below.

With Compose, change the image tag in `docker-compose.yml` to `1.1.0`, then:

<!-- check: upgrade -->
```sh
docker compose pull && docker compose up -d
```

On Unraid, use the Docker tab's own update.

## From 0.4.x or 0.5.0 to 1.0.0

BowerShelf backs up by itself before it changes the database, and does not start if that fails: the log
says why, and nothing has been changed. With many photos the first start takes longer, and the container
shows as starting until it is done.

Upgrade straight to 1.1.0, as above. **0.4.x and 0.5.0 cannot open the database afterwards.**

If the log says a cover is missing on the server, start your old version again, edit that title, clear its
**Discogs ID**, **Scryfall ID**, **Open Library ID** or **BoardGameGeek ID** and save, then start the new one.
You can type the ID back afterwards.

## Going back

This stops BowerShelf and puts back the backup that was made before the upgrade:

<!-- check: go-back -->
```sh
docker stop bowershelf && docker run --rm --volumes-from bowershelf "$(docker inspect -f '{{.Image}}' bowershelf)" restore before-upgrade
```

Then set the image to the version you came from, such as `1.0.0`, and start it. What was added since the
upgrade is lost.
