#!/bin/sh
exec sh "$(dirname "$0")/agent/start.sh" "$@"
