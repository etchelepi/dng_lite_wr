"""Tag ID tests: csrc/dng_tags.h and the Python constants must agree, and match ExifTool's tag table.

    python tests/test_tag_ids.py        (or: python -m pytest tests)

The ExifTool check runs when exiftool is on the PATH (or the EXIFTOOL variable names it); otherwise only the
C / Python comparison runs. A few names differ from ExifTool's and are mapped or skipped below.
"""
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import dng_lite_wr as dl

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = os.path.join(HERE, "..", "csrc", "dng_tags.h")

# Our name -> ExifTool's name, where they differ
EXIFTOOL_NAME = {"ImageLength": "ImageHeight", "xResolutionOffset": "XResolution",
                 "yResolutionOffset": "YResolution", "softwareOffset": "Software", "NewSubfileType": "SubfileType",
                 "DateTime": "ModifyDate", "CFAPattern": "CFAPattern2", "LensInfo": "DNGLensInfo",
                 "OriginalBestQualityFinalSize": "OriginalBestQualitySize", "RGBTable": "RGBTables"}
# Constants that are values, not tag IDs
NOT_TAGS = re.compile(r"^(D\d\d|Magic|Uncompressed|Compression_\w+|resoultionUnit_\w+|PlanarConfig_\w+|"
                      r"LinearRaw|ColorFilterArray|orin_\w+)$")


def c_tags():
    out = {}
    for name, num in re.findall(r"^#define\s+((?:DNG|TIFF|EXIF)_\w+)\s+(\d+)", open(HEADER, encoding="utf-8").read(), re.M):
        assert name not in out, "%s defined twice in dng_tags.h" % name
        out[name] = int(num)
    return out


def py_tags():
    return {k: v for k, v in vars(dl).items() if re.match(r"^(DNG|TIFF|EXIF)_\w+$", k) and isinstance(v, int)}


def test_c_matches_python():
    c, p = c_tags(), py_tags()
    diff = ["%s: C %d, Python %d" % (k, c[k], p[k]) for k in sorted(set(c) & set(p)) if c[k] != p[k]]
    assert not diff, diff


def test_no_duplicate_ids():
    seen = {}
    for k, v in c_tags().items():
        if not NOT_TAGS.match(k.split("_", 1)[1]):
            assert v not in seen, "%s and %s are both %d" % (seen[v], k, v)
            seen[v] = k


def exiftool_ids():
    exe = os.environ.get("EXIFTOOL") or shutil.which("exiftool")
    if not exe:
        return None
    xml = subprocess.run([exe, "-listx"], capture_output=True, check=True).stdout
    table = [t for t in ET.fromstring(xml).iter("table") if t.get("name") == "Exif::Main"][0]
    ids = {}
    for t in table.iter("tag"):
        ids.setdefault(t.get("name"), set()).add(int(t.get("id")))
    return ids


def test_against_exiftool():
    ids = exiftool_ids()
    if ids is None:
        print("      (exiftool not found: skipped)")
        return
    wrong = []
    for table in (c_tags(), py_tags()):
        for k, v in table.items():
            short = k.split("_", 1)[1]
            if NOT_TAGS.match(short):
                continue
            name = EXIFTOOL_NAME.get(short, short)
            if name in ids and v not in ids[name]:
                wrong.append("%s = %d, ExifTool's %s is %s" % (k, v, name, sorted(ids[name])))
    assert not wrong, wrong


def run_all():
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS  %s" % name)
            except Exception as e:      # noqa: BLE001 - report every test, then fail
                failures += 1
                print("FAIL  %s: %s" % (name, e))
    print("%d failure(s)" % failures)
    return failures


if __name__ == "__main__":
    sys.exit(run_all())
