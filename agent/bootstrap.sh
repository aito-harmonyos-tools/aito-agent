#!/bin/sh
set -eu
revision=25a7e5ce872569ac83fa73d846d0c26de86aa116
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fLsS --retry 2 "https://github.com/aito-harmonyos-tools/aito-agent/archive/$revision.tar.gz" -o "$work/project.tar.gz"
tar -xzf "$work/project.tar.gz" -C "$work"
AITO_BACKUP_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/aito-agent/backups" sh "$work/aito-agent-$revision/Start.command" "$@"
