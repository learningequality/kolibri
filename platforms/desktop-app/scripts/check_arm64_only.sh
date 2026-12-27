#!/bin/bash
# Usage: check_arm64_only.sh <path to .app> <executable name>
APP="$1"
EXECUTABLE="$APP/Contents/MacOS/$2"

EXTENSIONS=$(find "$APP" -type f \( -name '*.so' -o -name '*.dylib' \))
if [ -z "$EXTENSIONS" ]; then
    echo "ERROR: no .so or .dylib files found in $APP"
    exit 1
fi

FAILED=0
while IFS= read -r f; do
    archs=$(lipo -archs "$f" 2>&1)
    if [ "$archs" != "arm64" ]; then
        echo "ERROR: not arm64-only: $f: $archs"
        FAILED=1
    fi
done <<< "$EXECUTABLE"$'\n'"$EXTENSIONS"

exit $FAILED
