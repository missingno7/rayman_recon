"""tools/omf.py refuses damaged objects instead of reading them as something else."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import omf  # noqa: E402


def record(kind, body, total=0):
    """total: what all bytes with the checksum add up to; 0 is right."""
    head = bytes([kind])+struct.pack('<H', len(body)+1)+body
    return head+bytes([(total-sum(head)) & 255])


def module(*data, size=4):
    """One 32-bit code segment of `size` bytes with these LEDATA records (offset, bytes)."""
    return b''.join([record(0x80, b'\1a'), record(0x96, b'\5_TEXT\4CODE\0'), record(0x99, b'\x29'+struct.pack('<I', size)+b'\1\2\3'),
                     *(record(0xa1, b'\1'+struct.pack('<I', at)+d) for at, d in data), record(0x8a, b'\0')])


class Damaged(unittest.TestCase):
    def test_good_module(self):
        m = omf.parse_object(module((0, b'\x90\x90'), (2, b'\x90\xc3')))[0]
        self.assertEqual(bytes(m.segments[1].data), b'\x90\x90\x90\xc3')

    def refused(self, data, why):
        with self.assertRaisesRegex(ValueError, why):
            omf.parse_object(data)

    def test_truncated(self):
        good = module((0, b'\x90\xc3'))
        for n in range(1, len(good)):
            self.refused(good[:n], 'truncated|no MODEND')

    def test_checksum(self):
        good = module((0, b'\x90\xc3'))
        at = good.index(b'\x90\xc3')
        self.refused(good[:at]+b'\x91'+good[at+1:], 'checksum')

    def test_data_outside_or_twice(self):
        self.refused(module((2, b'\x90\x90\xc3')), 'past the end')
        self.refused(module((0, b'\x90\x90'), (1, b'\xc3')), 'written twice')


if __name__ == '__main__':
    unittest.main()
