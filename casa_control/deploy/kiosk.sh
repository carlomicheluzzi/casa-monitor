#!/bin/sh
set -eu
# The page must remain usable without the home LAN or Internet.
while ! curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:8780/api/state >/dev/null; do
    sleep 2
done
exec /usr/bin/chromium \
    --ozone-platform=wayland \
    --kiosk --no-first-run --no-default-browser-check \
    --disable-session-crashed-bubble --noerrdialogs \
    --disable-features=Translate,TranslateUI --accept-lang=it-IT,it \
    --password-store=basic \
    --autoplay-policy=no-user-gesture-required \
    --user-data-dir="$HOME/.local/share/casa-control/chromium" \
    --disk-cache-size=33554432 --lang=it \
    http://127.0.0.1:8780/
