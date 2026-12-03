"""Build and install a personal temporary package on the connected TBox."""
import getpass
import json
import tempfile
from pathlib import Path

from build_release import release
from install_native import REMOTE, discover_tbox, install, load_package, preflight
from manual_sms import normalize_sender


def main():
    print("Пробная установка в /tmp без автозапуска. После перезагрузки или полного "
          "обесточивания TBox потребуется установить агент снова.")
    owner = normalize_sender(getpass.getpass('Owner phone (+...): '))
    adb = discover_tbox()
    adb.shell('test ! -e ' + REMOTE + '/.persistent && test ! -e /oemdata/aito-autostart')
    with tempfile.TemporaryDirectory() as temporary:
        package = Path(temporary) / 'personal'
        release(owner, package)
        manifest = load_package(package)
        state = preflight(adb, manifest)
        print(json.dumps(install(adb, package, manifest, state), indent=2))


if __name__ == '__main__':
    main()
