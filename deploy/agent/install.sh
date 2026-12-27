#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ ! -f "$1" ] || [ "$(id -u)" -ne 0 ]; then
    echo "Usage: sudo sh deploy/agent/install.sh PATH_TO_BINARY" >&2
    exit 2
fi

unit="$(dirname -- "$0")/cendele-agent.service"
test -f "$unit"
if ! getent passwd cendele >/dev/null; then
    useradd --system --user-group --home-dir /var/lib/cendele --no-create-home --shell /usr/sbin/nologin cendele
fi
if [ "$(id -u cendele)" = 0 ] || [ "$(id -Gn cendele)" != cendele ] ||
   [ "$(getent passwd cendele | cut -d: -f6-)" != /var/lib/cendele:/usr/sbin/nologin ]; then
    echo "The existing cendele account must be a dedicated unprivileged service account." >&2
    exit 1
fi

test ! -L /var/lib/cendele
test ! -L /etc/cendele
install -d -m 0700 -o cendele -g cendele /var/lib/cendele
install -d -m 0755 -o root -g root /etc/cendele
install -D -m 0755 -o root -g root -- "$1" /usr/local/bin/cendele
install -D -m 0644 -o root -g root -- "$unit" /etc/systemd/system/cendele-agent.service
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload
fi
echo "Installed Cendelë. Pair as the cendele account before enabling cendele-agent.service."
