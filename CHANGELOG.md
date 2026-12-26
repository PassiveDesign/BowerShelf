# Changelog

## 0.2.0

The web app.

- Sign-in, home, collection with search and filters, title pages, adding and editing by hand.
- Copies with owners, locations and prices; photos; wishlists with a mark hidden from the list's owner.
- A bin with undo, kept 30 days. Moving many copies at once.
- Request bodies and every text field are limited; unusable text is refused.
- Unraid template and an HTTPS guide.
- Changed: `owner`, `location_id` and copy filters on `GET /api/v1/titles` must now be met by one and the
  same copy.
- Photos are saved without their colour profile, so wide-colour phone photos can look slightly different.

## 0.1.0

The foundation. API only.

- Container running as a chosen user, with a health check.
- Accounts with a one-time setup code, sessions, cross-site protection and a sign-in limit.
- Titles, copies and locations, with version checks and history.
- A paged sync feed.
- Categories as code modules: vinyl records and Magic cards, entered by hand.
