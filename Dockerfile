FROM python:3.12-slim

WORKDIR /app
COPY server.py ./
COPY *.html ./

ENV HOST=0.0.0.0
ENV COOKIE_SECURE=true
ENV DATABASE_PATH=/data/amal_bookings.sqlite3

CMD ["python", "server.py"]
