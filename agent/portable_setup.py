"""PC-side preparation. All downloaded tools and personal files are temporary."""
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import socket
import subprocess
import urllib.request
import zipfile
from contextlib import contextmanager

from manual_sms import normalize_sender

ROOT = Path(__file__).resolve().parent
SLOT = b'AITO_OWNER_SLOT!\0'
ADB = {
    'Darwin': ('darwin', '1820078db90bf21628d257ff052528af1c61bb48f754b3555648f5652fa35d78'),
    'Linux': ('linux', 'acfdcccb123a8718c46c46c059b2f621140194e5ec1ac9d81715be3d6ab6cd0a'),
    'Windows': ('win', '2975a3eac0b19182748d64195375ad056986561d994fffbdc64332a516300bb9'),
}


def personalize(owner, package):
    phone = normalize_sender(owner).encode('ascii')
    template = ROOT / 'portable'
    data = (template / 'agent.template').read_bytes()
    meta = json.loads((template / 'metadata.json').read_text())
    if data.count(SLOT) != 1 or hashlib.sha256(data).hexdigest() != meta['sha256']:
        raise ValueError('Шаблон повреждён. Скачайте проект повторно.')
    data = data.replace(SLOT, phone.ljust(len(SLOT), b'\0'))
    meta.update(demo=False, owner_fingerprint=hashlib.sha256(phone).hexdigest(),
                sha256=hashlib.sha256(data).hexdigest(), release_id=secrets.token_hex(16))
    package.mkdir(mode=0o700)
    (package / 'agent').write_bytes(data)
    (package / 'manifest.json').write_text(json.dumps(meta, indent=2)+'\n')


@contextmanager
def adb_tools(directory):
    if shutil.which('adb'):
        yield
        return
    system = platform.system()
    if system not in ADB or (system == 'Linux' and platform.machine() not in ('x86_64', 'amd64')):
        raise ValueError('Для этой платформы отсутствует совместимый переносной ADB.')
    suffix, digest = ADB[system]
    url = f'https://dl.google.com/android/repository/platform-tools_r35.0.2-{suffix}.zip'
    archive = directory / 'adb.zip'
    print('Загружаем ADB во временную папку…', flush=True)
    with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as out:
        shutil.copyfileobj(response, out)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError('Архив ADB не прошёл проверку SHA-256.')
    files = ['adb'] if system != 'Windows' else ['adb.exe','AdbWinApi.dll','AdbWinUsbApi.dll','libwinpthread-1.dll']
    with zipfile.ZipFile(archive) as data:
        for name in files:
            (directory / name).write_bytes(data.read('platform-tools/'+name))
    exe = directory / files[0]
    exe.chmod(0o700)
    old_path = os.environ.get('PATH', '')
    old_socket = os.environ.get('ADB_SERVER_SOCKET')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    os.environ['PATH'] = str(directory) + os.pathsep + old_path
    os.environ['ADB_SERVER_SOCKET'] = f'tcp:localhost:{port}'
    try:
        yield
    finally:
        try:
            subprocess.run([str(exe), 'kill-server'], capture_output=True, timeout=10)
        finally:
            os.environ['PATH'] = old_path
            if old_socket is None:
                os.environ.pop('ADB_SERVER_SOCKET', None)
            else:
                os.environ['ADB_SERVER_SOCKET'] = old_socket
