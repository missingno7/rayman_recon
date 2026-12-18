"""The blind-start and shared-search tools: the pinned matchkit copy, macro stripping and the worker audit."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))

import blind                                                            # noqa: E402


class MatchkitPin(unittest.TestCase):
    def test_copy_matches_its_pin(self):
        kit = ROOT/'tools'/'matchkit'
        pin = json.loads((kit/'SOURCE.json').read_text('utf-8'))
        for name, digest in pin['files'].items():
            data = (kit/name).read_bytes().replace(b'\r\n', b'\n')     # the pin hashes git's LF text; a Windows checkout has CRLF
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
        here = {p.relative_to(kit).as_posix() for p in kit.rglob('*.py') if '__pycache__' not in p.parts}
        self.assertEqual(here, set(pin['files']), 'a file of the copy is not pinned, or a pinned one is missing')


class StripPrivate(unittest.TestCase):
    def test_removes_only_the_macros_that_only_the_body_uses(self):
        text = '#define ONLY_HERE 3\n#define SHARED 4\nint f(void) { return SHARED; }\n'
        out, gone = blind.strip_private(text, '{ return ONLY_HERE + SHARED; }')
        self.assertEqual(gone, ['ONLY_HERE'])
        self.assertNotIn('ONLY_HERE', out)
        self.assertIn('#define SHARED 4', out)


class Audit(unittest.TestCase):
    def test_full_paths_to_the_project_are_forbidden(self):
        for cmd in ('type D:/Prog/rayman_recon/src/box.c', 'cat src/box.c', 'ls ../../config/units.json', 'git log -p',
                    'rg x D:/Prog/rayman_recon/external/rayman-ps1-decomp'):
            self.assertTrue(blind.FORBID.search(cmd), cmd)

    def test_own_folder_and_own_copy_are_allowed(self):
        for cmd in ('python BLINDPY try body.c', 'type BLIND/csimp/box.Plasma/tree/OWNCOPY/box.c', 'type unit_src.c'):
            self.assertIsNone(blind.FORBID.search(cmd), cmd)


if __name__ == '__main__':
    unittest.main()
