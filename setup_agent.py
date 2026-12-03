"""Build a temporary installation or update an existing persistent installation."""
import argparse
import getpass
import json
import tempfile
from pathlib import Path

from build_release import release
from install_native import REMOTE, discover_tbox, install, load_package, preflight
from manual_sms import normalize_sender
from update_autostart import update


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("temporary", "persistent-update"))
    mode = parser.parse_args().mode
    if mode is None:
        print("1. Временная установка (рекомендуется для первой проверки)")
        print("2. Обновить существующую постоянную установку с автозапуском")
        mode = {"": "temporary", "1": "temporary", "2": "persistent-update"}.get(input("Выберите режим [1]: ").strip())
        if mode is None:
            parser.error("Введите 1 или 2")
    if mode == "temporary":
        print("Пробная установка в /tmp без автозапуска. После перезагрузки или полного "
              "обесточивания TBox потребуется установить агент снова.")
    owner = normalize_sender(getpass.getpass('Owner phone (+...): '))
    adb = discover_tbox()
    if mode == 'temporary':
        adb.shell('test ! -e ' + REMOTE + '/.persistent && test ! -e /oemdata/aito-autostart')
    with tempfile.TemporaryDirectory() as temporary:
        package = Path(temporary) / 'personal'
        release(owner, package)
        if mode == "persistent-update":
            print(json.dumps(update(adb, package), indent=2))
            return
        manifest = load_package(package)
        state = preflight(adb, manifest)
        print(json.dumps(install(adb, package, manifest, state), indent=2))


if __name__ == '__main__':
    main()
