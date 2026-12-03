import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from install_native import load_package
from portable_setup import SLOT, personalize


class PortableInstallTests(unittest.TestCase):
    def test_owner_field_for_short_and_maximum_numbers(self):
        for phone in ('+12345678', '+123456789012345'):
            with self.subTest(phone=phone), tempfile.TemporaryDirectory() as work:
                package = Path(work) / 'personal'
                with patch.dict(os.environ, {'PATH': '', 'AITO_TBOX_SYSROOT': 'missing'}):
                    personalize(phone, package)
                meta = load_package(package)
                binary = (package / 'agent').read_bytes()
                self.assertEqual(binary[:6], b'\x7fELF\x01\x01')
                self.assertNotIn(SLOT, binary)
                self.assertIn(phone.encode() + b'\0', binary)
                self.assertFalse(meta['demo'])
