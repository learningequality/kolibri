#!/bin/sh
set -e

export DJANGO_SETTINGS_MODULE=kolibri.deployment.default.settings.dev

# Rootful docker shows the host user's checkout with their uid and runs compose as root; rootless
# docker maps container root to the host user, so the checkout shows as root's.
uid="$(stat -c %u .)"
gid="$(stat -c %g .)"
if [ "$(id -u)" = 0 ] && [ "$uid" != 0 ]; then
  find "$KOLIBRI_HOME" ! -user "$uid" -exec chown -h "$uid:$gid" {} +
  exec setpriv --reuid="$uid" --regid="$gid" --clear-groups "$0" "$@"
fi

# lod's network has no route out, so it cannot install the workspace; it runs the worktree's
# source once web's install has written the version module setuptools-scm generates.
until [ -e kolibri/_version.py ]; do
  sleep 2
done

# `kolibri start` migrates only when Kolibri's version changes.
python -m kolibri manage shell -c "from kolibri.utils.main import _migrate_databases; _migrate_databases()"

exec "$@"
