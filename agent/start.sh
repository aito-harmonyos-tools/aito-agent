#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python_path=$(command -v python3 || true)
if [ -n "$python_path" ] && { [ "$(uname -s)" != Darwin ] || [ "$python_path" != /usr/bin/python3 ]; } && "$python_path" -c 'import sys; sys.exit(sys.version_info < (3,10))' >/dev/null 2>&1; then
    exec python3 "$root/setup_agent.py" "$@"
fi
case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) target=aarch64-apple-darwin; hash=52721745b0fa3196e4d0381fa5c06dda1d54343b90d49d90c3bba52d1171bd98;;
    Darwin-x86_64) target=x86_64-apple-darwin; hash=7c33b153a69c6255e6f2659cf39738f316b03969d6230d7bc47c73b7fde9a0d4;;
    Linux-x86_64) target=x86_64-unknown-linux-gnu; hash=c0ccda275948c79996e46993c2c5476ff5cca606dee530f1dea712179131b348;;
    *) echo "Для этой платформы нет комплекта переносных инструментов." >&2; exit 1;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
echo 'Загружаем временную среду установщика…'
url="https://github.com/astral-sh/python-build-standalone/releases/download/20251014/cpython-3.13.9%2B20251014-${target}-install_only_stripped.tar.gz"
curl -fLsS --retry 2 "$url" -o "$work/python.tar.gz"
if command -v sha256sum >/dev/null; then actual=$(sha256sum "$work/python.tar.gz"); else actual=$(shasum -a 256 "$work/python.tar.gz"); fi
[ "${actual%% *}" = "$hash" ] || { echo 'Ошибка проверки архива Python' >&2; exit 1; }
tar -xzf "$work/python.tar.gz" -C "$work"
"$work/python/bin/python3" "$root/setup_agent.py" "$@"
