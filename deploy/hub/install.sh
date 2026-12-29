#!/bin/sh
set -eu

unset CENDELE_IMAGE CENDELE_BIND CENDELE_PORT

DEFAULT_IMAGE_REPO="ghcr.io/feanorscodesl/cendele-hub"
DEFAULT_RELEASE_BASE="https://github.com/FeanorsCodeSL/Cendele/releases"
DEFAULT_PROJECT="cendele-hub"
DEFAULT_PORT="8443"
MARKER_NAME=".cendele-hub-install"
MANAGED_ID="cendele-hub-installer"

ACTION=""
HOST_NAME=""
BIND_IP=""
ALLOW_PUBLIC_BIND=0
PORT="$DEFAULT_PORT"
INSTALL_DIR=""
VERSION="latest"
VERSION_EXPLICIT=0
IMAGE_OVERRIDE=""
COMPOSE_FILE=""
PROJECT="$DEFAULT_PROJECT"
PROJECT_EXPLICIT=0
RELEASE_BASE="$DEFAULT_RELEASE_BASE"
NO_PULL=0
PURGE=0

WORK_TMP=""
RESOLVED_DOWNLOAD_BASE=""
RESOLVED_TAG=""
COMPOSE_FILE_ARG=""
COMPOSE_ENV_FILE=""
COMPOSE_ENV_IMAGE=""
COMPOSE_ENV_BIND=""
COMPOSE_ENV_PORT=""
MARKER_MANAGED_BY=""
MARKER_PROJECT=""
MARKER_VOLUME=""

cleanup() {
    if [ -n "$WORK_TMP" ] && [ -d "$WORK_TMP" ]; then
        rm -rf -- "$WORK_TMP"
    fi
}

trap cleanup EXIT INT TERM HUP

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}

usage_error() {
    printf 'Error: %s\n' "$1" >&2
    exit 2
}

print_usage() {
    cat <<'EOF'
Usage: install.sh [install|upgrade|uninstall] [OPTIONS]

Actions:
  install                 Install and initialize the Cendele Hub (default)
  upgrade                 Recreate an installed Hub on a new image version
  uninstall               Stop and remove the Hub container (keeps /data by default)

Options:
  --name HOST             Hub DNS name or private IPv4/IPv6 address
  --bind IP               Host IP address to bind the Hub port
  --allow-public-bind     Allow binding wildcard or public IP addresses
  --port PORT             Host TCP port to publish (default: 8443)
  --dir PATH              Installation directory (default: $HOME/cendele-hub)
  --version TAG|latest    Release tag or latest (default: latest)
  --image IMAGE           Explicit Hub container image reference
  --compose-file PATH     Use a local compose.yaml instead of downloading
  --project NAME          Docker Compose project name (default: cendele-hub)
  --release-base URL      Release base URL
  --no-pull               Skip pulling the container image
  --purge                 Remove state volume and managed files on uninstall
  -h, --help              Show this help message
EOF
}

require_value() {
    if [ "$2" -lt 2 ]; then
        usage_error "Option $1 requires a value."
    fi
}

normalize_dir() {
    _nd_val="$1"
    if [ -z "$_nd_val" ]; then
        usage_error "Installation directory cannot be empty."
    fi
    while [ "$_nd_val" != "/" ]; do
        case "$_nd_val" in
            */) _nd_val="${_nd_val%/}" ;;
            *) break ;;
        esac
    done
    if [ "$_nd_val" = "/" ]; then
        fail "Refusing to use '/' as installation directory."
    fi
    printf '%s' "$_nd_val"
}

validate_safe_value() {
    _vs_label="$1"
    _vs_val="$2"
    if [ -z "$_vs_val" ]; then
        usage_error "${_vs_label} cannot be empty."
    fi
    if ! printf '%s' "$_vs_val" | awk '
        BEGIN { ok = 1 }
        NR > 1 { ok = 0 }
        /[\r\n\t "#$'"'"'`\\]/ { ok = 0 }
        {
            for (i = 1; i <= length($0); i++) {
                c = substr($0, i, 1)
                if (c < "!" || c > "~") ok = 0
            }
        }
        END { exit(ok ? 0 : 1) }
    '; then
        usage_error "Invalid characters in ${_vs_label}."
    fi
}

validate_project_name() {
    if ! printf '%s\n' "$1" | awk 'NR==1 && /^[a-z0-9][a-z0-9_-]*$/ { ok=1 } END { exit(ok ? 0 : 1) }'; then
        usage_error "Invalid --project name '$1'. Use lowercase letters, digits, hyphens, and underscores."
    fi
}

validate_port() {
    case "$1" in
        ""|*[!0-9]*|0*)
            usage_error "Invalid --port '$1'. Port must be an integer between 1 and 65535."
            ;;
    esac
    if [ "$1" -lt 1 ] || [ "$1" -gt 65535 ]; then
        usage_error "Invalid --port '$1'. Port must be an integer between 1 and 65535."
    fi
}

validate_version() {
    if [ "$1" = "latest" ]; then
        return 0
    fi
    if ! printf '%s\n' "$1" | awk 'NR==1 && /^[A-Za-z0-9][A-Za-z0-9._+-]*$/ && index($0, "..") == 0 { ok=1 } END { exit(ok ? 0 : 1) }'; then
        usage_error "Invalid --version '$1'."
    fi
}

validate_release_base() {
    validate_safe_value "--release-base" "$1"
    case "$1" in
        https://*|http://*) ;;
        *) usage_error "--release-base must start with https:// or http://." ;;
    esac
}

unwrap_host() {
    _uh_val="$1"
    case "$_uh_val" in
        \[*\])
            _uh_inner="${_uh_val#\[}"
            _uh_inner="${_uh_inner%\]}"
            case "$_uh_inner" in
                *:*) printf '%s' "$_uh_inner" ;;
                *) printf '%s' "$_uh_val" ;;
            esac
            ;;
        *)
            printf '%s' "$_uh_val"
            ;;
    esac
}

classify_address() {
    awk -v raw="$1" '
        function hexval(s,   i, c, v, pos) {
            if (length(s) < 1 || length(s) > 4) return -1
            s = tolower(s)
            v = 0
            for (i = 1; i <= length(s); i++) {
                c = substr(s, i, 1)
                pos = index("0123456789abcdef", c)
                if (pos == 0) return -1
                v = v * 16 + (pos - 1)
            }
            return v
        }
        function parse_ipv4(s, out,   n, i) {
            if (s !~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/) return 0
            n = split(s, out, ".")
            if (n != 4) return 0
            for (i = 1; i <= 4; i++) {
                if (length(out[i]) < 1 || length(out[i]) > 3) return 0
                if (out[i] ~ /^0[0-9]/) return 0
                out[i] = out[i] + 0
                if (out[i] < 0 || out[i] > 255) return 0
            }
            return 1
        }
        function classify_ipv4(s,   o) {
            if (!parse_ipv4(s, o)) return "invalid"
            if (o[1] == 0 && o[2] == 0 && o[3] == 0 && o[4] == 0) return "wildcard_v4"
            if (o[1] == 10) return "private_v4"
            if (o[1] == 172 && o[2] >= 16 && o[2] <= 31) return "private_v4"
            if (o[1] == 192 && o[2] == 168) return "private_v4"
            if (o[1] == 127) return "private_v4"
            if (o[1] == 100 && o[2] >= 64 && o[2] <= 127) return "private_v4"
            if (o[1] == 169 && o[2] == 254) return "private_v4"
            return "public_v4"
        }
        function classify_ipv6(s,   work, last_colon, prefix, v4part, o, hi, lo, dbl, left, right, nleft, nright, L, R, G, V, i, k, fill, all_zero, first7_zero) {
            if (s == "" || s !~ /^[0-9A-Fa-f:.]+$/) return "invalid"
            work = s
            if (index(work, ".") > 0) {
                last_colon = 0
                for (i = length(work); i >= 1; i--) {
                    if (substr(work, i, 1) == ":") {
                        last_colon = i
                        break
                    }
                }
                if (last_colon == 0) return "invalid"
                prefix = substr(work, 1, last_colon)
                v4part = substr(work, last_colon + 1)
                if (index(prefix, ".") > 0) return "invalid"
                if (!parse_ipv4(v4part, o)) return "invalid"
                hi = o[1] * 256 + o[2]
                lo = o[3] * 256 + o[4]
                work = prefix sprintf("%x:%x", hi, lo)
            }
            if (index(work, ":::") > 0) return "invalid"
            dbl = index(work, "::")
            if (dbl > 0) {
                left = substr(work, 1, dbl - 1)
                right = substr(work, dbl + 2)
                if (index(right, "::") > 0) return "invalid"
                if (left != "" && (substr(left, 1, 1) == ":" || substr(left, length(left), 1) == ":")) return "invalid"
                if (right != "" && (substr(right, 1, 1) == ":" || substr(right, length(right), 1) == ":")) return "invalid"
                nleft = (left == "") ? 0 : split(left, L, ":")
                nright = (right == "") ? 0 : split(right, R, ":")
                if (nleft + nright > 7) return "invalid"
                fill = 8 - nleft - nright
                k = 0
                for (i = 1; i <= nleft; i++) {
                    if (L[i] == "") return "invalid"
                    G[++k] = L[i]
                }
                for (i = 1; i <= fill; i++) {
                    G[++k] = "0"
                }
                for (i = 1; i <= nright; i++) {
                    if (R[i] == "") return "invalid"
                    G[++k] = R[i]
                }
            } else {
                if (substr(work, 1, 1) == ":" || substr(work, length(work), 1) == ":") return "invalid"
                if (split(work, G, ":") != 8) return "invalid"
            }
            all_zero = 1
            first7_zero = 1
            for (i = 1; i <= 8; i++) {
                V[i] = hexval(G[i])
                if (V[i] < 0) return "invalid"
                if (V[i] != 0) {
                    all_zero = 0
                    if (i <= 7) first7_zero = 0
                }
            }
            if (all_zero) return "wildcard_v6"
            if (first7_zero && V[8] == 1) return "private_v6"
            if (V[1] >= 64512 && V[1] <= 65023) return "private_v6"
            if (V[1] >= 65152 && V[1] <= 65215) return "private_v6"
            return "public_v6"
        }
        function is_valid_dns(s,   n, labels, i, has_alpha) {
            if (length(s) < 1 || length(s) > 253) return 0
            if (substr(s, 1, 1) == "." || substr(s, length(s), 1) == ".") return 0
            n = split(s, labels, ".")
            has_alpha = 0
            for (i = 1; i <= n; i++) {
                if (length(labels[i]) < 1 || length(labels[i]) > 63) return 0
                if (labels[i] !~ /^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?$/) return 0
                if (labels[i] ~ /[A-Za-z]/) has_alpha = 1
            }
            return has_alpha
        }
        BEGIN {
            if (raw == "") {
                print "invalid"
            } else if (index(raw, ":") > 0) {
                print classify_ipv6(raw)
            } else if (raw ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/) {
                print classify_ipv4(raw)
            } else if (is_valid_dns(raw)) {
                print "dns"
            } else {
                print "invalid"
            }
        }
    '
}

format_hub_url() {
    case "$1" in
        *:*) printf 'https://[%s]:%s/' "$1" "$2" ;;
        *) printf 'https://%s:%s/' "$1" "$2" ;;
    esac
}

make_work_tmp() {
    if [ -z "$WORK_TMP" ]; then
        _mwt_base="${TMPDIR:-/tmp}"
        _mwt_base="${_mwt_base%/}"
        WORK_TMP="$(umask 077 && mktemp -d "${_mwt_base}/cendele-hub-install.XXXXXX")"
        chmod 700 "$WORK_TMP"
    fi
}

ensure_not_symlink() {
    if [ -L "$1" ]; then
        fail "Refusing symlinked path: $1"
    fi
}

ensure_safe_dir_and_files() {
    _es_dir="$1"
    ensure_not_symlink "$_es_dir"
    if [ -e "$_es_dir" ] && [ ! -d "$_es_dir" ]; then
        fail "Installation path exists and is not a directory: $_es_dir"
    fi
    for _es_name in compose.yaml .env cendele.crt "$MARKER_NAME"; do
        _es_path="${_es_dir}/${_es_name}"
        ensure_not_symlink "$_es_path"
        if [ -e "$_es_path" ] && [ ! -f "$_es_path" ]; then
            fail "Managed path exists and is not a regular file: $_es_path"
        fi
    done
}

sha256_stdin() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum | awk '{print tolower($1)}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 | awk '{print tolower($1)}'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 | awk '{print tolower($NF)}'
    else
        fail "No SHA-256 tool found (expected sha256sum, shasum, or openssl)."
    fi
}

sha256_file() {
    sha256_stdin < "$1"
}

cert_der_sha256() {
    _cd_cert="$1"
    make_work_tmp
    _cd_der="${WORK_TMP}/issuer.der"
    _cd_b64="${WORK_TMP}/issuer.b64"
    rm -f -- "$_cd_der" "$_cd_b64"
    if command -v openssl >/dev/null 2>&1; then
        if ! openssl x509 -in "$_cd_cert" -outform der -out "$_cd_der" >/dev/null 2>&1; then
            fail "Failed to decode X.509 certificate $_cd_cert."
        fi
    else
        if printf 'QQ==' | base64 -d >/dev/null 2>&1; then
            _cd_b64_flag="-d"
        elif printf 'QQ==' | base64 -D >/dev/null 2>&1; then
            _cd_b64_flag="-D"
        else
            fail "Cannot compute DER SHA-256 fingerprint: neither openssl nor base64 decoder is available."
        fi
        if ! awk '
            BEGIN { inside = 0; closed = 0; lines = 0 }
            { sub(/\r$/, "") }
            /^-----BEGIN CERTIFICATE-----$/ {
                if (inside || closed) exit 1
                inside = 1
                next
            }
            /^-----END CERTIFICATE-----$/ {
                if (!inside) exit 1
                inside = 0
                closed = 1
                next
            }
            inside {
                gsub(/[ \t\r\n]/, "")
                if (length($0) > 0) {
                    if ($0 !~ /^[A-Za-z0-9+\/=]+$/) exit 1
                    print $0
                    lines++
                }
            }
            END { exit((closed && !inside && lines > 0) ? 0 : 1) }
        ' "$_cd_cert" > "$_cd_b64"; then
            fail "Malformed PEM certificate $_cd_cert."
        fi
        if ! base64 "$_cd_b64_flag" < "$_cd_b64" > "$_cd_der" 2>/dev/null; then
            fail "Failed to base64-decode certificate $_cd_cert."
        fi
    fi
    if [ ! -s "$_cd_der" ]; then
        fail "Decoded DER certificate for $_cd_cert is empty."
    fi
    if ! od -An -v -tx1 "$_cd_der" 2>/dev/null | awk '
        function h2d(s,   i, c, v) {
            s = tolower(s)
            v = 0
            for (i = 1; i <= length(s); i++) {
                c = index("0123456789abcdef", substr(s, i, 1)) - 1
                if (c < 0) return -1
                v = v * 16 + c
            }
            return v
        }
        {
            for (i = 1; i <= NF; i++) {
                n++
                b[n] = tolower($i)
            }
        }
        END {
            if (n < 64) exit 1
            if (b[1] != "30") exit 1
            l1 = h2d(b[2])
            if (l1 < 0 || l1 == 128) exit 1
            if (l1 < 128) {
                hdr = 2
                clen = l1
            } else {
                noct = l1 - 128
                if (noct < 1 || noct > 4 || 2 + noct >= n) exit 1
                first_len = h2d(b[3])
                if (first_len <= 0) exit 1
                clen = 0
                for (i = 1; i <= noct; i++) {
                    oct = h2d(b[2 + i])
                    if (oct < 0) exit 1
                    clen = clen * 256 + oct
                }
                if (clen < 128) exit 1
                hdr = 2 + noct
            }
            if (hdr + clen != n) exit 1
            if (b[hdr + 1] != "30") exit 1
            exit 0
        }
    '; then
        fail "Decoded DER certificate for $_cd_cert is not a valid ASN.1 X.509 SEQUENCE."
    fi
    _cd_hash="$(sha256_file "$_cd_der")"
    if ! printf '%s\n' "$_cd_hash" | awk 'NR==1 && length($0) == 64 && /^[0-9a-f]+$/ { ok=1 } END { exit(ok ? 0 : 1) }'; then
        fail "Failed to compute DER SHA-256 fingerprint for $_cd_cert."
    fi
    printf '%s' "$_cd_hash"
}

http_download() {
    _hd_url="$1"
    _hd_out="$2"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https,http' -o "$_hd_out" "$_hd_url"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$_hd_out" "$_hd_url"
    else
        fail "Neither curl nor wget is available to download release files."
    fi
}

http_effective_url() {
    _he_url="$1"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https,http' -o /dev/null -w '%{url_effective}' "$_he_url"
    elif command -v wget >/dev/null 2>&1; then
        wget --spider -S --max-redirect=5 "$_he_url" 2>&1 | awk '
            BEGIN { last = "" }
            /^[ \t]*[Ll]ocation:[ \t]*/ {
                sub(/^[ \t]*[Ll]ocation:[ \t]*/, "")
                sub(/\r$/, "")
                sub(/[ \t]+$/, "")
                last = $0
            }
            END { if (last != "") print last }
        '
    else
        return 1
    fi
}

http_single_redirect() {
    _hs_url="$1"
    if command -v curl >/dev/null 2>&1; then
        curl -fsS --proto '=https,http' -o /dev/null -w '%{redirect_url}' "$_hs_url"
    elif command -v wget >/dev/null 2>&1; then
        wget --spider -S --max-redirect=0 "$_hs_url" 2>&1 | awk '
            /^[ \t]*[Ll]ocation:[ \t]*/ {
                sub(/^[ \t]*[Ll]ocation:[ \t]*/, "")
                sub(/\r$/, "")
                sub(/[ \t]+$/, "")
                print $0
                exit
            }
        '
    else
        return 1
    fi
}

resolve_release_download_base() {
    _rr_base="${RELEASE_BASE%/}"
    RESOLVED_DOWNLOAD_BASE=""
    RESOLVED_TAG=""
    if [ "$VERSION" != "latest" ]; then
        RESOLVED_DOWNLOAD_BASE="${_rr_base}/download/${VERSION}"
        RESOLVED_TAG="$VERSION"
        return 0
    fi
    _rr_final="$(http_effective_url "${_rr_base}/latest" 2>/dev/null || true)"
    _rr_final="${_rr_final%%\?*}"
    _rr_final="${_rr_final%%#*}"
    _rr_final="${_rr_final%/}"
    case "$_rr_final" in
        */tag/*)
            _rr_prefix="${_rr_final%%/tag/*}"
            _rr_rest="${_rr_final#*/tag/}"
            _rr_tag="${_rr_rest%%/*}"
            if [ -n "$_rr_tag" ]; then
                RESOLVED_DOWNLOAD_BASE="${_rr_prefix}/download/${_rr_tag}"
                RESOLVED_TAG="$_rr_tag"
                return 0
            fi
            ;;
        */download/*)
            _rr_prefix="${_rr_final%%/download/*}"
            _rr_rest="${_rr_final#*/download/}"
            _rr_tag="${_rr_rest%%/*}"
            if [ -n "$_rr_tag" ]; then
                RESOLVED_DOWNLOAD_BASE="${_rr_prefix}/download/${_rr_tag}"
                RESOLVED_TAG="$_rr_tag"
                return 0
            fi
            ;;
    esac
    _rr_loc="$(http_single_redirect "${_rr_base}/latest/download/SHA256SUMS" 2>/dev/null || true)"
    _rr_loc="${_rr_loc%%\?*}"
    _rr_loc="${_rr_loc%%#*}"
    case "$_rr_loc" in
        */download/*/SHA256SUMS)
            _rr_dir="${_rr_loc%/SHA256SUMS}"
            case "$_rr_dir" in
                http://*|https://*) ;;
                /*)
                    _rr_origin="$(printf '%s' "$_rr_base" | awk -F/ '{print $1 "//" $3}')"
                    _rr_dir="${_rr_origin}${_rr_dir}"
                    ;;
            esac
            _rr_tag="${_rr_dir##*/}"
            if [ -n "$_rr_tag" ]; then
                RESOLVED_DOWNLOAD_BASE="$_rr_dir"
                RESOLVED_TAG="$_rr_tag"
                return 0
            fi
            ;;
    esac
    fail "Unable to resolve a concrete release tag for --version latest from ${_rr_base}; pass an explicit --version vX.Y.Z."
}

verify_compose_checksum() {
    _vc_sums="$1"
    _vc_file="$2"
    _vc_expected="$(awk '
        {
            sub(/\r$/, "")
            if (length($0) >= 66) {
                h = substr($0, 1, 64)
                rest = substr($0, 65)
                if (h ~ /^[0-9A-Fa-f]+$/ && rest ~ /^[ \t]+\*?(\.\/)?compose\.yaml$/) {
                    h = tolower(h)
                    if (count > 0 && h != expected) {
                        conflict = 1
                    }
                    expected = h
                    count++
                }
            }
        }
        END {
            if (conflict) {
                print "CONFLICT"
            } else if (count > 0) {
                print expected
            }
        }
    ' "$_vc_sums")"
    if [ "$_vc_expected" = "CONFLICT" ]; then
        fail "SHA256SUMS contains conflicting entries for compose.yaml."
    fi
    if [ -z "$_vc_expected" ]; then
        fail "SHA256SUMS does not contain a checksum entry for compose.yaml."
    fi
    _vc_actual="$(sha256_file "$_vc_file")"
    if [ -z "$_vc_actual" ] || [ "$_vc_actual" != "$_vc_expected" ]; then
        fail "SHA-256 verification failed for compose.yaml (expected $_vc_expected, got $_vc_actual)."
    fi
}

extract_compose_default_image() {
    awk '
        /CENDELE_IMAGE:-/ {
            line = $0
            sub(/\r$/, "", line)
            idx = index(line, "${CENDELE_IMAGE:-")
            if (idx > 0) {
                rest = substr(line, idx + 17)
                end = index(rest, "}")
                if (end > 1) {
                    print substr(rest, 1, end - 1)
                    exit
                }
            }
        }
    ' "$1"
}

read_kv_value() {
    awk -v key="$2" '
        BEGIN { found = 0 }
        {
            sub(/\r$/, "")
            eq = index($0, "=")
            if (eq > 0 && substr($0, 1, eq - 1) == key) {
                val = substr($0, eq + 1)
                found = 1
            }
        }
        END {
            if (found) printf "%s", val
        }
    ' "$1"
}

write_file_atomic() {
    _wf_dest="$1"
    _wf_mode="$2"
    _wf_src="$3"
    ensure_not_symlink "$_wf_dest"
    _wf_parent="$(dirname -- "$_wf_dest")"
    _wf_tmp="$(umask 077 && mktemp "${_wf_parent}/.cendele-tmp.XXXXXX")"
    cp -- "$_wf_src" "$_wf_tmp"
    chmod "$_wf_mode" "$_wf_tmp"
    mv -f -- "$_wf_tmp" "$_wf_dest"
}

write_env_file() {
    _we_dest="$1"
    _we_image="$2"
    _we_bind="$3"
    _we_port="$4"
    _we_name="$5"
    _we_project="$6"
    ensure_not_symlink "$_we_dest"
    _we_parent="$(dirname -- "$_we_dest")"
    _we_tmp="$(umask 077 && mktemp "${_we_parent}/.cendele-env.XXXXXX")"
    printf 'COMPOSE_PROJECT_NAME=%s\nCENDELE_IMAGE=%s\nCENDELE_BIND=%s\nCENDELE_PORT=%s\nCENDELE_NAME=%s\n' \
        "$_we_project" "$_we_image" "$_we_bind" "$_we_port" "$_we_name" > "$_we_tmp"
    chmod 600 "$_we_tmp"
    mv -f -- "$_we_tmp" "$_we_dest"
}

write_marker_file() {
    _wm_dest="$1"
    _wm_project="$2"
    ensure_not_symlink "$_wm_dest"
    _wm_parent="$(dirname -- "$_wm_dest")"
    _wm_tmp="$(umask 077 && mktemp "${_wm_parent}/.cendele-marker.XXXXXX")"
    printf 'MANAGED_BY=%s\nPROJECT=%s\nVOLUME=%s_state\n' \
        "$MANAGED_ID" "$_wm_project" "$_wm_project" > "$_wm_tmp"
    chmod 644 "$_wm_tmp"
    mv -f -- "$_wm_tmp" "$_wm_dest"
}

load_and_verify_marker() {
    _lm_dir="$1"
    _lm_file="${_lm_dir}/${MARKER_NAME}"
    ensure_not_symlink "$_lm_file"
    if [ ! -f "$_lm_file" ]; then
        fail "Refusing to operate on unmanaged directory '$_lm_dir' (missing ${MARKER_NAME})."
    fi
    MARKER_MANAGED_BY="$(read_kv_value "$_lm_file" "MANAGED_BY")"
    MARKER_PROJECT="$(read_kv_value "$_lm_file" "PROJECT")"
    MARKER_VOLUME="$(read_kv_value "$_lm_file" "VOLUME")"
    if [ "$MARKER_MANAGED_BY" != "$MANAGED_ID" ]; then
        fail "Invalid installation marker in '$_lm_file' (unexpected MANAGED_BY)."
    fi
    if ! printf '%s\n' "$MARKER_PROJECT" | awk 'NR==1 && /^[a-z0-9][a-z0-9_-]*$/ { ok=1 } END { exit(ok ? 0 : 1) }'; then
        fail "Invalid installation marker in '$_lm_file' (invalid PROJECT)."
    fi
    if [ "$MARKER_VOLUME" != "${MARKER_PROJECT}_state" ]; then
        fail "Invalid installation marker in '$_lm_file' (VOLUME does not match PROJECT)."
    fi
    if [ "$PROJECT_EXPLICIT" -eq 1 ] && [ "$PROJECT" != "$MARKER_PROJECT" ]; then
        fail "Requested --project '$PROJECT' does not match installed project '$MARKER_PROJECT' in '$_lm_dir'."
    fi
    PROJECT="$MARKER_PROJECT"
}

require_docker_compose() {
    if ! command -v docker >/dev/null 2>&1; then
        fail "Docker CLI ('docker') is not installed or not in PATH."
    fi
    if ! docker compose version >/dev/null 2>&1; then
        fail "Docker Compose v2 ('docker compose') is not available."
    fi
}

run_compose() {
    COMPOSE_PROJECT_NAME="$PROJECT" \
    CENDELE_IMAGE="$COMPOSE_ENV_IMAGE" \
    CENDELE_BIND="$COMPOSE_ENV_BIND" \
    CENDELE_PORT="$COMPOSE_ENV_PORT" \
    docker compose -p "$PROJECT" --env-file "$COMPOSE_ENV_FILE" -f "$COMPOSE_FILE_ARG" "$@"
}

inspect_state_volume() {
    _iv_vol="$1"
    _iv_proj="$2"
    VOLUME_EXISTS=0
    make_work_tmp
    _iv_out="${WORK_TMP}/vol.out"
    _iv_err="${WORK_TMP}/vol.err"
    if docker volume inspect -f '{{index .Labels "com.docker.compose.project"}}|{{index .Labels "com.docker.compose.volume"}}' "$_iv_vol" >"$_iv_out" 2>"$_iv_err"; then
        VOLUME_EXISTS=1
        _iv_labels="$(cat "$_iv_out")"
        _iv_vproj="${_iv_labels%%|*}"
        _iv_vname="${_iv_labels#*|}"
        if [ "$_iv_vproj" != "$_iv_proj" ] || [ "$_iv_vname" != "state" ]; then
            fail "Refusing to operate on foreign Docker volume '$_iv_vol' (labels: '$_iv_labels', expected project '$_iv_proj' volume 'state')."
        fi
        return 0
    fi
    _iv_errmsg="$(cat "$_iv_err" 2>/dev/null || true)"
    case "$_iv_errmsg" in
        *"No such volume"*|*"no such volume"*)
            VOLUME_EXISTS=0
            return 0
            ;;
        *)
            fail "Failed to inspect Docker volume '$_iv_vol': ${_iv_errmsg}"
            ;;
    esac
}

resolve_install_host_and_bind() {
    _rh_os="$(uname -s 2>/dev/null || printf 'Linux')"
    if [ -z "$HOST_NAME" ]; then
        if [ -t 0 ]; then
            printf 'Hub host name or IP address (--name): ' >&2
            IFS= read -r HOST_NAME || true
        fi
    fi
    if [ -z "$HOST_NAME" ]; then
        usage_error "--name HOST is required."
    fi
    validate_safe_value "--name" "$HOST_NAME"
    HOST_NAME="$(unwrap_host "$HOST_NAME")"
    _rh_name_class="$(classify_address "$HOST_NAME")"
    case "$_rh_name_class" in
        wildcard_v4|wildcard_v6)
            usage_error "--name cannot be a wildcard address ('$HOST_NAME')."
            ;;
        invalid)
            usage_error "Invalid --name '$HOST_NAME'. Expected a DNS name, IPv4, or IPv6 address."
            ;;
    esac

    if [ "$_rh_os" = "Darwin" ]; then
        if [ -z "$BIND_IP" ]; then
            BIND_IP="0.0.0.0"
        fi
    else
        if [ -z "$BIND_IP" ]; then
            case "$_rh_name_class" in
                private_v4|private_v6)
                    BIND_IP="$HOST_NAME"
                    ;;
                *)
                    if [ -t 0 ]; then
                        printf 'Private IPv4 or IPv6 bind address (--bind): ' >&2
                        IFS= read -r BIND_IP || true
                    fi
                    if [ -z "$BIND_IP" ]; then
                        usage_error "--bind IP is required on Linux when --name ('$HOST_NAME') is not a private IP address."
                    fi
                    ;;
            esac
        fi
    fi

    validate_safe_value "--bind" "$BIND_IP"
    BIND_IP="$(unwrap_host "$BIND_IP")"
    _rh_bind_class="$(classify_address "$BIND_IP")"
    case "$_rh_bind_class" in
        private_v4|private_v6)
            ;;
        wildcard_v4)
            if [ "$_rh_os" != "Darwin" ] && [ "$ALLOW_PUBLIC_BIND" -ne 1 ]; then
                usage_error "Refusing wildcard bind address '$BIND_IP' without --allow-public-bind."
            fi
            ;;
        wildcard_v6|public_v4|public_v6)
            if [ "$ALLOW_PUBLIC_BIND" -ne 1 ]; then
                usage_error "Refusing public or wildcard bind address '$BIND_IP' without --allow-public-bind."
            fi
            ;;
        *)
            usage_error "Invalid --bind '$BIND_IP'. Expected an IPv4 or IPv6 address."
            ;;
    esac
}

stage_compose_file() {
    make_work_tmp
    _sc_dest="${WORK_TMP}/compose.yaml"
    if [ -n "$COMPOSE_FILE" ]; then
        ensure_not_symlink "$COMPOSE_FILE"
        if [ ! -f "$COMPOSE_FILE" ]; then
            fail "Compose file not found: $COMPOSE_FILE"
        fi
        cp -- "$COMPOSE_FILE" "$_sc_dest"
        RESOLVED_TAG=""
    else
        resolve_release_download_base
        _sc_sums="${WORK_TMP}/SHA256SUMS"
        if ! http_download "${RESOLVED_DOWNLOAD_BASE}/SHA256SUMS" "$_sc_sums"; then
            fail "Failed to download SHA256SUMS from ${RESOLVED_DOWNLOAD_BASE}/SHA256SUMS."
        fi
        if ! http_download "${RESOLVED_DOWNLOAD_BASE}/compose.yaml" "$_sc_dest"; then
            fail "Failed to download compose.yaml from ${RESOLVED_DOWNLOAD_BASE}/compose.yaml."
        fi
        verify_compose_checksum "$_sc_sums" "$_sc_dest"
    fi
}

do_install() {
    resolve_install_host_and_bind
    validate_port "$PORT"
    validate_project_name "$PROJECT"
    validate_version "$VERSION"
    validate_release_base "$RELEASE_BASE"
    if [ -n "$IMAGE_OVERRIDE" ]; then
        validate_safe_value "--image" "$IMAGE_OVERRIDE"
    fi

    require_docker_compose
    ensure_safe_dir_and_files "$INSTALL_DIR"

    if [ -f "${INSTALL_DIR}/${MARKER_NAME}" ]; then
        load_and_verify_marker "$INSTALL_DIR"
    else
        for _di_conflict in compose.yaml .env cendele.crt; do
            if [ -e "${INSTALL_DIR}/${_di_conflict}" ]; then
                fail "Refusing to overwrite existing unmanaged file '${INSTALL_DIR}/${_di_conflict}' in unmarked directory '${INSTALL_DIR}'."
            fi
        done
    fi

    stage_compose_file

    if [ -n "$IMAGE_OVERRIDE" ]; then
        TARGET_IMAGE="$IMAGE_OVERRIDE"
    elif [ "$VERSION" != "latest" ]; then
        TARGET_IMAGE="${DEFAULT_IMAGE_REPO}:${VERSION}"
    elif [ -n "$RESOLVED_TAG" ]; then
        TARGET_IMAGE="${DEFAULT_IMAGE_REPO}:${RESOLVED_TAG}"
    else
        _di_default="$(extract_compose_default_image "${WORK_TMP}/compose.yaml" || true)"
        if [ -n "$_di_default" ]; then
            TARGET_IMAGE="$_di_default"
        else
            TARGET_IMAGE="${DEFAULT_IMAGE_REPO}:latest"
        fi
    fi
    validate_safe_value "image" "$TARGET_IMAGE"

    _di_stage_env="${WORK_TMP}/stage.env"
    write_env_file "$_di_stage_env" "$TARGET_IMAGE" "$BIND_IP" "$PORT" "$HOST_NAME" "$PROJECT"

    COMPOSE_FILE_ARG="${WORK_TMP}/compose.yaml"
    COMPOSE_ENV_FILE="$_di_stage_env"
    COMPOSE_ENV_IMAGE="$TARGET_IMAGE"
    COMPOSE_ENV_BIND="$BIND_IP"
    COMPOSE_ENV_PORT="$PORT"

    if [ "$NO_PULL" -ne 1 ]; then
        run_compose pull hub
    fi
    if ! docker image inspect -f '{{.Id}}' "$TARGET_IMAGE" >/dev/null 2>&1; then
        fail "Hub image '$TARGET_IMAGE' is not available locally."
    fi

    _di_volume="${PROJECT}_state"
    inspect_state_volume "$_di_volume" "$PROJECT"

    _di_probe="$(run_compose run --rm -T --no-deps --entrypoint /bin/sh hub -c 'if [ -f /data/issuer.crt ]; then printf INITIALIZED; else printf EMPTY; fi')"
    if [ "$_di_probe" = "INITIALIZED" ]; then
        fail "Hub volume '${_di_volume}' is already initialized (/data/issuer.crt exists). Run 'upgrade' instead."
    fi
    if [ "$_di_probe" != "EMPTY" ]; then
        fail "Unable to verify Hub /data volume initialization state."
    fi

    if [ ! -d "$INSTALL_DIR" ]; then
        mkdir -p -- "$INSTALL_DIR"
    fi
    ensure_safe_dir_and_files "$INSTALL_DIR"

    _di_compose="${INSTALL_DIR}/compose.yaml"
    _di_env="${INSTALL_DIR}/.env"
    _di_marker="${INSTALL_DIR}/${MARKER_NAME}"
    _di_cert="${INSTALL_DIR}/cendele.crt"

    write_file_atomic "$_di_compose" 644 "${WORK_TMP}/compose.yaml"
    write_env_file "$_di_env" "$TARGET_IMAGE" "$BIND_IP" "$PORT" "$HOST_NAME" "$PROJECT"
    write_marker_file "$_di_marker" "$PROJECT"

    COMPOSE_FILE_ARG="$_di_compose"
    COMPOSE_ENV_FILE="$_di_env"

    if [ -t 0 ]; then
        run_compose run --rm -i hub hub init --name "$HOST_NAME"
    else
        run_compose run --rm -i -T hub hub init --name "$HOST_NAME"
    fi

    _di_cert_stage="${WORK_TMP}/cendele.crt"
    run_compose run --rm -T --no-deps --entrypoint cat hub /data/issuer.crt > "$_di_cert_stage"
    if ! awk '
        { sub(/\r$/, "") }
        /^-----BEGIN CERTIFICATE-----$/ { b = 1 }
        /^-----END CERTIFICATE-----$/ { e = 1 }
        END { exit((b && e) ? 0 : 1) }
    ' "$_di_cert_stage"; then
        fail "Exported /data/issuer.crt is missing PEM certificate markers."
    fi
    write_file_atomic "$_di_cert" 644 "$_di_cert_stage"

    _di_fingerprint="$(cert_der_sha256 "$_di_cert")"
    run_compose up -d hub

    _di_url="$(format_hub_url "$HOST_NAME" "$PORT")"
    printf 'Cendele Hub installed and started.\n'
    printf 'URL: %s\n' "$_di_url"
    printf 'Bind: %s:%s\n' "$BIND_IP" "$PORT"
    printf 'Certificate: %s\n' "$_di_cert"
    printf 'Issuer SHA-256: %s\n' "$_di_fingerprint"
    printf 'Project: %s\n' "$PROJECT"
    printf 'Directory: %s\n' "$INSTALL_DIR"
}

do_upgrade() {
    validate_version "$VERSION"
    if [ "$PROJECT_EXPLICIT" -eq 1 ]; then
        validate_project_name "$PROJECT"
    fi
    if [ -n "$IMAGE_OVERRIDE" ]; then
        validate_safe_value "--image" "$IMAGE_OVERRIDE"
    fi

    require_docker_compose
    ensure_safe_dir_and_files "$INSTALL_DIR"
    if [ ! -d "$INSTALL_DIR" ]; then
        fail "Installation directory does not exist: $INSTALL_DIR"
    fi

    load_and_verify_marker "$INSTALL_DIR"

    _du_compose="${INSTALL_DIR}/compose.yaml"
    _du_env="${INSTALL_DIR}/.env"
    if [ ! -f "$_du_compose" ]; then
        fail "Missing compose.yaml in '$INSTALL_DIR'."
    fi
    if [ ! -f "$_du_env" ]; then
        fail "Missing .env in '$INSTALL_DIR'."
    fi

    _du_bind="$(read_kv_value "$_du_env" "CENDELE_BIND")"
    _du_port="$(read_kv_value "$_du_env" "CENDELE_PORT")"
    _du_name="$(read_kv_value "$_du_env" "CENDELE_NAME")"
    if [ -z "$_du_bind" ] || [ -z "$_du_port" ] || [ -z "$_du_name" ]; then
        fail "Incomplete .env in '$INSTALL_DIR' (expected CENDELE_BIND, CENDELE_PORT, and CENDELE_NAME)."
    fi
    validate_port "$_du_port"

    if [ -n "$IMAGE_OVERRIDE" ]; then
        TARGET_IMAGE="$IMAGE_OVERRIDE"
    elif [ "$VERSION_EXPLICIT" -eq 1 ]; then
        TARGET_IMAGE="${DEFAULT_IMAGE_REPO}:${VERSION}"
    else
        TARGET_IMAGE="${DEFAULT_IMAGE_REPO}:latest"
    fi
    validate_safe_value "image" "$TARGET_IMAGE"

    if [ -n "$COMPOSE_FILE" ]; then
        ensure_not_symlink "$COMPOSE_FILE"
        if [ ! -f "$COMPOSE_FILE" ]; then
            fail "Compose file not found: $COMPOSE_FILE"
        fi
        make_work_tmp
        cp -- "$COMPOSE_FILE" "${WORK_TMP}/compose.yaml"
        write_file_atomic "$_du_compose" 644 "${WORK_TMP}/compose.yaml"
    fi

    COMPOSE_FILE_ARG="$_du_compose"
    COMPOSE_ENV_FILE="$_du_env"
    COMPOSE_ENV_IMAGE="$TARGET_IMAGE"
    COMPOSE_ENV_BIND="$_du_bind"
    COMPOSE_ENV_PORT="$_du_port"

    if [ "$NO_PULL" -ne 1 ]; then
        run_compose pull hub
    fi
    _du_target_id="$(docker image inspect -f '{{.Id}}' "$TARGET_IMAGE" 2>/dev/null || true)"
    if [ -z "$_du_target_id" ]; then
        fail "Target Hub image '$TARGET_IMAGE' is not available locally."
    fi

    write_env_file "$_du_env" "$TARGET_IMAGE" "$_du_bind" "$_du_port" "$_du_name" "$PROJECT"
    run_compose up -d --force-recreate --remove-orphans hub

    _du_cid="$(run_compose ps -q hub | awk 'NR==1 { print $1 }')"
    if [ -z "$_du_cid" ]; then
        fail "Hub container is not present after upgrade."
    fi
    _du_running_id="$(docker inspect -f '{{.Image}}' "$_du_cid" 2>/dev/null || true)"
    if [ -z "$_du_running_id" ] || [ "$_du_running_id" != "$_du_target_id" ]; then
        fail "Upgraded Hub container image ID ('$_du_running_id') does not match target image ID ('$_du_target_id')."
    fi

    _du_url="$(format_hub_url "$_du_name" "$_du_port")"
    printf 'Cendele Hub upgraded.\n'
    printf 'Image: %s\n' "$TARGET_IMAGE"
    printf 'Image ID: %s\n' "$_du_running_id"
    printf 'URL: %s\n' "$_du_url"
    printf 'Project: %s\n' "$PROJECT"
}

do_uninstall() {
    if [ "$PROJECT_EXPLICIT" -eq 1 ]; then
        validate_project_name "$PROJECT"
    fi

    require_docker_compose
    ensure_safe_dir_and_files "$INSTALL_DIR"
    if [ ! -d "$INSTALL_DIR" ]; then
        fail "Installation directory does not exist: $INSTALL_DIR"
    fi

    load_and_verify_marker "$INSTALL_DIR"

    _dn_compose="${INSTALL_DIR}/compose.yaml"
    _dn_env="${INSTALL_DIR}/.env"
    if [ ! -f "$_dn_compose" ]; then
        fail "Missing compose.yaml in '$INSTALL_DIR'."
    fi
    if [ ! -f "$_dn_env" ]; then
        fail "Missing .env in '$INSTALL_DIR'."
    fi

    _dn_image="$(read_kv_value "$_dn_env" "CENDELE_IMAGE")"
    _dn_bind="$(read_kv_value "$_dn_env" "CENDELE_BIND")"
    _dn_port="$(read_kv_value "$_dn_env" "CENDELE_PORT")"
    if [ -z "$_dn_image" ]; then
        _dn_image="${DEFAULT_IMAGE_REPO}:latest"
    fi
    if [ -z "$_dn_bind" ]; then
        _dn_bind="127.0.0.1"
    fi
    if [ -z "$_dn_port" ]; then
        _dn_port="$DEFAULT_PORT"
    fi

    COMPOSE_FILE_ARG="$_dn_compose"
    COMPOSE_ENV_FILE="$_dn_env"
    COMPOSE_ENV_IMAGE="$_dn_image"
    COMPOSE_ENV_BIND="$_dn_bind"
    COMPOSE_ENV_PORT="$_dn_port"

    if [ "$PURGE" -ne 1 ]; then
        run_compose down
        printf 'Cendele Hub stopped. State volume %s and directory %s preserved.\n' "$MARKER_VOLUME" "$INSTALL_DIR"
        return 0
    fi

    if [ "$MARKER_VOLUME" != "${PROJECT}_state" ]; then
        fail "Recorded volume '$MARKER_VOLUME' does not match project volume '${PROJECT}_state'."
    fi
    inspect_state_volume "$MARKER_VOLUME" "$PROJECT"

    run_compose down
    if [ "$VOLUME_EXISTS" -eq 1 ]; then
        docker volume rm -- "$MARKER_VOLUME" >/dev/null
    fi

    for _dn_name in compose.yaml .env cendele.crt "$MARKER_NAME"; do
        _dn_path="${INSTALL_DIR}/${_dn_name}"
        ensure_not_symlink "$_dn_path"
        if [ -f "$_dn_path" ]; then
            rm -f -- "$_dn_path"
        fi
    done

    if rmdir -- "$INSTALL_DIR" 2>/dev/null; then
        printf 'Cendele Hub purged and empty directory %s removed.\n' "$INSTALL_DIR"
    else
        printf 'Cendele Hub purged. Non-empty directory %s preserved.\n' "$INSTALL_DIR"
    fi
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        install|upgrade|uninstall)
            if [ -n "$ACTION" ]; then
                usage_error "Unexpected positional argument: $1"
            fi
            ACTION="$1"
            shift
            ;;
        --name)
            require_value "$1" "$#"
            HOST_NAME="$2"
            shift 2
            ;;
        --name=*)
            HOST_NAME="${1#*=}"
            shift
            ;;
        --bind)
            require_value "$1" "$#"
            BIND_IP="$2"
            shift 2
            ;;
        --bind=*)
            BIND_IP="${1#*=}"
            shift
            ;;
        --allow-public-bind)
            ALLOW_PUBLIC_BIND=1
            shift
            ;;
        --port)
            require_value "$1" "$#"
            PORT="$2"
            shift 2
            ;;
        --port=*)
            PORT="${1#*=}"
            shift
            ;;
        --dir)
            require_value "$1" "$#"
            INSTALL_DIR="$2"
            shift 2
            ;;
        --dir=*)
            INSTALL_DIR="${1#*=}"
            shift
            ;;
        --version)
            require_value "$1" "$#"
            VERSION="$2"
            VERSION_EXPLICIT=1
            shift 2
            ;;
        --version=*)
            VERSION="${1#*=}"
            VERSION_EXPLICIT=1
            shift
            ;;
        --image)
            require_value "$1" "$#"
            IMAGE_OVERRIDE="$2"
            shift 2
            ;;
        --image=*)
            IMAGE_OVERRIDE="${1#*=}"
            shift
            ;;
        --compose-file)
            require_value "$1" "$#"
            COMPOSE_FILE="$2"
            shift 2
            ;;
        --compose-file=*)
            COMPOSE_FILE="${1#*=}"
            shift
            ;;
        --project)
            require_value "$1" "$#"
            PROJECT="$2"
            PROJECT_EXPLICIT=1
            shift 2
            ;;
        --project=*)
            PROJECT="${1#*=}"
            PROJECT_EXPLICIT=1
            shift
            ;;
        --release-base)
            require_value "$1" "$#"
            RELEASE_BASE="$2"
            shift 2
            ;;
        --release-base=*)
            RELEASE_BASE="${1#*=}"
            shift
            ;;
        --no-pull)
            NO_PULL=1
            shift
            ;;
        --purge)
            PURGE=1
            shift
            ;;
        -h|--help)
            print_usage
            exit 0
            ;;
        *)
            usage_error "Unknown option: $1"
            ;;
    esac
done

if [ -z "$ACTION" ]; then
    ACTION="install"
fi

if [ -z "$INSTALL_DIR" ]; then
    if [ -z "${HOME:-}" ]; then
        usage_error "HOME is unset and --dir was not provided."
    fi
    INSTALL_DIR="${HOME}/cendele-hub"
fi
INSTALL_DIR="$(normalize_dir "$INSTALL_DIR")"

case "$ACTION" in
    install)
        do_install
        ;;
    upgrade)
        do_upgrade
        ;;
    uninstall)
        do_uninstall
        ;;
    *)
        usage_error "Unknown action: $ACTION"
        ;;
esac
