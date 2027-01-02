#!/bin/sh
set -e

# webpack-dev-server answers only once its current build of every bundle has finished.
curl --silent --output /dev/null --max-time 30 http://127.0.0.1:3000/

# html-webpack-plugin reports the page's name before webpack writes the page.
sandbox="$(cat kolibri/core/content/build/sandbox_filename)"
[ -e "kolibri/core/content/static/sandbox/$sandbox" ]

page="$(curl --silent --fail --location --compressed --max-time 25 http://127.0.0.1:8000/)"
case "$page" in
  *"<title>Webpack Error</title>"*) exit 1 ;;
esac
