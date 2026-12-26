#!/bin/sh
set -e

QA_CHANNEL=95a52b386f2c485cb97dd60901674a98
export DJANGO_SETTINGS_MODULE=kolibri.deployment.default.settings.dev

configure() { kolibri configure setup --settings="$DJANGO_SETTINGS_MODULE"; }
provision() {
  kolibri manage provisiondevice --facility "QA Facility" --superusername admin \
    --superuserpassword admin --preset formal --noinput
}
# `kolibri start` migrates only when Kolibri's version changes.
migrate() {
  kolibri manage shell -c "from kolibri.utils.main import _migrate_databases; _migrate_databases()"
}
clear_cached_device_settings() {
  kolibri manage shell -c "from django.core.cache import cache; cache.clear()"
}
provisioned() {
  kolibri manage shell -c "import sys; from kolibri.core.device.models import DeviceSettings; sys.exit(not DeviceSettings.objects.filter(is_provisioned=True).exists())"
}
has_classrooms() {
  kolibri manage shell -c "import sys; from kolibri.core.auth.models import Classroom; sys.exit(not Classroom.objects.exists())"
}
generate_user_data() {
  kolibri manage shell -c "from django.core.management import call_command; from django.db.transaction import atomic; atomic()(call_command)('generateuserdata')"
}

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

  if [ "$KOLIBRI_STORAGE_BACKEND" = gcs ]; then
    python -c "import os; from google.cloud.storage import Client; c = Client(); b = os.environ['KOLIBRI_GS_BUCKET_NAME']; c.lookup_bucket(b) or c.create_bucket(b)"
  fi

  if [ "$KOLIBRI_DATABASE_ENGINE" = postgres ] && [ -e "$KOLIBRI_HOME/.provisioned" ]; then
    migrate
    provisioned || rm "$KOLIBRI_HOME/.provisioned"
  fi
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
        unset KOLIBRI_DATABASE_ENGINE KOLIBRI_DATABASE_NAME KOLIBRI_CACHE_BACKEND KOLIBRI_STORAGE_BACKEND
        export KOLIBRI_HOME="$template.tmp"
        configure
        provision
        kolibri manage importchannel network "$QA_CHANNEL"
        kolibri manage importcontent network "$QA_CHANNEL"
        kolibri manage generateuserdata
      )
      rm -rf "$template"
      mv "$template.tmp" "$template"
      touch "$template"
    fi
    if [ "$KOLIBRI_DATABASE_ENGINE" = postgres ]; then
      cp -a "$template/content" "$KOLIBRI_HOME/"
      exec 9>&-
      configure
      if ! provisioned; then
        clear_cached_device_settings
        provision
      fi
      kolibri manage scanforcontent --channels "$QA_CHANNEL"
      has_classrooms || generate_user_data
    else
      cp -R "$template/." "$KOLIBRI_HOME/"
      exec 9>&-
    fi
    touch "$KOLIBRI_HOME/.provisioned"
  fi
fi

migrate

exec "$@"
