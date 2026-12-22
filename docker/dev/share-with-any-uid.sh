#!/bin/sh
# agent-containers runs the image as the invoking uid, or on rootless docker as root with
# --cap-drop=ALL, so neither owns what the build wrote.
# Skips files already shared: overlayfs copies a lower layer's file up into this layer on chmod.
set -e
find "$@" ! -perm -a+rw -exec chmod a+rwX {} +
