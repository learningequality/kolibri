#!/bin/bash
set -e  # Exit on any error

DMG_PATH="${1:-dist/kolibri-*.dmg}"
MOUNT_POINT="/Volumes/Kolibri"
APP_PATH="/tmp/Kolibri.app"

echo "========================================"
echo "  macOS Installation Smoke Test"
echo "========================================"
echo "DMG: $DMG_PATH"
echo ""

# 1. Mount and verify DMG
echo "[1/7] Mounting and verifying DMG..."
hdiutil attach "$DMG_PATH" -mountpoint "$MOUNT_POINT"
sleep 2

fail_mounted() {
    echo "ERROR: $1"
    ls -la "${2:-$MOUNT_POINT}" || true
    hdiutil detach "$MOUNT_POINT"
    exit 1
}

if [ ! -d "$MOUNT_POINT/Kolibri.app" ]; then
    fail_mounted "Kolibri.app not found in DMG"
fi

if [ "$(readlink "$MOUNT_POINT/Applications")" != "/Applications" ]; then
    fail_mounted "Applications symlink to /Applications not found in DMG"
fi

if [ ! -f "$MOUNT_POINT/.background.png" ]; then
    fail_mounted ".background.png not found in DMG"
fi

if ! grep -q Iloc "$MOUNT_POINT/.DS_Store" 2>/dev/null; then
    fail_mounted "Icon layout (.DS_Store Iloc records) not found in DMG"
fi

# Find the versioned executable (e.g., Kolibri-0.19.0b2)
EXECUTABLE=$(find "$MOUNT_POINT/Kolibri.app/Contents/MacOS/" -maxdepth 1 -name "Kolibri-*" | head -1 | xargs basename)
if [ -z "$EXECUTABLE" ]; then
    fail_mounted "Kolibri executable not found" "$MOUNT_POINT/Kolibri.app/Contents/MacOS"
fi

if ! "$(dirname "$0")/check_arm64_only.sh" "$MOUNT_POINT/Kolibri.app" "$EXECUTABLE"; then
    fail_mounted "Kolibri.app contains binaries that are not arm64-only"
fi

APP_PACKAGE_DIR="$MOUNT_POINT/Kolibri.app/Contents/Resources/kolibri_app"
if [ ! -f "$APP_PACKAGE_DIR/locales/es_419/LC_MESSAGES/wxapp.mo" ]; then
    fail_mounted "es_419 wxapp.mo not found in app bundle" "$APP_PACKAGE_DIR"
fi
echo "✓ DMG verified, found executable: $EXECUTABLE"

# 2. Copy app and unmount DMG
echo "[2/7] Copying app bundle..."
rm -rf "$APP_PATH"
cp -R "$MOUNT_POINT/Kolibri.app" "$APP_PATH"
hdiutil detach "$MOUNT_POINT"
echo "✓ App copied and DMG unmounted"

# 3. Launch and verify process
echo "[3/7] Launching Kolibri..."
open "$APP_PATH"
trap 'screencapture -x "${SCREENSHOT_PATH:-screenshot.png}" || true; pkill -f "Kolibri.app" || true' EXIT
sleep 30

if ! pgrep -f "Kolibri.app" > /dev/null; then
    echo "ERROR: Kolibri process not running"
    ps aux | grep -i kolibri || true
    exit 1
fi
APP_PID=$(pgrep -f "Kolibri.app" | head -1)
echo "✓ Process running (PID: $APP_PID)"

# 4. Parse logs for port
echo "[4/7] Parsing logs for port..."
KOLIBRI_LOG="${HOME}/.kolibri/logs/kolibri-app.txt"

# Wait for log file
TIMEOUT=10
ELAPSED=0
while [ ! -f "$KOLIBRI_LOG" ]; do
    sleep 1
    ELAPSED=$((ELAPSED + 1))
    if [ $ELAPSED -ge $TIMEOUT ]; then
        echo "ERROR: Log file not found at $KOLIBRI_LOG after ${TIMEOUT}s"
        find "$HOME" -name "kolibri-app.txt" 2>/dev/null || true
        exit 1
    fi
done

# Poll for the real serving port. The app first logs the configured port,
# which is "0" (auto-select) — the OS assigns a real port only once the server
# reaches the SERVING state and logs "127.0.0.1:<port>". On a slow first launch
# (DB migrations) that line can lag, so wait for a non-zero loopback port
# rather than grabbing the "port 0" placeholder.
PORT=""
PORT_TIMEOUT=60
ELAPSED=0
while [ $ELAPSED -lt $PORT_TIMEOUT ]; do
    PORT=$(grep -oE "127\.0\.0\.1:[0-9]+" "$KOLIBRI_LOG" | cut -d: -f2 | grep -vx "0" | head -1)
    if [ -n "$PORT" ]; then
        break
    fi
    sleep 2
    ELAPSED=$((ELAPSED + 2))
done
if [ -z "$PORT" ]; then
    echo "ERROR: Could not detect a valid server port from logs after ${PORT_TIMEOUT}s"
    echo "=== Log contents ==="
    cat "$KOLIBRI_LOG"
    exit 1
fi
echo "✓ Detected port: $PORT"

if ! grep -q "Morango key backend: CryptographyKey" "$KOLIBRI_LOG"; then
    echo "ERROR: Morango is not using CryptographyKey"
    echo "=== Log contents ==="
    cat "$KOLIBRI_LOG"
    exit 1
fi
echo "✓ Morango key backend: CryptographyKey"

# 5. Check API endpoint
echo "[5/7] Checking API endpoint..."
# Retry briefly: the server may need a moment after logging its port before it
# accepts connections.
HTTP_CODE="000"
API_TIMEOUT=30
ELAPSED=0
while [ $ELAPSED -lt $API_TIMEOUT ]; do
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:$PORT/api/public/info/" || echo "000")
    if [ "$HTTP_CODE" = "200" ]; then
        break
    fi
    sleep 2
    ELAPSED=$((ELAPSED + 2))
done
if [ "$HTTP_CODE" != "200" ]; then
    echo "ERROR: API endpoint returned HTTP $HTTP_CODE (expected 200)"
    echo "=== Log contents ==="
    cat "$KOLIBRI_LOG"
    exit 1
fi

API_RESPONSE=$(curl -s "http://localhost:$PORT/api/public/info/" || echo "{}")
if ! echo "$API_RESPONSE" | grep -q "kolibri_version"; then
    echo "ERROR: API response missing kolibri_version"
    echo "Response: $API_RESPONSE"
    exit 1
fi
echo "✓ API responding correctly (HTTP $HTTP_CODE)"
echo "API Response: $API_RESPONSE" | head -c 200
echo ""

# 6. Complete the setup wizard
echo "[6/7] Completing the setup wizard..."
UI_SCRIPT="$(dirname "$0")/macos_ui.applescript"

run_ui() {
    osascript "$UI_SCRIPT" allow-local-network > /dev/null 2>&1 || true
    osascript "$UI_SCRIPT" "$@"
}

wait_for_ui() {
    local timeout=$1
    local mode=$2
    shift 2
    local deadline=$((SECONDS + timeout))
    local error
    until error=$(run_ui "$mode" "$@" 2>&1 > /dev/null); do
        sleep 2
        if [ $SECONDS -ge $deadline ]; then
            echo "ERROR: Kolibri window could not $mode \"$*\" after ${timeout}s: $error"
            echo "=== Kolibri window accessibility tree ==="
            osascript "$UI_SCRIPT" dump || true
            exit 1
        fi
    done
}

wait_for_ui_gone() {
    local timeout=$1
    shift
    local deadline=$((SECONDS + timeout))
    while run_ui find "$@" > /dev/null 2>&1; do
        sleep 2
        if [ $SECONDS -ge $deadline ]; then
            echo "ERROR: Kolibri window still shows \"$*\" after ${timeout}s"
            exit 1
        fi
    done
}

# "On my own" and English are the wizard's pre-selected answers.
for step in "How are you using Kolibri?" \
            "Please select the default language for Kolibri" \
            "Welcome to Kolibri!"; do
    wait_for_ui 120 find "$step"
    wait_for_ui 30 press "Continue"
done
wait_for_ui_gone 30 "Welcome to Kolibri!"
wait_for_ui 30 find "Your library" "No resources available"
echo "✓ Setup wizard completed"

# 7. Check for errors in logs
echo "[7/7] Checking for errors in logs..."
ERROR_COUNT=$(grep -i "error" "$KOLIBRI_LOG" | grep -v "DEBUG" | wc -l | tr -d ' ')
if [ "$ERROR_COUNT" -gt 0 ]; then
    echo "WARNING: Found $ERROR_COUNT error messages in logs"
    echo "=== Error lines (first 10) ==="
    grep -i "error" "$KOLIBRI_LOG" | grep -v "DEBUG" | head -10
else
    echo "✓ No errors found in logs"
fi

echo ""
echo "========================================"
echo "  ✓ All smoke tests passed!"
echo "========================================"
