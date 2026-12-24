# FitCore Gym System
Needs Python 3.8+. Nothing to install.

    python server.py      (Mac/Linux: python3 server.py)

Open http://localhost:8000 and sign in with **admin / admin123**. Change the password in Settings.

**Sign up:** use the link on the sign-in page. An existing admin approves new accounts in Settings > Accounts. Approved accounts have full admin access.

- `server.py` - backend API. Uses Postgres when `DATABASE_URL` is set (needs `pip install "psycopg[binary]"`), otherwise a SQLite file (`fitcore-live.db`, created on first run). An existing SQLite file is copied into an empty Postgres on first start.
- `static/` - frontend
- Uses today's date. The dashboard refreshes every 5 seconds.
- Delete `fitcore-live.db` to reset the sample data.

It listens on this computer only. Before putting it online, add HTTPS and login rate limiting.
