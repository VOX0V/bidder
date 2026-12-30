# Changelog

## 0.17
- "Monthly" is renamed "Calendar"; the view goes to the month chosen in the Filters bar.
- Day types on the Calendar: click a day (and a second one for a period), then ON, PDO, GDO, VAC, OFF, FAM, SDO or STT.
  One type per day; clicking the active one gives a normal day. ON marks a day in the highlight color. Only OFF hides pairings.
- Vac tab: entry by period; consecutive days of one type are shown as one line. New types PDO and FAM (added to an existing
  `fields.yml` automatically).
- High and Hide apply to one bid month only (new personal table `month_marks`: earlier marks are not carried over).
- The title, Filters and Target bars stay on screen while scrolling.
- Nothing to delete and no new import.

## 0.16
- Navigation: "Data" is renamed "Upload" and comes first; Accounts and Security are tabs of Admin, which moved to the right.
- The PDF import moved from Admin to the Upload page (admins only).
- Imports now add up: importing a month replaces that month only. Blocking averages are kept per month.
- Filters bar: new month selector. The Target bar and the Pairings page follow it.
- Monthly: every month of the years with data, one below the other; a trip crossing a month end continues in the next month.
- New Vac tab (per user): one date and a type (VAC, STT, SDO, GDO), shown in orange on Monthly. Types and colors are in
  `fields.yml` (`vacation.types`); `credit` is reserved and not used yet. No effect on calculations or filtering.
- Fixed: `/api/suggest` read values that the Monthly data no longer contained.
- Before starting: delete `bid.db` (new columns), then import each PDF again.

## 0.15
- Pairings: the cards are replaced by one bar per pairing. High and Hide buttons at the right of each bar (none pressed = Normal) set the same
  marks as the popup, used by the Monthly view.
- Pairings filters reduced to: max duty, report from, Hide DH (checkbox, replaces the deadheads select), Hide donuts, sort and reset. Monthly keeps
  its own filters. The saved values of the filters a page does not show are kept (the filters are still saved per user in `user_filters`;
  the new Hide DH value is saved as `hide_dh`).
- Database (`schema.yml`, import, Data tab): removed Weekday (`trip_dow`), Route (`trip_route`), Leg weekday (`leg_dow`), Aircraft (`leg_aircraft`),
  Pre-duty (`duty_pre`), Post-duty (`duty_post`) and Day X/Y (`day_label`). Deadhead is now "DH", shown as 0 or 1. The weekday of a trip is
  computed from its start date where it is still shown (Monthly weekday filter, Selection tab and its CSV). The Pairings popup and the pairing
  data are unchanged (route, pre-duty, post-duty and aircraft are still shown there).
- Data tab: new "Export xlsx" button (`/data/export.xlsx`, login required): every row, same columns, labels and order as the tab; durations are
  Excel times (`[h]:mm`); text is always written as text. New dependency: openpyxl 3.1.5 (and its dependency et-xmlfile 2.0.0).
- Before importing: rebuild the image (new dependency), delete `bid.db`, import the PDF again. If `fields.yml` lists a removed field, or
  `monthly.band` uses `trip_dow` or `trip_route`, restore the default (or remove them); a custom label for Deadhead is replaced by the new one
  only in a fresh default file.

## 0.14
- Dark theme: neutral dark gray palette and a standard blue accent (the light theme is unchanged).
- Target bar: new duty hours and TAFB hours of the month. Duty is taken per duty day; TAFB is known for the whole pairing, so a pairing
  crossing a red line counts its TAFB in proportion to its days inside the month (like the per diems).
- Monthly: the bar under the Target bar (trip count, source, Suggest, Show hidden pairings, Selected trips, Accept / Cancel) is removed.
  The suggestion engine is kept on the server (`/api/suggest`, `appdata/suggest.yml`); only the page controls are gone. Hidden pairings
  can no longer be shown on Monthly (use Normal in the pairing popup or the Pairings page). The calendar title (e.g. January 2027 - February 2027)
  now sits right under the Filters bar.
- Import: the operating days pattern, crew, effective period, exceptions, original trip text, leg crew and leg text are no longer imported
  (columns `trip_pattern`, `trip_crew`, `trip_effective`, `trip_exceptions`, `trip_text`, `leg_crew`, `leg_text` removed from `schema.yml`).
  The Monthly pairing popup no longer shows them. Before importing: delete `bid.db` and import the PDF again. If `fields.yml` lists one of
  these fields, restore its default.

## 0.13
- The Target bar now sits under the Filters bar and is shown on Pairings and Monthly. It shows Target / Actual / Missing (Excess),
  worked days and off days, the estimated net pay of the month (credit pay after tax + per diems, from My account), and the average
  pay per worked day and per duty hour.
- Every figure covers the calendar month of the bid package only (first day to last day). Monthly draws a red line before the first
  and after the last day of that month. A pairing crossing a red line counts for its days inside the month: credit and duty are taken
  per duty day, per diems are shared in proportion to the days inside the month. A pairing entirely inside the month uses its own totals.
- Worked days = days covered by the selected pairings; off days = the other days of the month.

## 0.12
- New Filters bar under the header on Pairings and Monthly, with the filters of both pages. It is shared (changing page keeps the
  values) and saved in the personal database (table `user_filters`, created on demand). Each page applies the filters its data supports:
  Pairings applies min credit, max duty, min/max days, report hour, deadheads, donuts and the sort; Monthly applies min credit, max duty,
  destination, min/max days, weekday, layover and USA. The other filters are ignored on that page.
- The links are now Pairings, then Monthly (Monthly is still the home page).
- Monthly: Normal / Highlight / Hide in the pairing popup, same marks as the Pairings page.
- Pairings: hidden pairings stay displayed as ghosts (still clickable); highlighted ones have a tinted background.
- Suggest: new constraint `max_consecutive_days` (limit `max_consecutive_days: 5` in `suggest.yml`; every calendar day covered by a pairing
  counts, one free day ends a run) and new priority `spread` (farthest from the pairings already kept first). The priority list is now
  recomputed after each pairing added. Delete `appdata/suggest.yml` and restart to get the new defaults.

## 0.11
- My account: new Position (CA or FO), next to the minimum time between pairings ("Bid preferences" card).
- Import: the blocking average of each position (CA, FO) is read from the summary table of the PDF (table `bid_targets`).
  Import the PDF again to fill it.
- Monthly: a Target / Actual / Missing line under the header. Target = blocking average of your position +/- `monthly.target_margin`
  hours (default 2.5), Actual = credit of the selected pairings, Missing = what is missing to reach the range (Excess when above it).
- Monthly: pairings too close to a selected pairing are no longer removed, they are greyed out and cannot be clicked.
- Monthly: new Suggest button. It keeps the selection, then adds pairings (highlighted first, then the others) until the total enters the
  target range, and shows them as a preview to accept or cancel. The rules are in `appdata/suggest.yml` (created at startup):
  constraints (not_off_day, not_hidden, respect_gap), priorities (highlighted, earliest, latest, highest_credit, lowest_credit)
  and stay_in_target. A new rule is one function in `app/suggest.py` plus its name in the file.
- Breaking (personal databases): `user_prefs` gained the column `position`. Drop the table of each user once
  (`DROP TABLE user_prefs`), it only holds the preferences saved with 0.10.

## 0.10
- My account: new "Min time between pairings" (HH:MM). In the Monthly view, selecting a pairing hides every pairing that starts less
  than this time after its end, or ends less than this time before its start (end of the last duty to the report of the first duty).
- Pairings: the popup has Normal / Highlight / Hide buttons, saved in the personal database and valid for every operating date of the
  pairing. Monthly shows highlighted pairings in the color set by `pairings.highlight_color`, hides the hidden ones, and has a button to show them.
- Pairings: cards are grouped by number of days under separators (texts in `pairings.group_labels`); the 1 2 3 4 day filters are removed.
- Pairings: "Report from" takes an hour only. The "Pay per" selector is removed: each card shows pay / credit hour, duty hour, day and
  TAFB hour, each colored on its own scale (`pairings.pay_scale`, otherwise lowest to highest shown). Sort: PDF order, Credit, Duty, Day, TAFB,
  applied inside each group.
- New personal tables `user_prefs` and `pairing_marks` (created on demand, no re-login needed). The personal tables are now all created on
  first use.

## 0.9
- My account: shows the net hourly rate per credit hour (rate x (1 - tax)).
- Pairings: "Pay per" selector (day, duty hour, TAFB hour) that drives the figure on the cards, the sort and the colors; the details window shows the three values.

## 0.8
- My account: hourly rate per credit hour, tax rate (%) and USD to CAD exchange rate, stored in the personal database of the user.
- Pairings: average pay per day on each card, net pay x credit + per diems (US converted), without tax on the per diems; the details
  window shows the breakdown. Cards are colored from red to green, and can be sorted by pay.
- Pairings filters, reset at every visit: report time, number of days, deadheads, donuts (a day without any flight between the first and the last).
- The tables of the personal databases (selection, off_days, pay_settings) are now defined in `schema.yml` too.

## 0.7
- New `app/schema.yml`: single definition of every table and column of the bid database (position, key, name, type). The tables
  are created from it and the code only uses keys, so renaming a column name in the file does not touch the code.
- One name per value: the internal `t_*` columns are merged into the `trip_*` fields. The PDF "TOTAL FLT TIME" is the TAFB
  (field `trip_tafb`, shown as TAFB everywhere, also on the Selection page). The calculated TAFB and "Trip flight time" are removed.
- Pairings details: no more crew, effective period, exceptions, original text; "Dates" replaced by one start -> end line per
  operating date (report of the first day to the end of the last duty, local times).
- Breaking: the database layout changed; delete `bid.db` and import the PDF again.

## 0.6
- New Pairings tab (between Monthly and Data): one card per pairing, rebuilt from the database like in the PDF; click opens the
  details (duty days, legs, hotel, layover, rest, original text) as a popup or a side panel.
- Per diems (Meals US/CAD), TAFB (report of the first day to the end of the last duty, local times) and deadhead marker.
- `pairings` section in the fields YAML: `details` (popup or panel) and `deadhead_prefixes` (default `AC_`, `QK_`).
- New catalog fields `trip_tafb` and `leg_deadhead`. New table `pairings`, filled at import.
- To get the new fields in the Data tab, restore the default configuration on the Admin page (or add them to the YAML), then import the PDF again.

## 0.5
- The .bbv import is replaced by the import of the bid package PDF (Admin page). The PDF reader lives in its own module,
  `app/pdf_import.py`, so a layout change only requires fixing that file.
- One row per leg and per operating date of the trip; a trip is identified by its id and its operating date.
- Field catalog rebuilt from the PDF fields. Fields that the PDF does not provide (TAFB, deadhead, USA segment, notes,
  longest break) are removed. New dependency: pdfplumber.
- Breaking: the database layout changed; start from a new `appdata` (no migration).

## 0.4
- Monthly tab: click a day in the header to mark it OFF or ON. OFF days are saved per user (table `off_days` in
  `users/<username>/<username>_bid.db`), shown in red, and every trip that touches an OFF day is hidden.
- Fix: the trip popup stayed open after Close (the rule that shows it overrode the `hidden` attribute).

## 0.3
- New Monthly tab, now the home page: calendar of the month with trip bands, filters moved here from the Data tab, trip details
  (popup or side panel) with a selection star, selected trips highlighted.
- `monthly` section in the fields YAML: `band` (fields shown in a band, default `trip_id`) and `details` (`popup` or `panel`).
  An existing fields.yml without this section keeps working with the defaults.
- Data tab no longer has the filter panel.
- Static files are requested with the version in the URL (`?v=0.3`), so a cache (browser, Cloudflare) cannot serve an older version.
- The version is shown in the browser tab title when signed in.

## 0.2
- Flask backend with gunicorn; accounts, roles, security log and status API reused from Logger 0.5.1.
- Single data tab: one row per leg, with trip, day and duty-period data and the original trip and leg text.
- Trip filters and per-user selection panel (stored in `users/<username>/<username>_bid.db`), CSV export.
- Admin page: import, purge (typed confirmation), YAML field configuration (choose, rename, order).
- Pilot list no longer imported.
- Status API on its own port with the version and the last upload date.
- GitHub Actions: refuses any tracked `.pdf`, builds and publishes the image to GHCR.

## 0.1
- First version: FastAPI, SQLite, three tabs, no login.
