# Upgrading

## From 1.5.0 to 1.6.0

BowerShelf backs up by itself before it changes the database, and does not start if that fails: the log says why,
and nothing has been changed. A table and some columns are added for app keys; no record that is there is altered.
With Compose, change the image tag in `docker-compose.yml` to `1.6.0`, then:

<!-- check: upgrade -->
```sh
docker compose pull && docker compose up -d
```

On Unraid, use the Docker tab's own update.

On a phone, reload when the app says **A new version is ready**. Until it does, the old app goes on working, and
what it has added uploads.

**1.5.0 cannot open the database afterwards.** To go back, first let every phone upload what waits, then see
"Going back" below.

## From 1.4.0 to 1.5.0

Upgrade straight to 1.6.0, as above. The video game CSV has the new columns **Steam ID** and **Digital from**, and
Video games have a **Digital from** filter. **1.4.0 cannot open the database afterwards.**

## From 1.3.0 to 1.4.0

Upgrade straight to 1.6.0, as above. Covers that an earlier version gave up on, perhaps only because a service was
away, are looked for once more. BoardGameGeek pictures disappear from pages unless `BOWERSHELF_STORE_COVERS`
includes `bgg`.

## From 1.2.0 to 1.3.0

Upgrade straight to 1.6.0, as above. Old bookmarks still work.

## From 1.1.0 to 1.2.0

Upgrade straight to 1.6.0, as above; what follows also happens on the way.

BowerShelf backs up by itself before it changes the database, and does not start if that fails: the log
says why, and nothing has been changed.

**1.1.0 cannot open the database afterwards.** See "Going back" below.

Records and CDs that have no cover are looked for once more in the background, the album's cover included.
Covers of books and board games stay off until you switch them on with `BOWERSHELF_STORE_COVERS` (see the
README).

## From 1.0.0 to 1.1.0

Upgrade straight to 1.6.0, as above. **1.0.0 cannot open the database afterwards.**

## From 0.4.x or 0.5.0 to 1.0.0

BowerShelf backs up by itself before it changes the database, and does not start if that fails: the log
says why, and nothing has been changed. With many photos the first start takes longer, and the container
shows as starting until it is done.

Upgrade straight to 1.6.0, as above. **0.4.x and 0.5.0 cannot open the database afterwards.**

If the log says a cover is missing on the server, start your old version again, edit that title, clear its
**Discogs ID**, **Scryfall ID**, **Open Library ID** or **BoardGameGeek ID** and save, then start the new one.
You can type the ID back afterwards.

## Going back

This stops BowerShelf and puts back the backup that was made before the upgrade:

<!-- check: go-back -->
```sh
docker stop bowershelf && docker run --rm --volumes-from bowershelf "$(docker inspect -f '{{.Image}}' bowershelf)" restore before-upgrade
```

Then set the image to the version you came from, such as `1.5.0`, and start it. What was added since the
upgrade is lost.
