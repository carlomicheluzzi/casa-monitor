#!/bin/sh
# Request router advertisements only while connected Wi-Fi lacks global IPv6.
# No static prefixes, routes, router settings or device commands are written.
set -eu
[ "${1:-}" = wlan0 ] && [ "${2:-}" = up ] || exit 0
[ -x /usr/bin/rdisc6 ] || exit 0
/usr/bin/grep -q '^up$' /sys/class/net/wlan0/operstate || exit 0
if /usr/sbin/ip -6 address show dev "$1" scope global | /usr/bin/grep -q 'inet6 '; then
    exit 0
fi
# Listen for all routers, including the LAN router and Thread border routers.
/usr/bin/timeout 6 /usr/bin/rdisc6 -n -q -m -r 2 -w 1000 "$1" >/dev/null 2>&1 || :
