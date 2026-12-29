#!/bin/sh
set -eu

STOCK_UNIT_SHA256="eb1e02cbed51525c26676c42c86ef252e3ae90eeaee40d3a123f7d96edb8a452"
UNIT_PATH="/etc/systemd/system/cendele-agent.service"
WANTS_LINK="/etc/systemd/system/multi-user.target.wants/cendele-agent.service"
BINARY_PATH="/usr/local/bin/cendele"
DOC_DIR="/usr/local/share/doc/cendele-agent"
STATE_DIR="/var/lib/cendele"
CONFIG_DIR="/etc/cendele"
INSTALL_META_DIR="/var/lib/cendele-install"
CONFIGURED_MARKER="${INSTALL_META_DIR}/configured"
ACCOUNT_MARKER="${INSTALL_META_DIR}/created-account"

usage() {
    echo "Usage: sudo sh deploy/agent/uninstall.sh [--purge] [--force]"
}

systemd_active() {
    [ -d /run/systemd/system ] || [ "${CENDELE_SYSTEMCTL_TEST:-0}" = 1 ]
}

refuse_symlink() {
    if [ -L "$1" ]; then
        echo "Refusing to remove symlink: $1" >&2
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

file_sha256() {
    sha256sum -- "$1" | cut -d' ' -f1
}

is_root_marker() {
    [ ! -L "$INSTALL_META_DIR" ] && [ -d "$INSTALL_META_DIR" ] &&
    [ "$(stat -c '%u' "$INSTALL_META_DIR")" = 0 ] &&
    [ ! -L "$1" ] && [ -f "$1" ] && [ "$(stat -c '%u' "$1")" = 0 ]
}

is_dedicated_service_account() {
    getent passwd cendele >/dev/null 2>&1 || return 1
    [ "$(id -u cendele)" != 0 ] &&
    [ "$(id -Gn cendele)" = cendele ] &&
    [ "$(getent passwd cendele | cut -d: -f6-)" = /var/lib/cendele:/usr/sbin/nologin ]
}

purge=0
force=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --purge)
            purge=1
            ;;
        --force)
            force=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [ "$(id -u)" -ne 0 ]; then
    usage >&2
    exit 2
fi

if [ "$purge" -eq 1 ]; then
    refuse_symlink "$INSTALL_META_DIR"
    managed_state=0
    if is_root_marker "$CONFIGURED_MARKER"; then
        managed_state=1
        ensure_dir_safe "$STATE_DIR"
        ensure_dir_safe "$CONFIG_DIR"
    fi
fi

preserve_custom_unit=0
if [ -L "$UNIT_PATH" ]; then
    preserve_custom_unit=1
    echo "Warning: preserving symlinked unit $UNIT_PATH and manual artifacts." >&2
elif [ -f "$UNIT_PATH" ]; then
    unit_sha="$(file_sha256 "$UNIT_PATH")"
    if [ "$unit_sha" != "$STOCK_UNIT_SHA256" ] && [ "$force" -ne 1 ]; then
        preserve_custom_unit=1
        echo "Warning: preserving customized unit $UNIT_PATH and $BINARY_PATH (pass --force to remove them)." >&2
    fi
elif [ -e "$UNIT_PATH" ]; then
    preserve_custom_unit=1
    echo "Warning: preserving non-regular unit $UNIT_PATH and manual artifacts." >&2
fi

if [ "$preserve_custom_unit" -eq 0 ]; then
    if systemd_active; then
        systemctl disable --now cendele-agent.service || true
    fi

    if [ -L "$BINARY_PATH" ]; then
        echo "Warning: skipping symlinked binary $BINARY_PATH." >&2
    elif [ -f "$BINARY_PATH" ]; then
        rm -f -- "$BINARY_PATH"
    fi

    if [ -L "$DOC_DIR" ]; then
        echo "Warning: skipping symlinked documentation directory $DOC_DIR." >&2
    elif [ -d "$DOC_DIR" ]; then
        rm -rf -- "$DOC_DIR"
    fi

    if [ -f "$UNIT_PATH" ] && [ ! -L "$UNIT_PATH" ]; then
        rm -f -- "$UNIT_PATH"
        if [ -L "$WANTS_LINK" ] && [ "$(readlink "$WANTS_LINK" 2>/dev/null || true)" = "$UNIT_PATH" ]; then
            rm -f -- "$WANTS_LINK"
        fi
    fi

    if systemd_active; then
        systemctl daemon-reload
    fi
fi

if [ "$purge" -eq 1 ]; then
    managed_account=0
    if is_root_marker "$ACCOUNT_MARKER"; then
        managed_account=1
    fi
    if [ "$managed_state" -eq 1 ]; then
        if [ -d "$STATE_DIR" ] && [ ! -L "$STATE_DIR" ]; then
            rm -rf -- "$STATE_DIR"
        fi
        if [ -d "$CONFIG_DIR" ] && [ ! -L "$CONFIG_DIR" ]; then
            rm -rf -- "$CONFIG_DIR"
        fi
    else
        echo "Preserving /var/lib/cendele and /etc/cendele (no root-owned Cendelë install record)." >&2
    fi
    if [ "$managed_account" -eq 1 ] && getent passwd cendele >/dev/null 2>&1; then
        if is_dedicated_service_account; then
            userdel cendele
            if getent group cendele >/dev/null 2>&1; then
                group_members="$(getent group cendele | cut -d: -f4)"
                if [ -z "$group_members" ]; then
                    groupdel cendele 2>/dev/null || true
                fi
            fi
        else
            echo "Warning: preserving cendele account because it is not a dedicated service account." >&2
        fi
    elif getent passwd cendele >/dev/null 2>&1; then
        echo "Preserving pre-existing cendele account."
    fi
    removed_marker=0
    if is_root_marker "$CONFIGURED_MARKER"; then
        rm -f -- "$CONFIGURED_MARKER"
        removed_marker=1
    fi
    if is_root_marker "$ACCOUNT_MARKER"; then
        rm -f -- "$ACCOUNT_MARKER"
        removed_marker=1
    fi
    if [ "$removed_marker" -eq 1 ] && [ ! -L "$INSTALL_META_DIR" ] && [ -d "$INSTALL_META_DIR" ] && [ "$(stat -c '%u' "$INSTALL_META_DIR" 2>/dev/null || true)" = 0 ]; then
        rmdir -- "$INSTALL_META_DIR" 2>/dev/null || true
    fi
    echo "Removed Cendelë agent and purged managed local state."
else
    echo "Removed Cendelë agent. Preserved /var/lib/cendele, /etc/cendele, and the cendele account."
fi
