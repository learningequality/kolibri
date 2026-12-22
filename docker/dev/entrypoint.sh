#!/bin/sh
set -e

QA_CHANNEL=95a52b386f2c485cb97dd60901674a98
export DJANGO_SETTINGS_MODULE=kolibri.deployment.default.settings.dev

# Rootful docker shows the host user's checkout with their uid and runs compose as root; rootless
# docker maps container root to the host user, so the checkout shows as root's.
uid="$(stat -c %u .)"
gid="$(stat -c %g .)"
if [ "$(id -u)" = 0 ] && [ "$uid" != 0 ]; then
  [ "$KOLIBRI_DEV_ROLE" = lod ] || modules=node_modules
  find "$KOLIBRI_HOME" "$KOLIBRI_DEV_CACHE" $modules ! -user "$uid" -exec chown -h "$uid:$gid" {} +
  exec setpriv --reuid="$uid" --regid="$gid" --clear-groups "$0" "$@"
fi

if [ "$KOLIBRI_DEV_ROLE" = lod ]; then
  # lod's network has no route out, so it cannot install the workspace; it runs the worktree's
  # source once web's install has written the version module setuptools-scm generates.
  kolibri() { python -m kolibri "$@"; }
  until [ -e kolibri/_version.py ]; do
    sleep 2
  done
else
  # Offline first: the image's uv cache satisfies the lockfile it was built from.
  sync="uv sync --frozen --group dev --all-packages --extra postgres --extra storages"
  $sync --offline || $sync
  pnpm install --frozen-lockfile --config.confirmModulesPurge=false

  if [ ! -e "$KOLIBRI_HOME/.provisioned" ]; then
    templates="$KOLIBRI_DEV_CACHE/templates"
    key="$(find kolibri -path '*/migrations/*.py' -exec sha256sum {} + | LC_ALL=C sort | sha256sum | cut -c1-16)"
    template="$templates/$key"
    mkdir -p "$templates"
    exec 9>"$templates/.lock"
    flock 9
    if [ -z "$(find "$template" -maxdepth 0 -mtime -7 2>/dev/null)" ]; then
      rm -rf "$template.tmp"
      mkdir "$template.tmp"
      (
        export KOLIBRI_HOME="$template.tmp"
        kolibri configure setup --settings="$DJANGO_SETTINGS_MODULE"
        kolibri manage provisiondevice --facility "QA Facility" --superusername admin \
          --superuserpassword admin --preset formal --noinput
        kolibri manage importchannel network "$QA_CHANNEL"
        kolibri manage importcontent network "$QA_CHANNEL"
        kolibri manage generateuserdata
      )
      rm -rf "$template"
      mv "$template.tmp" "$template"
      touch "$template"
    fi
    cp -a "$template/." "$KOLIBRI_HOME/"
    touch "$KOLIBRI_HOME/.provisioned"
    exec 9>&-
  fi
fi

# `kolibri start` migrates only when Kolibri's version changes.
kolibri manage shell -c "from kolibri.utils.main import _migrate_databases; _migrate_databases()"

exec "$@"
