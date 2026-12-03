#!/bin/sh
set -eu
revision=493ed833b8de28c73817e614958afb216d2657c6
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fLsS --retry 2 "https://github.com/aito-harmonyos-tools/aito-agent/archive/$revision.tar.gz" -o "$work/project.tar.gz"
tar -xzf "$work/project.tar.gz" -C "$work"
AITO_BACKUP_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/aito-agent/backups" sh "$work/aito-agent-$revision/Start.command" "$@"
