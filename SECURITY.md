# Security

bidder 0.2 follows the account and application security model of Logger 0.5.1.

- Passwords: Argon2id, 15 characters minimum, common-password checks, no composition rules. Generated passwords are shown once.
- Sessions: signed cookie (HttpOnly, SameSite=Lax, Secure by default), idle and absolute expiry, immediate revocation through a session version.
- Login: same answer for every failure, constant-time verification for unknown accounts, sliding-window throttling by account+IP, IP and account.
- CSRF protection on every state-changing request (Flask-WTF), including the JSON selection calls (`X-CSRFToken` header).
- Authorisation: every route is explicitly decorated (`login_required`, `admin_required`); sensitive admin actions also require a recent password confirmation.
- Accounts: the last active administrator cannot be removed, disabled or deleted; deleted accounts' folders are archived, never inherited.
- Audit: security events in `users.db` (no secret recorded), retention 180 days by default, readable by admins only.
- Headers: strict CSP with a per-request nonce, `X-Frame-Options: DENY`, `nosniff`, `no-store`, optional HSTS.
- Container: runs as uid 10001, `no-new-privileges`, all capabilities dropped except those the entrypoint needs.
- Status API: separate port, off by default, aggregated data only.
- The shared data is only modifiable by administrators; a user's selection is only reachable through the signed-in session.

Known limits: SQLite, single host; no two-factor authentication in the application (put it behind your SSO/2FA gateway);
this version ships without automated tests and was not exercised end to end before delivery.

Report vulnerabilities privately to the repository owner.
