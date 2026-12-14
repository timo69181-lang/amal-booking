# Amal Club Booking App

Arabic football-pitch booking app with an admin dashboard. Bookings, prices,
and settings are saved in SQLite.

## Run locally on Windows

Run `run-local.bat`, then open <http://127.0.0.1:8765/>.

The local database is created as `amal_bookings.sqlite3` beside `server.py`.
It is intentionally excluded from Git so private booking, admin, and settings
data are not published.

## Deploy with persistent data

GitHub stores the source code; it does not run this Python backend or provide a
persistent SQLite database. Deploy the app to a Python host that provides a
persistent disk/volume, and mount that disk for the lifetime of the app.

Configure these environment variables in the hosting service:

| Variable | Value |
| --- | --- |
| `HOST` | `0.0.0.0` |
| `PORT` | The port supplied by the host |
| `DATABASE_PATH` | An absolute path on the persistent disk, e.g. `/var/data/amal_bookings.sqlite3` |
| `COOKIE_SECURE` | `true` when the app is served over HTTPS |
| `ADMIN_PASSWORD` | A private password of at least 12 characters for the initial admin account |

The server creates the database and initial admin account on first startup.
The admin password is read only from the hosting environment and must not be
committed to Git. Keep the service to one running instance when using SQLite,
and make regular backups of the persistent disk.

After deployment, the booking page and API must be served from the same origin.
The current local SQLite file is not migrated to a host automatically.
