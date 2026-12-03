"""Build a temporary installation or update an existing persistent installation."""
import argparse
import getpass
import json
import tempfile
from pathlib import Path

from portable_setup import adb_tools, personalize
from install_native import REMOTE, discover_tbox, install, load_package, preflight
from manual_sms import normalize_sender
from update_autostart import STORE, check_persistent, update


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("temporary", "persistent-update"))
    requested = parser.parse_args().mode
    print("Сначала проверим TBox по ADB. Запись на автомобиль начнётся только после вашего подтверждения.")
    with tempfile.TemporaryDirectory(prefix='aito-') as temporary, adb_tools(Path(temporary)):
        adb = discover_tbox()
        owner = normalize_sender(getpass.getpass("Введите свой номер телефона с кодом страны: "))
        package = Path(temporary) / 'personal'
        personalize(owner, package)
        manifest = load_package(package)
        state = preflight(adb, manifest)
        marker = REMOTE + '/.persistent'
        probe = f'if test -e {marker} || test -L {marker} || test -e {STORE} || test -L {STORE}; then echo persistent; fi'
        persistent = adb.shell(probe) == b'persistent'
        mode = 'persistent-update' if persistent else 'temporary'
        if requested and requested != mode:
            parser.error("Выбранный режим недоступен для этой установки")
        if persistent:
            check_persistent(adb, state)
            description = "Обновление существующей постоянной установки с автозапуском"
        else:
            description = "Временная установка без автозапуска (для первой проверки)"
        print(f"TBox {adb.serial} прошёл проверку. Доступный вариант — {description}.")
        if not persistent:
            print("После перезагрузки или полного обесточивания TBox потребуется установка заново.")
        answer = input("Для установки введите ДА. Enter — выход: ").strip().casefold()
        if answer not in ("да", "yes"):
            print("Установка отменена.")
            return
        if persistent:
            result = update(adb, package)
        else:
            if adb.shell(probe) == b'persistent':
                parser.error("Конфигурация изменилась. Запустите проверку снова.")
            result = install(adb, package, manifest, preflight(adb, manifest))
        print(json.dumps(result, indent=2))



if __name__ == '__main__':
    main()
