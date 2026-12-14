# Amal Club Booking App

Arabic football-pitch booking app with an admin dashboard. Bookings, prices,
and settings are saved in SQLite.

## Run locally on Windows

Run `run-local.bat`, then open <http://127.0.0.1:8765/>.

The local database is created as `amal_bookings.sqlite3` beside `server.py`.
It is intentionally excluded from Git so private booking, admin, and settings
data are not published.

## Deploy on Railway with persistent data

GitHub stores the source code; it does not run the Python backend. Railway can
build this app from the included `Dockerfile`.

1. In Railway, create a project and deploy from the public GitHub repository
   `timo69181-lang/amal-booking`.
2. Attach a persistent volume to the app service, mounted at `/data`.
3. Add `ADMIN_PASSWORD` as a private service variable. Use a unique password
   with at least 12 characters; do not commit it to Git.
4. Deploy the service, then use Railway's **Generate Domain** option to get its
   public website URL.

The Dockerfile configures the app to listen on all interfaces, use HTTPS
cookies, and save SQLite data at `/data/amal_bookings.sqlite3`. Railway supplies
the `PORT` value. The app creates the database and initial admin account on
first startup. Keep SQLite to one service replica and back up the volume.

Railway's Free plan currently includes a 0.5 GB volume and $5/month in usage
credits; free services may sleep when idle. Check Railway's pricing before
deploying in case usage goes beyond included credits.

The local `amal_bookings.sqlite3` file is intentionally excluded from Git, so
the hosted database starts fresh and does not contain local bookings/settings.
