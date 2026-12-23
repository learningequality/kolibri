# Shared assertion + tooling helpers for the apt-repo shell tests.
#
# Assertions print a "FAIL:" line and exit non-zero when they do not hold, so a
# regression aborts the test instead of passing silently.

fail() { echo "FAIL: $1"; exit 1; }

# APT_REPO / REPO_ROOT, derived from the caller's $HERE (the tests dir).
# e2e_cutover.sh also sources this file inside its container, where $HERE is
# unset and the repo is bind-mounted at a fixed path instead.
if [ -n "${HERE:-}" ]; then
  APT_REPO=$(CDPATH= cd -- "$HERE/.." && pwd)
  REPO_ROOT=$(CDPATH= cd -- "$HERE/../../.." && pwd)
fi

# assert_file <path> [message]
assert_file() {
  [ -f "$1" ] || fail "${2:-expected file to exist: $1}"
}

# assert_contains <file> <extended-regex> [message]
assert_contains() {
  grep -Eq -e "$2" "$1" || fail "${3:-expected /$2/ in $1}"
}

# assert_absent <file-or-dir> <extended-regex> [message] — recursive
assert_absent() {
  if grep -rEq -e "$2" "$1"; then fail "${3:-unexpected match for /$2/ under $1}"; fi
}

# assert_equals <actual> <expected> [message]
assert_equals() {
  [ "$1" = "$2" ] || fail "${3:-expected '$2', got '$1'}"
}

# assert_output_contains <string> <extended-regex> [message] — use on captured
# container output, so a silent early exit inside the heredoc is caught.
assert_output_contains() {
  printf '%s\n' "$1" | grep -Eq "$2" || fail "${3:-expected /$2/ in captured output}"
}

# assert_files_equal <a> <b> [message]
assert_files_equal() {
  cmp -s "$1" "$2" || fail "${3:-files differ: $1 vs $2}"
}

# field_of <Packages> <name> <Field> — <Field> of every <name> stanza, one per line.
field_of() {
  awk -v pkg="$2" -v field="$3:" '
    /^Package: / { cur = $2 }
    $1 == field && cur == pkg { print $2 }
  ' "$1"
}

# versions_of <Packages> <name> — every Version listed for <name>, one per line.
versions_of() {
  field_of "$1" "$2" Version
}

# require_tools <tool>... — SKIP (or FAIL under APT_REPO_TESTS_STRICT=1) if any absent
require_tools() {
  for _t in "$@"; do
    command -v "$_t" >/dev/null 2>&1 && continue
    if [ "${APT_REPO_TESTS_STRICT:-0}" = "1" ]; then
      fail "required tool missing under APT_REPO_TESTS_STRICT: $_t (needs: $*)"
    fi
    echo "SKIP: needs $* (missing: $_t)"
    exit 0
  done
}

# setup_workdir [cleanup] — set $WORK to a fresh temp dir, removed on exit along
# with any gpg-agent make_ephemeral_signing_key left holding $GNUPGHOME, after
# running the optional <cleanup> command.
setup_workdir() {
  WORK=$(mktemp -d)
  trap "${1:+$1; }"'gpgconf --kill gpg-agent >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT
}

# fake_gcloud — put a stub `gcloud` on PATH that serves the `gcloud storage`
# subset publish.sh uses out of a local tree, so the tests drive publish.sh's
# real (and only) gs:// path without touching GCS. Buckets live under
# $FAKE_GCS_ROOT/<bucket>/…; every rsync invocation is appended to
# $FAKE_GCS_RSYNC_LOG. Unknown flags are rejected, as the real CLI does, so a
# flag that only exists in gsutil fails the test rather than passing silently.
# Export FAKE_LS_MODE=transient to make `storage ls` fail the way a throttled or
# unauthenticated call does.
fake_gcloud() {
  FAKE_GCS_ROOT="$WORK/gcs"
  FAKE_GCS_RSYNC_LOG="$WORK/gcloud_rsync.log"
  mkdir -p "$FAKE_GCS_ROOT" "$WORK/bin"
  : > "$FAKE_GCS_RSYNC_LOG"
  export FAKE_GCS_ROOT FAKE_GCS_RSYNC_LOG
  cat > "$WORK/bin/gcloud" <<'EOF'
#!/bin/sh
set -eu
no_objects() {
  echo "ERROR: (gcloud.storage.ls) One or more URLs matched no objects." >&2
  exit 1
}
# gs://bucket/path -> $FAKE_GCS_ROOT/bucket/path; local paths pass through.
localise() {
  case "$1" in
    gs://*) echo "$FAKE_GCS_ROOT/${1#gs://}" ;;
    *) echo "$1" ;;
  esac
}

[ "${1:-}" = storage ] || { echo "fake gcloud: unhandled args: $*" >&2; exit 100; }
cmd=$2
shift 2

case "$cmd" in
  ls)
    [ "${FAKE_LS_MODE:-}" != transient ] || {
      echo "ERROR: (gcloud.storage.ls) HTTPError 503: The service is currently unavailable." >&2
      exit 1
    }
    dir=$(localise "${1%"/**"}")
    [ -d "$dir" ] || no_objects
    found=$(find "$dir" -type f)
    [ -n "$found" ] || no_objects
    echo "$found"
    ;;
  rsync)
    echo "rsync $*" >> "$FAKE_GCS_RSYNC_LOG"
    delete=""
    checksum=""
    src=""
    dst=""
    for arg in "$@"; do
      case "$arg" in
        -r|--recursive|--cache-control=*) ;;
        --checksums-only) checksum=--checksum ;;
        --delete-unmatched-destination-objects) delete=--delete ;;
        -*) echo "ERROR: (gcloud.storage.rsync) unrecognized arguments: $arg" >&2; exit 2 ;;
        *) if [ -z "$src" ]; then src=$arg; else dst=$arg; fi ;;
      esac
    done
    src=$(localise "$src")
    dst=$(localise "$dst")
    mkdir -p "$src" "$dst"
    # Without --checksum, rsync skips a same-size rewrite within the same second.
    rsync -a $checksum $delete "$src/" "$dst/"
    ;;
  cp)
    src=""
    dst=""
    for arg in "$@"; do
      case "$arg" in
        --cache-control=*) ;;
        -*) echo "ERROR: (gcloud.storage.cp) unrecognized arguments: $arg" >&2; exit 2 ;;
        *) if [ -z "$src" ]; then src=$arg; else dst=$arg; fi ;;
      esac
    done
    dst=$(localise "$dst")
    mkdir -p "${dst%/*}"
    cp "$(localise "$src")" "$dst"
    ;;
  *)
    echo "fake gcloud: unhandled storage command: $cmd" >&2
    exit 100
    ;;
esac
EOF
  chmod +x "$WORK/bin/gcloud"
  PATH="$WORK/bin:$PATH"
  export PATH
}

# make_ephemeral_signing_key — generate an unprotected RSA 3072 key under
# $WORK/gnupg; set GNUPGHOME + FPR (its fingerprint). Ubuntu 16.04's gpgv 1.4
# cannot verify Ed25519 signatures. %no-protection stops reprepro's
# non-interactive Release signing hanging on a pinentry prompt.
make_ephemeral_signing_key() {
  export GNUPGHOME="$WORK/gnupg"
  mkdir -p "$GNUPGHOME"
  chmod 700 "$GNUPGHOME"
  cat > "$WORK/key.spec" <<'EOF'
%no-protection
Key-Type: RSA
Key-Length: 3072
Name-Real: Kolibri Test
Name-Email: test@example.com
Expire-Date: 0
%commit
EOF
  gpg --batch --gen-key "$WORK/key.spec" >/dev/null 2>&1
  FPR=$(gpg --list-secret-keys --with-colons | awk -F: '/^fpr:/ { print $10; exit }')
  [ -n "$FPR" ] || fail "could not create signing key"
}

# stage_min_deb <name> <version> — stage a minimal Architecture:all package tree
# at $STAGE, for the caller to drop payload or maintainer scripts into before
# calling pack_deb.
_stage_n=0
stage_min_deb() {
  _stage_n=$((_stage_n + 1))
  STAGE="$WORK/stage-$_stage_n"
  mkdir -p "$STAGE/DEBIAN"
  cat > "$STAGE/DEBIAN/control" <<EOF
Package: $1
Version: $2
Section: misc
Priority: optional
Architecture: all
Maintainer: Kolibri Test <test@example.com>
Description: test package $1 $2
EOF
}

# pack_deb <out> — build the tree staged at $STAGE into <out>. Gzip, because
# dpkg on Ubuntu 16.04 without its 2021 updates cannot read zstd members.
pack_deb() {
  dpkg-deb -Zgzip --build "$STAGE" "$1" >/dev/null
}

# build_min_deb <name> [version] — payload-free .deb at
# $WORK/<name>_<version>_all.deb; version defaults to 1.0.
build_min_deb() {
  _v=${2:-1.0}
  stage_min_deb "$1" "$_v"
  pack_deb "$WORK/${1}_${_v}_all.deb"
}

# serve_docroot <docroot> <probe-path> <host>... — in-container: serve <docroot>
# on port 80 as every <host>, and wait until <probe-path> answers. http.server
# ignores the Host header, so all hosts share the one docroot.
serve_docroot() {
  _doc=$1
  _probe=$2
  shift 2
  for _h in "$@"; do printf '127.0.0.1 %s\n' "$_h" >> /etc/hosts; done
  python3 -m http.server 80 --directory "$_doc" >/dev/null 2>&1 &
  await_url "http://127.0.0.1:80/$_probe"
}

serve_docroot_tls() {
  _doc=$1
  _cert=$2
  _key=$3
  _probe=$4
  _host=$5
  printf '127.0.0.1 %s\n' "$_host" >> /etc/hosts
  no_proxy=${no_proxy:-${NO_PROXY:-}}
  export no_proxy="${no_proxy:+$no_proxy,}$_host"
  python3 - "$_doc" "$_cert" "$_key" <<'PYTHON' &
import http.server
import os
import ssl
import sys

class RepoHandler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

os.chdir(sys.argv[1])
server = http.server.HTTPServer(("127.0.0.1", 443), RepoHandler)
context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
context.load_cert_chain(sys.argv[2], sys.argv[3])
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
PYTHON
  await_url "https://$_host/$_probe"
}

await_url() {
  for _i in 1 2 3 4 5 6 7 8 9 10; do
    python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)' \
      "$1" 2>/dev/null && return
    sleep 0.5
  done
  fail "server never answered $1"
}

# run_container <image> <label> [docker-run-arg]... — run the script on stdin in
# <image> with the repo bind-mounted read-only at /src, and require it to reach
# a PASS line. Callers quote the heredoc (<<'EOF') so $VAR resolves in-container.
run_container() {
  _image=$1
  _label=$2
  shift 2
  _out=$(docker run --rm -i -v "$REPO_ROOT:/src:ro" "$@" "$_image" sh -eu) \
    || { printf '%s\n' "$_out" >&2; fail "$_label ($_image) container run exited non-zero"; }
  printf '%s\n' "$_out"
  assert_output_contains "$_out" '^PASS:' "$_label ($_image) did not reach its PASS assertion"
}

# run_debian_container <label> — run_container in debian:trixie-slim.
run_debian_container() {
  run_container debian:trixie-slim "$1"
}
