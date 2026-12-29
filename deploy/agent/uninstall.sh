#!/bin/sh
set -eu

. "$(dirname -- "$0")/removal.sh"

usage() {
    echo "Usage: sudo sh deploy/agent/uninstall.sh [--purge] [--force]"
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

uninstall_manual "$purge" "$force"
