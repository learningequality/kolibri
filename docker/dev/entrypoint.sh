#!/bin/sh
set -e

QA_CHANNEL=95a52b386f2c485cb97dd60901674a98
export DJANGO_SETTINGS_MODULE=kolibri.deployment.default.settings.dev

provisioned() {
  status=0
  kolibri manage shell -c "import sys; from kolibri.core.device.models import DeviceSettings; sys.exit(0 if DeviceSettings.objects.filter(is_provisioned=True).exists() else 10)" || status=$?
  case "$status" in
    0 | 10) return "$status" ;;
    *) exit "$status" ;;
  esac
}
clear_cached_device_settings() {
  kolibri manage shell -c "from django.core.cache import cache; cache.clear()"
}
generate_user_data() {
  kolibri manage shell -c "
from django.core.management import call_command
from django.db.transaction import atomic
from kolibri.core.auth.models import Classroom

with atomic():
    if not Classroom.objects.exists():
        call_command('generateuserdata')
"
}
provision() {
  [ ! -e /cache/content ] || cp -R /cache/content "$KOLIBRI_HOME/"
  # release-v0.20.x never replaces a channel database that is already there.
  rm -rf "$KOLIBRI_HOME/content/databases"
  kolibri configure setup --settings="$DJANGO_SETTINGS_MODULE"
  if provisioned; then
    kolibri manage scanforcontent --channels "$QA_CHANNEL"
  else
    clear_cached_device_settings
    kolibri manage provisiondevice --facility "QA Facility" --superusername admin \
      --superuserpassword admin --preset formal --noinput
  fi
  kolibri manage importchannel network "$QA_CHANNEL"
  kolibri manage importcontent --fail-on-error network "$QA_CHANNEL"
  rm -rf /cache/content.tmp
  cp -R "$KOLIBRI_HOME/content" /cache/content.tmp
  rm -rf /cache/content
  mv /cache/content.tmp /cache/content
  generate_user_data
}

# Rootful docker shows the host user's checkout with their uid and runs compose as root; rootless
# docker maps container root to the host user, so the checkout shows as root's.
uid="$(stat -c %u .)"
gid="$(stat -c %g .)"
if [ "$(id -u)" = 0 ] && [ "$uid" != 0 ]; then
  find "$KOLIBRI_HOME" /cache node_modules ! -user "$uid" -exec chown -h "$uid:$gid" {} +
  exec setpriv --reuid="$uid" --regid="$gid" --clear-groups "$0" "$@"
fi

# Offline first: the image's uv cache satisfies the lockfile it was built from.
sync="uv sync --frozen --group dev --all-packages --extra postgres --extra storages"
$sync --offline || $sync
pnpm install --frozen-lockfile --config.confirmModulesPurge=false

if [ "$KOLIBRI_STORAGE_BACKEND" = gcs ]; then
  python -c "import os; from google.cloud.storage import Client; c = Client(); b = os.environ['KOLIBRI_GS_BUCKET_NAME']; c.lookup_bucket(b) or c.create_bucket(b)"
fi

if [ "$KOLIBRI_DATABASE_ENGINE" = postgres ] && [ -e "$KOLIBRI_HOME/.provisioned" ]; then
  provisioned || rm "$KOLIBRI_HOME/.provisioned"
fi
if [ ! -e "$KOLIBRI_HOME/.provisioned" ]; then
  exec 9>/cache/.lock
  flock 9
  if [ "$KOLIBRI_DATABASE_ENGINE" = postgres ]; then
    provision
  else
    key="$(find kolibri -path '*/migrations/*.py' -exec sha256sum {} + | LC_ALL=C sort | sha256sum | cut -c1-16)"
    template="/cache/templates/$key"
    mkdir -p /cache/templates
    find /cache/templates -mindepth 1 -maxdepth 1 -mtime +6 -exec rm -rf {} +
    if [ ! -e "$template" ]; then
      rm -rf "$template.tmp"
      mkdir "$template.tmp"
      (
        export KOLIBRI_HOME="$template.tmp"
        provision
      )
      mv "$template.tmp" "$template"
      touch "$template"
    fi
    cp -R "$template/." "$KOLIBRI_HOME/"
  fi
  touch "$KOLIBRI_HOME/.provisioned"
  exec 9>&-
fi

# `kolibri start` migrates only when Kolibri's version changes.
kolibri manage shell -c "from kolibri.utils.main import _migrate_databases; _migrate_databases()"

exec "$@"
