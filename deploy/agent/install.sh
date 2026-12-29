#!/bin/sh
set -eu

refuse_symlink() {
    if [ -L "$1" ]; then
        echo "Refusing to operate on symlink: $1" >&2
        exit 1
    fi
}

ensure_dir_safe() {
    refuse_symlink "$1"
    if [ -e "$1" ] && [ ! -d "$1" ]; then
        echo "Expected directory at $1." >&2
        exit 1
    fi
}

if [ "$#" -ne 1 ] || [ ! -f "$1" ] || [ "$(id -u)" -ne 0 ]; then
    echo "Usage: sudo sh deploy/agent/install.sh PATH_TO_BINARY" >&2
    exit 2
fi

unit="$(dirname -- "$0")/cendele-agent.service"
if [ ! -f "$unit" ]; then
    echo "Missing service unit: $unit" >&2
    exit 1
fi

ensure_dir_safe /var/lib/cendele
ensure_dir_safe /etc/cendele
ensure_dir_safe /var/lib/cendele-install
refuse_symlink /usr/local/bin/cendele
refuse_symlink /etc/systemd/system/cendele-agent.service

source_dir="$(dirname -- "$1")"
for notice in curl-COPYING curl-version nvidia-COPYING; do
    if [ -f "$source_dir/$notice" ]; then
        ensure_dir_safe /usr/local/share/doc/cendele-agent
        refuse_symlink "/usr/local/share/doc/cendele-agent/$notice"
    fi
done

created_account=0
if ! getent passwd cendele >/dev/null; then
    useradd --system --user-group --home-dir /var/lib/cendele --no-create-home --shell /usr/sbin/nologin cendele
    created_account=1
fi
if [ "$(id -u cendele)" = 0 ] || [ "$(id -Gn cendele)" != cendele ] ||
   [ "$(getent passwd cendele | cut -d: -f6-)" != /var/lib/cendele:/usr/sbin/nologin ]; then
    echo "The existing cendele account must be a dedicated unprivileged service account." >&2
    exit 1
fi

install -d -m 0700 -o root -g root /var/lib/cendele-install
if [ "$created_account" -eq 1 ]; then
    if [ -L /var/lib/cendele-install/created-account ] || [ -d /var/lib/cendele-install/created-account ]; then
        echo "Refusing to overwrite unexpected managed-account marker path." >&2
        exit 1
    fi
    install -m 0600 -o root -g root /dev/null /var/lib/cendele-install/created-account
fi
install -d -m 0700 -o cendele -g cendele /var/lib/cendele
install -d -m 0755 -o root -g root /etc/cendele
install -D -m 0755 -o root -g root -- "$1" /usr/local/bin/cendele
install -D -m 0644 -o root -g root -- "$unit" /etc/systemd/system/cendele-agent.service
if [ -L /var/lib/cendele-install/configured ] || [ -d /var/lib/cendele-install/configured ]; then
    echo "Refusing to overwrite unexpected install metadata marker path." >&2
    exit 1
fi
install -m 0600 -o root -g root /dev/null /var/lib/cendele-install/configured

for notice in curl-COPYING curl-version nvidia-COPYING; do
    if [ -f "$source_dir/$notice" ]; then
        install -d -m 0755 -o root -g root /usr/local/share/doc/cendele-agent
        install -m 0644 -o root -g root -- "$source_dir/$notice" "/usr/local/share/doc/cendele-agent/$notice"
    fi
done

if [ -d /run/systemd/system ] || [ "${CENDELE_SYSTEMCTL_TEST:-0}" = 1 ]; then
    systemctl daemon-reload
    if systemctl is-active --quiet cendele-agent.service; then
        systemctl restart cendele-agent.service
    fi
fi

if [ -f /var/lib/cendele/agent.json ]; then
    echo "Updated Cendelë. Existing pairing credentials in /var/lib/cendele/agent.json were preserved."
else
    echo "Installed Cendelë. Pair as the cendele account before enabling cendele-agent.service."
fi
