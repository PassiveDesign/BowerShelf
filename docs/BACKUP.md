# Backup and restore

## What is backed up, and when

BowerShelf backs itself up every night at 03:30 (in `BOWERSHELF_TZ`), while it runs. A night that was
missed, because the server was off, is made up within a minute of the next start. It also makes one before
an upgrade changes the database, and does not start if that fails. **Back up now** under Settings makes one
at any time.

A backup holds the database (every record, the accounts and their passwords), the photos and the stored
covers. Each one is checked before it counts: the database must pass its own checks and every picture it
names must be there. A backup that did not finish is never listed.

The newest 14 are kept, of all kinds together. So pressing **Back up now** 14 times replaces two weeks of
nights. A picture that has not changed is stored once, however many backups use it.

**`/config/backups` is on the same disk as your data, so a dead disk takes both.** Copy it somewhere else.

The backups are not encrypted, and they hold the accounts. Only the user BowerShelf runs as can read them.

A backup is refused when a stored cover or photo is missing from the disk, and the message says what to do
about it.

Settings shows the last good backup and any failure. Home says when the last one failed or is more than two
days old.

## Copying the backups elsewhere

The commands on this page are for a container called `bowershelf`, which is what `docker-compose.yml` and
the Unraid template call it. `docker ps` shows the name of yours. Copy the whole folder: one dated folder
is not complete without the `pictures` folder beside it.

Into the folder you are in:

<!-- check: copy-out -->
```sh
mkdir -p bowershelf-backups && docker cp bowershelf:/config/backups/. bowershelf-backups/
```

On Unraid, give a folder on the array, because the terminal's own folder there is kept in memory:

<!-- check: copy-out-unraid -->
```sh
mkdir -p /mnt/user/backups/bowershelf && docker cp bowershelf:/config/backups/. /mnt/user/backups/bowershelf/
```

## Keeping them on another disk

Mount a folder of another disk on `/config/backups`. On Unraid: edit the container, **Add another Path**,
container path `/config/backups`. With Compose: add a line to `volumes`. The folder must belong to the user
BowerShelf runs as; the container sets that when it starts, where the file system allows it. A folder on
the Unraid array cannot be written while the array is stopped.

## Seeing the list

<!-- check: list -->
```sh
docker run --rm --volumes-from bowershelf "$(docker inspect -f '{{.Image}}' bowershelf)" backups
```

Newest first: name, time (UTC), size, titles and pictures. Damaged ones are listed after them.

## Restoring

This stops BowerShelf, restores the newest good backup and starts it again:

<!-- check: restore -->
```sh
docker stop bowershelf && docker run --rm --volumes-from bowershelf "$(docker inspect -f '{{.Image}}' bowershelf)" restore latest && docker start bowershelf
```

Any other backup: put its name in place of `latest`. `before-upgrade` is the one made before the last
upgrade.

The backup is checked in full first. If the restore fails, the container stays stopped and the message says
that nothing was changed; `docker start bowershelf` goes on with the old data. A restore that was cut off
half-way is finished by running it again: until then BowerShelf does not start.

## Restoring onto a new machine

Install BowerShelf, start it once, copy your folder of backups back, and restore with the command above.
To copy the folder back, from where `bowershelf-backups` is:

<!-- check: copy-back -->
```sh
docker cp bowershelf-backups/. bowershelf:/config/backups/
```

## Stored covers and backups

A backup holds every stored cover, those of books and board games too where you switched them on (see the
README). Removing covers does not reach into backups already made: they keep them until 14 newer ones exist.

## What comes back, and what does not

- Everything as it was when the backup was made. What was added on the server since is lost.
- Everyone has to sign in again, with the password they had then.
- App keys do not come back: make a new one for each program. A new key cannot change plays that an earlier key
  recorded; you can.
- Each phone makes a new copy of the collection. What waits on a phone to be uploaded is kept and uploaded.
  An addition that a phone had already uploaded after the backup, and has since forgotten, is lost. A copy
  waiting for a title that is gone is listed as not accepted, not lost.
- The data from before the restore stays in `/config/before-restore-…`. Remove that folder when you are
  satisfied.
