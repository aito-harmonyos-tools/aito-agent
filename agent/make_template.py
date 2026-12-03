"""Maintainer command: rebuild portable files after changing the native agent."""
import hashlib
import json
from pathlib import Path
import tempfile

from build_native import ROOT, OBJCOPY, build, run

SLOT = b'AITO_OWNER_SLOT!\0'


def main():
    target = ROOT / 'portable'
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / 'build'
        meta = build(work, '+12025550123', demo=True, host_tests=False, template=True)
        elf = work / 'agent'
        terms = ROOT.parent / 'LICENSE_TEST.txt'
        run([OBJCOPY, '--add-section', f'.aito_license={terms}', elf])
        data = elf.read_bytes()
        if data.count(SLOT) != 1:
            raise ValueError('Expected exactly one owner slot')
        meta.pop('owner_fingerprint')
        meta.update(sha256=hashlib.sha256(data).hexdigest(),
                    license_sha256=hashlib.sha256(terms.read_bytes()).hexdigest())
        (target / 'agent.template').write_bytes(data)
        (target / 'metadata.json').write_text(json.dumps(meta, indent=2)+'\n')


if __name__ == '__main__':
    main()
