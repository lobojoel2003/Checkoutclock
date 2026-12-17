#!/bin/sh
# Prepare the database before the web server starts; any other command runs as given,
# e.g. `docker run ... checkoutclock createsuperuser`.
set -eu

if [ "${1:-}" = "gunicorn" ]; then
  checkoutclock migrate --noinput

  if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    checkoutclock createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@localhost}" 2>/dev/null \
      && echo "Created superuser ${DJANGO_SUPERUSER_USERNAME}" \
      || echo "Superuser ${DJANGO_SUPERUSER_USERNAME} already exists"
  fi

  if [ "${CHECKOUTCLOCK_SEED_DEMO:-0}" = "1" ]; then
    checkoutclock seed_demo --if-empty
  fi

  if [ -z "${CHECKOUTCLOCK_SECRET_KEY:-}" ]; then
    echo "WARNING: CHECKOUTCLOCK_SECRET_KEY is not set; using the public trial key. Set it before real use." >&2
  fi
fi

exec "$@"
