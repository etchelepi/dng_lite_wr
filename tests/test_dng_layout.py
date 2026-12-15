"""Layout tests for the Python writer: ASCII counts and padding, word-aligned values, pixel data in place.

    python tests/test_dng_layout.py        (or: python -m pytest tests)

TIFF stores a value of more than 4 bytes after the IFD, and every such value must start on a word (even)
offset. A string or BYTE array of odd length needs a pad byte after it, or everything written after it is
misaligned. These tests write DNGs with strings of every length from 0 to 13 characters, a non-ASCII string,
a wrong caller-supplied count and an odd-length BYTE array, then read each file back and check it.
"""
import os
import struct
import sys
import tempfile

import numpy as np

import dng_lite_wr as dl
from dng_lite_wr import raw2dng as r2d
from dng_lite_wr import validate as v

TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 10: 8}


def read_ifd0(path):
    """{tag: (type, count, value offset or None when inline, raw 4 tag bytes)} and the file bytes."""
    data = open(path, "rb").read()
    assert data[:4] == b"II*\0"
    ifd = struct.unpack_from("<I", data, 4)[0]
    n = struct.unpack_from("<H", data, ifd)[0]
    tags = {}
    for i in range(n):
        tag, typ, count = struct.unpack_from("<HHI", data, ifd + 2 + 12 * i)
        raw = data[ifd + 2 + 12 * i + 8: ifd + 2 + 12 * i + 12]
        size = TYPE_SIZE[typ] * count
        tags[tag] = (typ, count, struct.unpack("<I", raw)[0] if size > 4 else None, raw)
    return tags, data


def ascii_value(tags, data, tag):
    typ, count, off, raw = tags[tag]
    assert typ == dl.IFD_ASCII
    b = raw[:count] if off is None else data[off:off + count]
    assert b.endswith(b"\0"), "ASCII value not NUL terminated"
    return b[:-1].decode("ascii")


def check_file(path, img):
    tags, data = read_ifd0(path)
    for tag, (typ, count, off, _) in tags.items():
        if off is not None:
            assert off % 2 == 0, "tag %d value at odd offset %d" % (tag, off)
            assert off + TYPE_SIZE[typ] * count <= len(data), "tag %d value past the end" % tag
    strip = tags[dl.TIFF_StripOffsets][3]
    strip = struct.unpack("<I", strip)[0]
    assert strip % 2 == 0, "image data at odd offset %d" % strip
    assert data[strip:strip + img.nbytes] == img.tobytes(), "pixel data not where StripOffsets says"
    rep, _ = v.validate(path)
    assert not rep.fails, rep.fails
    assert not [w for w in rep.warns if "odd offset" in w or "NUL" in w], rep.warns
    return tags, data


def test_strings_every_length(tmp):
    img = (np.arange(8 * 16 * 3, dtype=np.uint16).reshape(8, 16, 3) * 97)
    for n in range(0, 14):
        text = "ABCDEFGHIJKLM"[:n]
        path = os.path.join(tmp, "len%02d.dng" % n)
        r2d.write_dng(path, img, software=text or "S", unique_camera_model=text or "M", make=text or None)
        tags, data = check_file(path, img)
        assert ascii_value(tags, data, dl.TIFF_softwareOffset) == (text or "S")
        assert ascii_value(tags, data, dl.DNG_UniqueCameraModel) == (text or "M")
        assert tags[dl.TIFF_softwareOffset][1] == len(text or "S") + 1


def test_defaults_name(tmp):
    img = np.zeros((8, 16, 3), np.uint16)
    path = os.path.join(tmp, "default.dng")
    r2d.write_dng(path, img)
    tags, data = check_file(path, img)
    assert ascii_value(tags, data, dl.TIFF_softwareOffset) == "DNG Lite Writer"
    assert ascii_value(tags, data, dl.DNG_UniqueCameraModel) == "DNG Lite Writer"


def test_non_ascii_and_wrong_count(tmp):
    """Non-ASCII characters become '?', and the count written always matches the string (not the caller's)."""
    img = np.full((8, 16, 3), 1000, np.uint16)
    ifd = dl.get_ref_ifd_list()
    for t in ifd:
        if t[0] == dl.TIFF_ImageWidth: t[3] = 16
        if t[0] in (dl.TIFF_ImageLength, dl.TIFF_RowsPerStrip): t[3] = 8
        if t[0] == dl.TIFF_SamplesPerPixel: t[3] = 3
        if t[0] == dl.TIFF_StripByteCounts: t[3] = img.nbytes
        if t[0] == dl.TIFF_softwareOffset: t[2], t[3] = 3, "Café ñ writer"      #count deliberately wrong
        if t[0] == dl.DNG_UniqueCameraModel: t[2], t[3] = 99, "Model"
    path = os.path.join(tmp, "nonascii.dng")
    dl.img_to_dng(img, ifd, path)
    tags, data = check_file(path, img)
    assert ascii_value(tags, data, dl.TIFF_softwareOffset) == "Caf? ? writer"
    assert ascii_value(tags, data, dl.DNG_UniqueCameraModel) == "Model"


def test_odd_byte_array(tmp):
    """A 5 byte BYTE value (DNGPrivateData) needs a pad byte; the values after it stay aligned."""
    img = np.full((8, 16, 3), 500, np.uint16)
    path = os.path.join(tmp, "bytes.dng")
    r2d.write_dng(path, img, extra_tags=[[50740, dl.IFD_BYTE, 5, [1, 2, 3, 4, 5]]])
    tags, data = check_file(path, img)
    typ, count, off, _ = tags[50740]
    assert count == 5 and data[off:off + 5] == bytes([1, 2, 3, 4, 5])


def run_all():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn(tmp)
                    print("PASS  %s" % name)
                except Exception as e:      # noqa: BLE001 - report every test, then fail
                    failures += 1
                    print("FAIL  %s: %s" % (name, e))
    print("%d failure(s)" % failures)
    return failures


# pytest: give each test a temporary folder
try:
    import pytest

    @pytest.fixture
    def tmp(tmp_path):
        return str(tmp_path)
except ImportError:
    pass


if __name__ == "__main__":
    sys.exit(run_all())
