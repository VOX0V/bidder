# bidder 0.17

Web application that imports a bid package PDF into a shared database and shows it as a monthly
table and as a data table (one row per leg), with trip filters and a per-user trip selection panel.

- **Calendar tab** (home page): every month, one below the other, one column per day. Each trip is a band covering its days; bands are
  packed into as few lines as possible. Filters: minimum credit, maximum duty, destination, number of days, weekday, layover only,
  USA only. Click a band to see the trip (summary, legs, original text) and use the star to add it to your selection; selected
  trips are highlighted. The band text (`monthly.band`) and the way details open (`monthly.details`: `popup` or `panel`) are set
  in the fields YAML. Click a day in the header to mark it OFF (or ON again): the day is saved per user, shown in red, and every
  trip that touches an OFF day is hidden. A band is placed at the trip start date and covers as many days as the trip has.
- **Upload tab**: one row per leg; every row carries its trip, day and duty-period data. No filters. Click the star to add a trip
  to your selection. "Export xlsx" downloads every row with the same columns, labels and order (durations as Excel times, `[h]:mm`).
- **Selection tab**: your saved trips with total credit, block and duty, and a CSV export. Selections are stored per user
  (`users/<username>/<username>_bid.db`) and survive a purge or a new import (matched by trip ID and date).
- **Pairings**: one bar per pairing (days, operating dates, route, duty, credit, TAFB, per diems, deadhead badge); click a bar for the
  details day by day (legs, duty, hotel, layover). The High and Hide buttons at the right of each bar mark the pairing in the Monthly view
  (none pressed = Normal). Popup or panel and the deadhead prefixes are set in the `pairings` section of the fields YAML.
- **Filters bar**: saved per user. Pairings: max duty, report from, Hide DH, Hide donuts, sort and reset. Monthly: its own filters (credit, duty,
  destination, days, weekday, layover, USA). Changing the filters of one page keeps the saved values of the other.
- **Monthly target**: choose your position (CA or FO) in My account. The Target bar then shows Target (blocking average of the PDF +/- 2.5 h),
  Actual (credit of the selected pairings), Missing, and the duty hours and TAFB hours of the month (a pairing crossing a month limit counts
  its TAFB in proportion to its days inside the month). The Suggest button is removed from the page for now; the engine (`/api/suggest`, rules in
  `appdata/suggest.yml`) is kept.
- **Pay**: hourly rate per credit hour, tax rate and USD to CAD rate are set in My account. Each Pairings bar then shows the average pay per
  credit hour, duty hour, day and TAFB hour (net credit pay + per diems), each colored from red to green on its own scale, with filters (report hour,
  deadheads, donuts), a sort by any of the four values, and one separator per number of days. In the popup, a pairing can be highlighted or hidden
  in the Monthly view. My account also sets the minimum time between pairings used by Monthly when a pairing is selected.
- **Database schema**: every table and column of `bid.db` is defined in `app/schema.yml` (position, key, real name, type).
  The code and `fields.yml` use the keys; the real column names can be renamed in the file (then delete `bid.db` and import the PDF again).
- **Vac tab**: per user, a date or a period and a day type (also set by clicking days on the Calendar) (`vacation.types` in `fields.yml`), shown on the Monthly calendar.
- **Administration** (admins only): import a bid package PDF on the Upload page (one row per leg and per operating date; imports add up, one month each), purge the data, edit the imported fields (YAML: choose, rename, order).
- **Accounts**: login, roles (admin/user), account management and security log, following the Logger 0.5.1 security model.
- **Status API**: `GET /api/status` on a separate port (disabled by default).

The PDF file is never part of the application, the repository or the image: you import it yourself from the Upload page.

## Ports

| Host port | Service |
|-----------|---------|
| 8054 | the application |
| 8055 | status API (`STATUS_API=true`); never route it through a reverse proxy or tunnel |

## Deploy

1. Copy `.env.example` to `.env` and fill it in (see the comments in the file). For plain HTTP on a local network
   (`http://IP:8054`) set `COOKIE_SECURE=0`.
2. In `docker-compose.yml`, replace `YOUR_GITHUB_USER` with your GitHub user or organisation (lowercase).
3. Create the first administrator: set `ADMIN_PASSWORD` in `.env`, or run
   `docker compose run --rm bidder python manage.py init-admin`.
4. `docker compose pull && docker compose up -d`, then open `http://SERVER-IP:8054`.

If the repository is private, sign in to the registry first: `docker login ghcr.io` (token with the `read:packages` scope).

## Publish on GitHub

    git init -b main
    git add .
    git status        # check that no PDF file appears
    git commit -m "bidder 0.4"
    git remote add origin git@github.com:YOUR_GITHUB_USER/bidder.git
    git push -u origin main

The `CI` workflow refuses to run if a PDF file is tracked by git, then builds the image and publishes it to GHCR
on every push to `main` (tags: `latest`, the version in `bidder/VERSION`, and the commit SHA). The image is built for amd64 only.

## Field configuration

Admin > Edit fields. `fields:` is an ordered list of `field` / `label` items. A field that is not listed is not imported:
after adding one, import the PDF again. Internal columns used by the filters and the selection panel are always stored.

## Command line

    docker compose exec bidder python manage.py list-users
    docker compose exec bidder python manage.py reset-password <username>

See `bidder/manage.py` for all commands.

## Notes

- Layover (filter): a trip with a `LO-` marker, a `CREW ON DUTY` line or text after the duty end time.
- Day totals: "Day block", "Day credit" and "Day duty" match the trip totals on the trips checked; the third value
  ("Day value 3") is exposed as found, its meaning is not identified.
- No automated tests are included in this version.
