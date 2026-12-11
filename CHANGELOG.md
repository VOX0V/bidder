# Changelog

## 0.2
- Flask backend with gunicorn; accounts, roles, security log and status API reused from Logger 0.5.1.
- Single data tab: one row per leg, with trip, day and duty-period data and the original trip and leg text.
- Trip filters and per-user selection panel (stored in `users/<username>/<username>_bid.db`), CSV export.
- Admin page: import, purge (typed confirmation), YAML field configuration (choose, rename, order).
- Pilot list no longer imported.
- Status API on its own port with the version and the last upload date.
- GitHub Actions: refuses any tracked `.bbv`, builds and publishes the image to GHCR.

## 0.1
- First version: FastAPI, SQLite, three tabs, no login.
