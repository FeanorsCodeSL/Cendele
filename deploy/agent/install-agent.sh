#!/bin/sh
set -eu

DEFAULT_RELEASE_BASE="https://github.com/FeanorsCodeSL/Cendele/releases"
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

workdir=""

cleanup() {
    if [ -n "$workdir" ] && [ -d "$workdir" ]; then
        rm -rf -- "$workdir"
    fi
}

trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

usage() {
    cat <<'EOF'
Usage: sudo sh install-agent.sh [install|upgrade|uninstall] [OPTIONS]

Options:
  --version vX.Y.Z|latest   Release version to install (default: latest)
  --method deb|tarball      Installation method (default: deb when dpkg is present)
  --purge                   Remove /var/lib/cendele, /etc/cendele, and managed cendele account on uninstall
  --force                   Remove customized /etc/systemd/system/cendele-agent.service and /usr/local/bin/cendele on manual uninstall
  --no-apt                  Install .deb via dpkg -i instead of apt-get
  --release-base URL        Release base URL (GitHub Releases URL or flat HTTP directory)
  --arch ARCH               Override detected host architecture (for testing)
  -h, --help                Show this help message
EOF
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

require_value() {
    if [ "$#" -lt 2 ] || [ -z "$2" ]; then
        echo "Option $1 requires a non-empty value." >&2
        usage >&2
        exit 2
    fi
}

uninstall_manual() {
    manual_purge="$1"
    managed_state=0
    if [ "$manual_purge" -eq 1 ]; then
        refuse_symlink "$INSTALL_META_DIR"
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

    if [ "$manual_purge" -eq 1 ]; then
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
}

has_manual_install() {
    [ -e "$BINARY_PATH" ] || [ -L "$BINARY_PATH" ] ||
    [ -e "$UNIT_PATH" ] || [ -L "$UNIT_PATH" ] ||
    [ -e "$DOC_DIR" ] || [ -L "$DOC_DIR" ]
}

run_uninstall() {
    pkg_status=""
    if command -v dpkg-query >/dev/null 2>&1; then
        pkg_status="$(dpkg-query -W -f='${Status}\n' cendele-agent 2>/dev/null || true)"
    fi
    manual_present=0
    if has_manual_install; then
        manual_present=1
    fi
    case "$pkg_status" in
        ""|*" not-installed")
            uninstall_manual "$purge"
            ;;
        *" config-files")
            if [ "$manual_present" -eq 1 ]; then
                if [ "$purge" -eq 1 ]; then
                    uninstall_manual 0
                    dpkg -P cendele-agent
                else
                    uninstall_manual 0
                fi
            elif [ "$purge" -eq 1 ]; then
                dpkg -P cendele-agent
            else
                echo "cendele-agent package is already removed; state in /var/lib/cendele and /etc/cendele was preserved."
            fi
            ;;
        *)
            if [ "$manual_present" -eq 1 ]; then
                uninstall_manual 0
            fi
            if [ "$purge" -eq 1 ]; then
                dpkg -P cendele-agent
            else
                dpkg -r cendele-agent
            fi
            ;;
    esac
}

is_concrete_download_base() {
    _cb="${1%/}"
    case "$_cb" in
        ""|*/latest/download|*/latest/download/*|*/download)
            return 1
            ;;
        http://*/download/*|https://*/download/*)
            return 0
            ;;
        *)
            return 1
            ;;
    esac
}

resolve_download_base() {
    base="${release_base%/}"
    download_base=""
    case "$base" in
        */releases)
            if [ "$version" != "latest" ]; then
                download_base="${base}/download/${tag_ver}"
            else
                resolved="$(curl -fsSL --proto "$curl_proto" --proto-redir "$curl_proto_redir" -o /dev/null -w '%{url_effective}' "${base}/latest" 2>/dev/null || true)"
                case "$resolved" in
                    */releases/tag/*)
                        resolved_tag="${resolved##*/releases/tag/}"
                        resolved_tag="${resolved_tag%%/*}"
                        resolved_tag="${resolved_tag%%\?*}"
                        resolved_tag="${resolved_tag%%#*}"
                        if [ -n "$resolved_tag" ] && [ "$resolved_tag" != "latest" ]; then
                            download_base="${base}/download/${resolved_tag}"
                        fi
                        ;;
                    */releases/download/*)
                        if is_concrete_download_base "$resolved"; then
                            download_base="${resolved%/}"
                        fi
                        ;;
                esac
                if [ -z "$download_base" ]; then
                    redirect_target="$(curl -fsS --proto "$curl_proto" -o /dev/null -w '%{redirect_url}' "${base}/latest/download/SHA256SUMS" 2>/dev/null || true)"
                    candidate=""
                    case "$redirect_target" in
                        http://*/SHA256SUMS|https://*/SHA256SUMS)
                            candidate="${redirect_target%/SHA256SUMS}"
                            ;;
                        /*/SHA256SUMS)
                            origin="$(printf '%s\n' "$base" | sed -E 's#^(https?://[^/]+).*#\1#')"
                            candidate="${origin}${redirect_target%/SHA256SUMS}"
                            ;;
                    esac
                    if [ -n "$candidate" ]; then
                        case "${candidate%/}" in
                            */latest/download|*/latest/download/*)
                                ;;
                            *)
                                download_base="${candidate%/}"
                                ;;
                        esac
                    fi
                fi
                if [ -z "$download_base" ]; then
                    resolved_dl="$(curl -fsSL --proto "$curl_proto" --proto-redir "$curl_proto_redir" -o /dev/null -w '%{url_effective}' "${base}/latest/download" 2>/dev/null || true)"
                    if is_concrete_download_base "$resolved_dl"; then
                        download_base="${resolved_dl%/}"
                    fi
                fi
                if [ -z "$download_base" ]; then
                    echo "Failed to resolve latest release download URL from ${base}." >&2
                    exit 1
                fi
            fi
            ;;
        */latest/download)
            redirect_target="$(curl -fsS --proto "$curl_proto" -o /dev/null -w '%{redirect_url}' "${base}/SHA256SUMS" 2>/dev/null || true)"
            candidate=""
            case "$redirect_target" in
                http://*/SHA256SUMS|https://*/SHA256SUMS)
                    candidate="${redirect_target%/SHA256SUMS}"
                    ;;
                /*/SHA256SUMS)
                    origin="$(printf '%s\n' "$base" | sed -E 's#^(https?://[^/]+).*#\1#')"
                    candidate="${origin}${redirect_target%/SHA256SUMS}"
                    ;;
            esac
            case "${candidate%/}" in
                ""|*/latest/download|*/latest/download/*)
                    echo "Failed to resolve concrete release tag from ${base}." >&2
                    exit 1
                    ;;
                *)
                    download_base="${candidate%/}"
                    ;;
            esac
            ;;
        *)
            download_base="$base"
            ;;
    esac
}

fetch_file() {
    if ! curl -fsSL --proto "$curl_proto" --proto-redir "$curl_proto_redir" -o "$2" -- "$1"; then
        echo "Failed to download $1." >&2
        exit 1
    fi
}

action=""
version="latest"
method=""
purge=0
force=0
no_apt=0
release_base="$DEFAULT_RELEASE_BASE"
arch_override=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        install|upgrade|uninstall)
            if [ -n "$action" ]; then
                echo "Unexpected extra action: $1" >&2
                usage >&2
                exit 2
            fi
            action="$1"
            ;;
        --version)
            require_value "$@"
            version="$2"
            shift
            ;;
        --version=*)
            version="${1#*=}"
            if [ -z "$version" ]; then
                echo "Option --version requires a non-empty value." >&2
                usage >&2
                exit 2
            fi
            ;;
        --method)
            require_value "$@"
            method="$2"
            shift
            ;;
        --method=*)
            method="${1#*=}"
            if [ -z "$method" ]; then
                echo "Option --method requires a non-empty value." >&2
                usage >&2
                exit 2
            fi
            ;;
        --purge)
            purge=1
            ;;
        --force)
            force=1
            ;;
        --no-apt)
            no_apt=1
            ;;
        --release-base)
            require_value "$@"
            release_base="$2"
            shift
            ;;
        --release-base=*)
            release_base="${1#*=}"
            if [ -z "$release_base" ]; then
                echo "Option --release-base requires a non-empty value." >&2
                usage >&2
                exit 2
            fi
            ;;
        --arch)
            require_value "$@"
            arch_override="$2"
            shift
            ;;
        --arch=*)
            arch_override="${1#*=}"
            if [ -z "$arch_override" ]; then
                echo "Option --arch requires a non-empty value." >&2
                usage >&2
                exit 2
            fi
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [ -z "$action" ]; then
    action="install"
fi

if [ -n "$method" ] && [ "$method" != "deb" ] && [ "$method" != "tarball" ]; then
    echo "Unsupported --method: $method (expected deb or tarball)." >&2
    usage >&2
    exit 2
fi

if [ "$action" != "uninstall" ] && { [ "$purge" -eq 1 ] || [ "$force" -eq 1 ]; }; then
    echo "--purge and --force are only valid with uninstall." >&2
    usage >&2
    exit 2
fi

case "$release_base" in
    https://*)
        curl_proto="=https"
        curl_proto_redir="=https"
        ;;
    http://*)
        curl_proto="=http,https"
        curl_proto_redir="=http,https"
        ;;
    *)
        echo "Unsupported --release-base URL (must start with https:// or http://): $release_base" >&2
        exit 2
        ;;
esac

raw_ver=""
tag_ver=""
deb_ver=""
if [ "$version" != "latest" ]; then
    raw_ver="${version#v}"
    case "$raw_ver" in
        *..*)
            echo "Invalid --version: $version" >&2
            exit 2
            ;;
    esac
    if ! printf '%s\n' "$raw_ver" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'; then
        echo "Invalid --version: $version (expected vX.Y.Z or latest)." >&2
        exit 2
    fi
    tag_ver="v${raw_ver}"
    deb_ver="$(printf '%s' "$raw_ver" | tr '-' '~')"
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "Root privileges are required (run with sudo)." >&2
    exit 2
fi

if [ "$action" = "uninstall" ]; then
    run_uninstall
    exit 0
fi

host_os="$(uname -s)"
if [ "$host_os" != Linux ]; then
    echo "Cendelë agent targets Linux ARM64 (DGX Spark) only; detected $host_os." >&2
    exit 1
fi

if [ -n "$arch_override" ]; then
    raw_arch="$arch_override"
else
    raw_arch="$(uname -m)"
fi
case "$raw_arch" in
    aarch64|arm64)
        arch="arm64"
        ;;
    *)
        echo "Cendelë agent targets DGX Spark ARM64 (aarch64/arm64) only; unsupported architecture: $raw_arch." >&2
        exit 1
        ;;
esac

if [ -z "$method" ]; then
    if command -v dpkg >/dev/null 2>&1; then
        method="deb"
    else
        method="tarball"
    fi
fi

if ! command -v curl >/dev/null 2>&1; then
    echo "Required command not found: curl" >&2
    exit 1
fi
if ! command -v sha256sum >/dev/null 2>&1; then
    echo "Required command not found: sha256sum" >&2
    exit 1
fi
if [ "$method" = "deb" ] && ! command -v dpkg >/dev/null 2>&1; then
    echo "Method deb requires dpkg." >&2
    exit 1
fi
if [ "$method" = "tarball" ] && ! command -v tar >/dev/null 2>&1; then
    echo "Method tarball requires tar." >&2
    exit 1
fi

expected_name=""
if [ -n "$raw_ver" ]; then
    case "$method" in
        deb)
            expected_name="cendele-agent_${deb_ver}_${arch}.deb"
            ;;
        tarball)
            expected_name="cendele-agent_${raw_ver}_linux_${arch}.tar.gz"
            ;;
    esac
fi

workdir="$(mktemp -d)"
chmod 0700 "$workdir"

resolve_download_base

sums_file="${workdir}/SHA256SUMS"
fetch_file "${download_base}/SHA256SUMS" "$sums_file"

matched_hash=""
matched_file=""
match_count=0
while IFS= read -r line || [ -n "$line" ]; do
    line="$(printf '%s' "$line" | tr -d '\r')"
    [ -n "$line" ] || continue
    hash_part="${line%%[[:space:]]*}"
    rest="${line#"$hash_part"}"
    rest="$(printf '%s' "$rest" | sed 's/^[[:space:]]*//')"
    rest="${rest#\*}"
    rest="${rest#./}"
    case "$hash_part" in
        *[!0-9a-fA-F]*)
            continue
            ;;
    esac
    if [ "${#hash_part}" -ne 64 ]; then
        continue
    fi
    case "$rest" in
        ""|.*|*/*|*..*|*[[:space:]]*)
            continue
            ;;
    esac
    is_match=0
    if [ -n "$expected_name" ]; then
        if [ "$rest" = "$expected_name" ]; then
            is_match=1
        fi
    else
        case "$method" in
            deb)
                case "$rest" in
                    cendele-agent_*_"$arch".deb)
                        is_match=1
                        ;;
                esac
                ;;
            tarball)
                case "$rest" in
                    cendele-agent_*_linux_"$arch".tar.gz)
                        is_match=1
                        ;;
                esac
                ;;
        esac
    fi
    if [ "$is_match" -eq 1 ]; then
        matched_hash="$(printf '%s' "$hash_part" | tr 'A-F' 'a-f')"
        matched_file="$rest"
        match_count=$((match_count + 1))
    fi
done < "$sums_file"

if [ "$match_count" -eq 0 ]; then
    echo "No matching release artifact entry found in SHA256SUMS." >&2
    exit 1
fi
if [ "$match_count" -gt 1 ]; then
    echo "Multiple matching release artifacts found in SHA256SUMS; specify --version." >&2
    exit 1
fi

artifact_path="${workdir}/${matched_file}"
fetch_file "${download_base}/${matched_file}" "$artifact_path"

verify_file="${workdir}/verify.sha256"
printf '%s  %s\n' "$matched_hash" "$artifact_path" > "$verify_file"
if ! sha256sum -c --status "$verify_file" 2>/dev/null; then
    actual_hash="$(file_sha256 "$artifact_path")"
    echo "SHA-256 verification failed for ${matched_file}: expected ${matched_hash}, got ${actual_hash}." >&2
    exit 1
fi

case "$method" in
    deb)
        if [ "$no_apt" -eq 0 ] && command -v apt-get >/dev/null 2>&1; then
            DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$artifact_path"
        else
            dpkg -i "$artifact_path"
        fi
        ;;
    tarball)
        if tar -tzf "$artifact_path" | grep -Eq '(^/|(^|/)\.\.(/|$))'; then
            echo "Refusing unsafe archive paths in ${matched_file}." >&2
            exit 1
        fi
        extract_dir="${workdir}/extract"
        mkdir -m 0700 "$extract_dir"
        tar -xzf "$artifact_path" -C "$extract_dir"
        bundle_dir="${extract_dir}/${matched_file%.tar.gz}"
        if [ ! -d "$bundle_dir" ]; then
            bundle_dir=""
            for entry in "$extract_dir"/*; do
                if [ -d "$entry" ] && [ -f "$entry/install.sh" ] && [ -f "$entry/cendele" ]; then
                    if [ -n "$bundle_dir" ]; then
                        echo "Ambiguous tarball layout in ${matched_file}." >&2
                        exit 1
                    fi
                    bundle_dir="$entry"
                fi
            done
        fi
        if [ -z "$bundle_dir" ] || [ ! -f "$bundle_dir/install.sh" ] || [ ! -f "$bundle_dir/cendele" ]; then
            echo "Archive ${matched_file} is missing install.sh or cendele." >&2
            exit 1
        fi
        sh "$bundle_dir/install.sh" "$bundle_dir/cendele"
        ;;
esac

if [ -f /var/lib/cendele/agent.json ]; then
    echo "Cendelë agent installed. Existing pairing credentials in /var/lib/cendele/agent.json were preserved."
else
    echo "Cendelë agent installed. Next steps:"
    echo "  1. Pair as the cendele account:"
    echo "     sudo -u cendele cendele agent pair --hub https://<HUB_HOST>:<PORT> --fingerprint <FINGERPRINT>"
    echo "  2. Enable and start the service:"
    echo "     sudo systemctl enable --now cendele-agent.service"
fi
