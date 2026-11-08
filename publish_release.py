"""Publish a ready personalized package to a private GitHub repository."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

from install_native import load_package

FILES = ('agent', 'install.py', 'Инструкция.txt', 'Инструкция_ADB.txt')


def prepare(package, output):
    package = Path(package).resolve()
    if {p.name for p in package.iterdir()} != set(FILES):
        raise ValueError('Package must contain exactly: ' + ', '.join(FILES))
    if any(not (package / name).is_file() or (package / name).is_symlink() for name in FILES):
        raise ValueError('Package members must be regular files, not symlinks')
    manifest = load_package(package)
    archive = output / 'aito-agent.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            z.write(package / name, arcname='aito-agent/' + name)
    # GitHub normalizes non-ASCII asset names; keep Russian names inside the ZIP.
    for original, portable in (('Инструкция.txt', 'INSTALL.txt'),
                               ('Инструкция_ADB.txt', 'INSTALL_ADB.txt')):
        shutil.copyfile(package / original, output / portable)
    assets = [archive, package / 'agent', package / 'install.py',
              output / 'INSTALL.txt', output / 'INSTALL_ADB.txt']
    checksums = output / 'SHA256SUMS.txt'
    checksums.write_text(''.join(
        hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
        for p in assets), encoding='utf-8')
    return manifest, [*assets, checksums]


def gh(*args):
    attempts = 3 if args[0] == 'api' and '--method' not in args else 1
    for attempt in range(attempts):
        result = subprocess.run(['gh', *map(str, args)],
                                capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip()
        transient = any(message in result.stderr.lower() for message in
                        ('connection reset', 'timeout', 'timed out', 'http 502', 'http 503'))
        if not transient or attempt + 1 == attempts:
            raise RuntimeError(result.stderr.strip() or 'GitHub CLI request failed')
        time.sleep(attempt + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='ORGANIZATION/REPOSITORY')
    parser.add_argument('--tag', required=True, help='New unique release tag')
    parser.add_argument('--package', required=True, type=Path)
    parser.add_argument('--notes-file', type=Path)
    parser.add_argument('--dry-run', action='store_true', help='Validate locally; no GitHub calls')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo):
        parser.error('Expected ORGANIZATION/REPOSITORY')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,100}', args.tag):
        parser.error('Use a simple unique tag, e.g. v0.2.0-20261108')
    with tempfile.TemporaryDirectory(prefix='aito-publish-') as temporary:
        output = Path(temporary)
        manifest, assets = prepare(args.package, output)
        if args.dry_run:
            print(json.dumps({'repo': args.repo, 'tag': args.tag,
                              'assets': [p.name for p in assets],
                              'agent_sha256': manifest['sha256']}, ensure_ascii=False))
            return
        repository = json.loads(gh('api', 'repos/' + args.repo))
        if repository.get('private') is not True:
            raise ValueError('Personalized builds may only be published to a private repository')
        root = Path(__file__).resolve().parent
        status = subprocess.run(['git', '-C', str(root), 'status', '--porcelain'],
                                check=True, capture_output=True, text=True).stdout
        if status.strip():
            raise ValueError('Commit source changes before publishing')
        commit = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                                check=True, capture_output=True, text=True).stdout.strip()
        # Require the source commit to have been pushed to the destination.
        gh('api', f'repos/{args.repo}/commits/{commit}', '--jq', '.sha')
        notes = output / 'notes.txt'
        notes.write_text(args.notes_file.read_text(encoding='utf-8') if args.notes_file else
            'Готовая персональная тестовая сборка. ZIP содержит агент, установщик и инструкции.\n\n'
            'Сборка привязана к номеру владельца, выбранному при сборке; для другого участника '
            'нужно собрать отдельный пакет. Совместимость проверяет установщик.\n\n'
            'SHA256 агента: `' + manifest['sha256'] + '`\n', encoding='utf-8')
        # An interrupted upload leaves a draft, never an incomplete Latest release.
        gh('release', 'create', args.tag, '--repo', args.repo, '--target', commit,
           '--title', 'AITO Agent ' + args.tag, '--notes-file', notes, '--draft')
        gh('release', 'upload', args.tag, *assets, '--repo', args.repo)
        gh('release', 'edit', args.tag, '--repo', args.repo, '--draft=false', '--latest')
        print(f'https://github.com/{args.repo}/releases/tag/{args.tag}')


if __name__ == '__main__':
    main()
