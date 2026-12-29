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
    [ "$(id -u cendele)" -gt 0 ] &&
    [ "$(id -Gn cendele)" = cendele ] &&
    [ "$(getent passwd cendele | cut -d: -f6-)" = /var/lib/cendele:/usr/sbin/nologin ]
}

check_purge_targets() {
    refuse_symlink "$INSTALL_META_DIR"
    if is_root_marker "$CONFIGURED_MARKER"; then
        ensure_dir_safe "$STATE_DIR"
        ensure_dir_safe "$CONFIG_DIR"
    fi
}

remove_empty_group() {
    group_entry="$(getent group cendele)" || return 0
    case "$group_entry" in
        cendele:*:"$1":) ;;
        *) return 0 ;;
    esac
    accounts="$(getent passwd)" || return 0
    if printf '%s\n' "$accounts" | awk -F: -v gid="$1" '$4 == gid { exit 1 }'; then
        groupdel cendele || true
    fi
}

remove_managed_account() {
    getent passwd cendele >/dev/null 2>&1 || return 0
    if ! is_dedicated_service_account; then
        echo "Warning: preserving cendele account because it is not a dedicated service account." >&2
        return 0
    fi
    account_gid="$(id -g cendele)"
    userdel cendele || {
        status=$?
        echo "Could not remove the cendele account. If it is busy, stop its processes and retry the same purge command." >&2
        exit "$status"
    }
    remove_empty_group "$account_gid"
}

purge_managed_state() {
    check_purge_targets
    removed_marker=0
    if is_root_marker "$CONFIGURED_MARKER"; then
        rm -rf -- "$STATE_DIR" "$CONFIG_DIR"
        rm -f -- "$CONFIGURED_MARKER"
        removed_marker=1
    else
        echo "Preserving /var/lib/cendele and /etc/cendele (no root-owned Cendelë install record)." >&2
    fi
    if is_root_marker "$ACCOUNT_MARKER"; then
        remove_managed_account
        rm -f -- "$ACCOUNT_MARKER"
        removed_marker=1
    elif getent passwd cendele >/dev/null 2>&1; then
        echo "Preserving pre-existing cendele account."
    fi
    if [ "$removed_marker" -eq 1 ]; then
        rmdir -- "$INSTALL_META_DIR" 2>/dev/null || true
    fi
}

has_manual_install() {
    [ -e "$BINARY_PATH" ] || [ -L "$BINARY_PATH" ] ||
    [ -e "$UNIT_PATH" ] || [ -L "$UNIT_PATH" ] ||
    [ -e "$DOC_DIR" ] || [ -L "$DOC_DIR" ]
}

remove_manual_artifacts() {
    preserve_custom_unit=0
    if [ -L "$UNIT_PATH" ]; then
        preserve_custom_unit=1
        echo "Warning: preserving symlinked unit $UNIT_PATH and manual artifacts." >&2
    elif [ -f "$UNIT_PATH" ]; then
        unit_sha="$(file_sha256 "$UNIT_PATH")"
        if [ "$unit_sha" != "$STOCK_UNIT_SHA256" ] && [ "$1" -ne 1 ]; then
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
}

uninstall_manual() {
    if [ "$1" -eq 1 ]; then
        check_purge_targets
    fi
    remove_manual_artifacts "$2"
    if [ "$1" -eq 1 ]; then
        purge_managed_state
        echo "Removed Cendelë agent and purged managed local state."
    else
        echo "Removed Cendelë agent. Preserved /var/lib/cendele, /etc/cendele, and the cendele account."
    fi
}
