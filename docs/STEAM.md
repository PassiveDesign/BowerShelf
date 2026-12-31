# Steam: what is fetched and kept

This is the statement for **Import from Steam**. BowerShelf is not affiliated with, or endorsed by, Valve.
Steam's data comes as is. It is for your own household's use, and only at the request of the person whose games
they are: everybody imports their own.

## What is asked

- **Steam** is asked for the games an account owns: each game's number and name, the minutes played and when it
  was last played. A custom name is first turned into Steam's id.
- **IGDB** is asked, by Steam's numbers, for the names and details of those games. It is told nothing about you.

## What is kept

The games, hours, last played dates and Steam's numbers for them, on your BowerShelf server only, in the country
where it stands. They are in its backups and exports, and both people who use the server see them. Your Steam
id, profile address or custom name is held in memory until the list has arrived, and is never stored or logged.
The key stays on the server: it is never sent to a browser.

## Game details must be public while importing

On Steam open your profile, **Edit Profile**, **Privacy Settings**, and set **Game details** to **Public**. It can
take a few minutes. If **Always keep my total playtime private** is ticked, untick it, or every game reads as
never played. You can set both back after the import.

Hidden details make Steam answer with no games at all. BowerShelf says so; it never takes it to mean that you
own nothing.

## What may be missing

It is reported, though not verified, that Steam gives the last played date only for the account that owns the
key. A second person then gets hours and no dates.

## Removing it

Delete the titles or copies as any other. A later import asks before bringing back what was deleted.
