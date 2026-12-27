#!/bin/sh
# HTTPS keyring bootstrap and upgrade from the 1.0 deb822 conffile.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$HERE/lib.sh"

PI_KEY="$REPO_ROOT/platforms/raspberry-pi/files/learningequality.asc"
KEYRING_KEY="$APT_REPO/keyring/kolibri-archive-keyring.asc"
assert_file "$KEYRING_KEY" "$KEYRING_KEY missing"
assert_files_equal "$PI_KEY" "$KEYRING_KEY" \
  "kolibri-archive-keyring.asc differs from the Pi trust key"

require_tools docker

FIXTURE=$(mktemp -d)
trap 'rm -rf "$FIXTURE"' EXIT

run_container ubuntu:24.04 "build signed HTTPS repository" -v "$FIXTURE:/fixture" <<'BUILD'
export DEBIAN_FRONTEND=noninteractive
bash /src/.github/scripts/apt-install.sh --no-install-recommends \
  build-essential debhelper dpkg-dev gnupg openssl reprepro rsync >/dev/null

APT=/src/platforms/apt-repo
. "$APT/tests/lib.sh"
setup_workdir 'chmod -R a+rwX /fixture'
fake_gcloud
make_ephemeral_signing_key
export REPREPRO_SIGN_KEY="$FPR"
export KOLIBRI_APT_BUCKET=fake-bucket

cp -a "$APT/keyring" "$WORK/keyring"
gpg --armor --export "$FPR" > "$WORK/keyring/kolibri-archive-keyring.asc"
(cd "$WORK/keyring" && dpkg-buildpackage -b -us -uc)
set -- "$WORK"/kolibri-archive-keyring_*_all.deb
CURRENT_KEYRING_DEB="$1"
dpkg-deb -f "$CURRENT_KEYRING_DEB" Version > /fixture/keyring-version

stage_min_deb kolibri-archive-keyring 1.0
mkdir -p "$STAGE/etc/apt/sources.list.d" "$STAGE/usr/share/keyrings"
cat > "$STAGE/etc/apt/sources.list.d/kolibri.sources" <<'SOURCE'
Types: deb
URIs: https://apt.learningequality.org/
Suites: stable
Components: main
Signed-By: /usr/share/keyrings/kolibri-archive-keyring.asc
SOURCE
echo /etc/apt/sources.list.d/kolibri.sources > "$STAGE/DEBIAN/conffiles"
cp "$WORK/keyring/kolibri-archive-keyring.asc" "$STAGE/usr/share/keyrings/"
export KOLIBRI_KEYRING_DEB=/fixture/kolibri-archive-keyring_1.0_all.deb
pack_deb "$KOLIBRI_KEYRING_DEB"

build_min_deb kolibri
bash "$APT/publish.sh" "$WORK/kolibri_1.0_all.deb"
bash "$APT/promote.sh" kolibri=1.0
KOLIBRI_KEYRING_DEB="$CURRENT_KEYRING_DEB" bash "$APT/promote.sh" kolibri=1.0
cp -a "$FAKE_GCS_ROOT/$KOLIBRI_APT_BUCKET/downloads/kolibri/apt" /fixture/repo

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=Kolibri Test CA' \
  -addext 'keyUsage=critical,keyCertSign' \
  -keyout "$WORK/ca.key" -out /fixture/ca.crt
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=apt.learningequality.org' \
  -keyout /fixture/server.key -out "$WORK/server.csr"
cat > "$WORK/server.ext" <<'CERT'
subjectAltName=DNS:apt.learningequality.org
authorityKeyIdentifier=keyid:always
CERT
openssl x509 -req -days 1 -in "$WORK/server.csr" -CA /fixture/ca.crt \
  -CAkey "$WORK/ca.key" -CAcreateserial -CAserial "$WORK/ca.srl" \
  -extfile "$WORK/server.ext" -out /fixture/server.crt
echo "PASS: signed HTTPS repository built"
BUILD

run_keyring_client() {
  run_container "$1" "$2 keyring install" -e "INSTALL_MODE=$2" -v "$FIXTURE:/fixture:ro" <<'CLIENT'
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
APT=/src/platforms/apt-repo
. "$APT/tests/lib.sh"
bash /src/.github/scripts/apt-install.sh --no-install-recommends python3 >/dev/null
if [ "$INSTALL_MODE" = upgrade ]; then
  apt-get install -y --no-install-recommends ca-certificates >/dev/null
  apt-get install -y --no-install-recommends /fixture/kolibri-archive-keyring_1.0_all.deb
else
  apt-get install -y --no-install-recommends /fixture/repo/kolibri-archive-keyring.deb
fi
rm -f /etc/apt/sources.list
find /etc/apt/sources.list.d -type f ! -name kolibri.sources -delete
cp /fixture/ca.crt /usr/local/share/ca-certificates/kolibri-test.crt
update-ca-certificates >/dev/null
serve_docroot_tls /fixture/repo /fixture/server.crt /fixture/server.key \
  dists/stable/InRelease apt.learningequality.org
fixture_apt() {
  apt-get -o Acquire::Retries=0 -o Acquire::https::Timeout=10 "$@"
}
update_from_repo() {
  # apt 1.2 can exit successfully even when signature verification fails.
  fixture_apt update > /tmp/update.out 2>&1 \
    || { cat /tmp/update.out; fail "apt-get update failed"; }
  cat /tmp/update.out
  assert_absent /tmp/update.out '^(W|E|Err|Warning|Error):'
}

install_kolibri() {
  fixture_apt install -y --no-install-recommends "$1"
  assert_equals "$(dpkg-query -W -f='${Version}' kolibri)" 1.0
}

if [ "$INSTALL_MODE" = upgrade ]; then
  cat > /etc/apt/sources.list.d/kolibri-proposed.sources <<'SOURCE'
Types: deb
URIs: https://apt.learningequality.org/
Suites: proposed
Components: main
Signed-By: /usr/share/keyrings/kolibri-archive-keyring.asc
SOURCE
  update_from_repo
  install_kolibri kolibri/stable
  fixture_apt install -y --no-install-recommends kolibri-archive-keyring/stable </dev/null
  installed=$(dpkg-query -W -f='${Version}' kolibri-archive-keyring)
  assert_equals "$installed" "$(cat /fixture/keyring-version)"
  assert_files_equal "$APT/keyring/kolibri.sources" /etc/apt/sources.list.d/kolibri.sources \
    "Keyring upgrade did not replace the stock 1.0 conffile"
  update_from_repo
  rm /etc/apt/sources.list.d/kolibri-proposed.sources
  fixture_apt purge -y kolibri
  fixture_apt clean
fi
update_from_repo
install_kolibri kolibri
echo "PASS: Kolibri installed from the signed HTTPS repository ($INSTALL_MODE)"
CLIENT
}

run_keyring_client debian:trixie upgrade
for image in ubuntu:16.04 debian:trixie; do
  run_keyring_client "$image" fresh
done
