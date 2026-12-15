"""dng_lite_wr.validate: check that DNG files will open correctly in third-party raw converters
(Lightroom / ACR, Capture One, darktable, RawTherapee).

    python -m dng_lite_wr.validate FILE.dng [FILE.dng ...]
    python -m dng_lite_wr.validate --mono FILE.dng          # also require a monochrome (1 plane) DNG
    python -m dng_lite_wr.validate --no-exiftool FILE.dng   # skip the exiftool second opinion

Exit code 0 when every file passes, 1 when any check fails (FAIL lines). WARN lines don't fail a file.

It reads the TIFF/DNG structure itself (standard library only, memory-mapped, so a 300 MB file is
cheap), finds the raw image (NewSubFileType 0: IFD0, or a SubIFD when IFD0 holds a preview), and checks:
  structure   header, tag order, tag data and image data inside the file, IFD chain, values on even
              (word) offsets, ASCII values NUL terminated
  required    DNGVersion, UniqueCameraModel, ColorMatrix1 (colour files)
  tag types   the types Adobe's DNG SDK accepts: a tag with any other type is ignored by it
  geometry    width / height / samples / bits against strips or tiles (uncompressed data)
  colour      ColorMatrix size, every channel responds to white, AsShotNeutral, AnalogBalance
  levels      BlackLevel < WhiteLevel <= 2^bits - 1, and (uncompressed data, numpy) the pixel values
  crop        DefaultCrop and ActiveArea inside the image
  mono        1 plane, no CFA tags (always when the file is monochrome; required with --mono)
If exiftool is found (PATH or the EXIFTOOL variable), its -validate result is added as a second opinion.
"""
import argparse
import mmap
import os
import shutil
import struct
import subprocess
import sys

# TIFF field types: size in bytes, struct format (None: decoded specially)
TYPES = {1: (1, "B"), 2: (1, None), 3: (2, "H"), 4: (4, "I"), 5: (8, None), 6: (1, "b"), 7: (1, "B"),
         8: (2, "h"), 9: (4, "i"), 10: (8, None), 11: (4, "f"), 12: (8, "d"), 13: (4, "I")}
TYPE_NAMES = {1: "BYTE", 2: "ASCII", 3: "SHORT", 4: "LONG", 5: "RATIONAL", 6: "SBYTE", 7: "UNDEFINED",
              8: "SSHORT", 9: "SLONG", 10: "SRATIONAL", 11: "FLOAT", 12: "DOUBLE", 13: "IFD"}
SHORT, LONG, RATIONAL, SRATIONAL, BYTE, ASCII = 3, 4, 5, 10, 1, 2

# Tags checked here
NEW_SUBFILE_TYPE, WIDTH, LENGTH, BPS, COMPRESSION, PHOTOMETRIC = 254, 256, 257, 258, 259, 262
STRIP_OFFSETS, SPP, ROWS_PER_STRIP, STRIP_BYTES = 273, 277, 278, 279
TILE_WIDTH, TILE_LENGTH, TILE_OFFSETS, TILE_BYTES, SUB_IFDS = 322, 323, 324, 325, 330
CFA_REPEAT, CFA_PATTERN, CFA_PLANE_COLOR = 33421, 33422, 50710
DNG_VERSION, UNIQUE_MODEL = 50706, 50708
BLACK_LEVEL, WHITE_LEVEL, DEFAULT_CROP_ORIGIN, DEFAULT_CROP_SIZE = 50714, 50717, 50719, 50720
COLOR_MATRIX1, COLOR_MATRIX2, CAMERA_CAL1, CAMERA_CAL2 = 50721, 50722, 50723, 50724
ANALOG_BALANCE, AS_SHOT_NEUTRAL, AS_SHOT_WHITE_XY, BASELINE_EXPOSURE = 50727, 50728, 50729, 50730
CAL_ILLUMINANT1, CAL_ILLUMINANT2, ACTIVE_AREA = 50778, 50779, 50829
FORWARD_MATRIX1, FORWARD_MATRIX2 = 50964, 50965

TAG_NAMES = {WIDTH: "ImageWidth", LENGTH: "ImageLength", BPS: "BitsPerSample", COMPRESSION: "Compression",
             PHOTOMETRIC: "PhotometricInterpretation", SPP: "SamplesPerPixel", DNG_VERSION: "DNGVersion",
             UNIQUE_MODEL: "UniqueCameraModel", BLACK_LEVEL: "BlackLevel", WHITE_LEVEL: "WhiteLevel",
             DEFAULT_CROP_ORIGIN: "DefaultCropOrigin", DEFAULT_CROP_SIZE: "DefaultCropSize",
             COLOR_MATRIX1: "ColorMatrix1", COLOR_MATRIX2: "ColorMatrix2", CAMERA_CAL1: "CameraCalibration1",
             CAMERA_CAL2: "CameraCalibration2", ANALOG_BALANCE: "AnalogBalance", AS_SHOT_NEUTRAL: "AsShotNeutral",
             AS_SHOT_WHITE_XY: "AsShotWhiteXY", BASELINE_EXPOSURE: "BaselineExposure",
             CAL_ILLUMINANT1: "CalibrationIlluminant1", CAL_ILLUMINANT2: "CalibrationIlluminant2",
             ACTIVE_AREA: "ActiveArea", FORWARD_MATRIX1: "ForwardMatrix1", FORWARD_MATRIX2: "ForwardMatrix2"}

# Types the DNG spec allows (Adobe's SDK ignores the tag otherwise). Tags that live in IFD0 vs the raw IFD.
ALLOWED_TYPES = {DNG_VERSION: {BYTE}, UNIQUE_MODEL: {ASCII}, CAL_ILLUMINANT1: {SHORT}, CAL_ILLUMINANT2: {SHORT},
                 COLOR_MATRIX1: {SRATIONAL}, COLOR_MATRIX2: {SRATIONAL}, CAMERA_CAL1: {SRATIONAL},
                 CAMERA_CAL2: {SRATIONAL}, FORWARD_MATRIX1: {SRATIONAL}, FORWARD_MATRIX2: {SRATIONAL},
                 ANALOG_BALANCE: {RATIONAL}, AS_SHOT_NEUTRAL: {SHORT, RATIONAL}, AS_SHOT_WHITE_XY: {RATIONAL},
                 BASELINE_EXPOSURE: {SRATIONAL}, BLACK_LEVEL: {SHORT, LONG, RATIONAL},
                 WHITE_LEVEL: {SHORT, LONG}, DEFAULT_CROP_ORIGIN: {SHORT, LONG, RATIONAL},
                 DEFAULT_CROP_SIZE: {SHORT, LONG, RATIONAL}, ACTIVE_AREA: {SHORT, LONG}}
REQUIRED_IF_COLOR = {COLOR_MATRIX1}
COMPRESSIONS = {1: "uncompressed", 7: "lossless JPEG", 8: "deflate", 34892: "lossy JPEG", 52546: "JPEG XL"}
PHOTOMETRICS = {32803: "CFA", 34892: "LinearRaw"}
# XYZ of the calibration illuminant (Y = 1). Unknown illuminants fall back to D65.
ILLUMINANT_XYZ = {17: (1.0985, 1.0, 0.3558), 21: (0.9504, 1.0, 1.0888), 23: (0.9642, 1.0, 0.8251)}


class Tag:
    def __init__(self, tiff, tag, dtype, count, entry_pos):
        self.tiff, self.tag, self.type, self.count = tiff, tag, dtype, count
        size = TYPES.get(dtype, (1, None))[0] * count
        self.size = size
        self.ptr = entry_pos + 8 if size <= 4 else tiff.u32(entry_pos + 8)
        self.inline = size <= 4

    @property
    def name(self):
        return TAG_NAMES.get(self.tag, "tag %d" % self.tag)

    def in_file(self):
        return self.ptr + self.size <= self.tiff.size

    def values(self):
        t, e, p = self.tiff, self.tiff.endian, self.ptr
        if not self.in_file():
            return []
        if self.type == ASCII:
            return t.data[p:p + self.count].split(b"\0")[0].decode("latin-1")
        if self.type in (RATIONAL, SRATIONAL):
            f = "I" if self.type == RATIONAL else "i"
            raw = struct.unpack_from("%s%d%s" % (e, 2 * self.count, f), t.data, p)
            return [n / d if d else 0.0 for n, d in zip(raw[0::2], raw[1::2])]
        fmt = TYPES.get(self.type, (1, "B"))[1] or "B"
        return list(struct.unpack_from("%s%d%s" % (e, self.count, fmt), t.data, p))


class IFD:
    def __init__(self, tiff, offset, where):
        self.offset, self.where, self.order = offset, where, []
        n = tiff.u16(offset)
        self.tags = {}
        for i in range(n):
            pos = offset + 2 + 12 * i
            tag, dtype, count = struct.unpack_from(tiff.endian + "HHI", tiff.data, pos)
            self.order.append(tag)
            self.tags[tag] = Tag(tiff, tag, dtype, count, pos)
        self.next = tiff.u32(offset + 2 + 12 * n)

    def get(self, tag, default=None):
        t = self.tags.get(tag)
        return t.values() if t is not None else default

    def first(self, tag, default=None):
        v = self.get(tag)
        return v[0] if v else default


class TIFF:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.size = os.fstat(f.fileno()).st_size
            self.data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        self.endian = {b"II": "<", b"MM": ">"}.get(self.data[:2])
        if self.endian is None or self.u16(2) != 42:
            raise ValueError("not a TIFF/DNG file (bad header)")

    def close(self):
        self.data.close()

    def u16(self, p):
        return struct.unpack_from(self.endian + "H", self.data, p)[0]

    def u32(self, p):
        return struct.unpack_from(self.endian + "I", self.data, p)[0]

    def valid_ifd_offset(self, off):
        return 8 <= off and off + 2 <= self.size and off + 2 + 12 * self.u16(off) + 4 <= self.size


class Report:
    def __init__(self):
        self.fails, self.warns, self.info = [], [], []

    def fail(self, msg):
        self.fails.append(msg)

    def warn(self, msg):
        self.warns.append(msg)


def read_ifds(tiff, rep):
    """IFD0's chain plus every SubIFD (recursively). Returns the list of IFDs."""
    ifds, seen = [], set()

    def walk(off, where):
        while off:
            if off in seen:
                rep.fail("%s: IFD offset %d loops back to an IFD already read" % (where, off))
                return
            if off & 1:
                rep.warn("%s: IFD starts at odd offset %d (TIFF wants a word boundary)" % (where, off))
            if not tiff.valid_ifd_offset(off):
                rep.fail("%s: IFD offset %d points outside the file (size %d)" % (where, off, tiff.size))
                return
            seen.add(off)
            ifd = IFD(tiff, off, where)
            ifds.append(ifd)
            for k, sub in enumerate(ifd.get(SUB_IFDS, [])):
                walk(sub, "%s SubIFD %d" % (where, k))
            off = ifd.next
            where = "IFD%d" % (int(where[3:]) + 1) if where[3:].isdigit() else where + " next"

    walk(tiff.u32(4), "IFD0")
    return ifds


def check_structure(ifds, rep):
    for ifd in ifds:
        if ifd.order != sorted(ifd.order):
            rep.fail("%s: tags are not in ascending order (TIFF requires it; some readers stop at the "
                     "first out-of-order tag)" % ifd.where)
        if len(set(ifd.order)) != len(ifd.order):
            rep.fail("%s: duplicate tags" % ifd.where)
        for t in ifd.tags.values():
            if t.type not in TYPES:
                rep.warn("%s: %s has unknown type %d" % (ifd.where, t.name, t.type))
            elif not t.in_file():
                rep.fail("%s: %s data (offset %d, %d bytes) runs past the end of the file" % (
                    ifd.where, t.name, t.ptr, t.size))
            else:
                if not t.inline and t.ptr & 1:
                    rep.warn("%s: %s data starts at odd offset %d (TIFF wants values on a word boundary; "
                             "strict readers reject it)" % (ifd.where, t.name, t.ptr))
                if t.type == ASCII and t.count and t.tiff.data[t.ptr + t.count - 1] != 0:
                    rep.warn("%s: %s is not NUL terminated within its count of %d" % (ifd.where, t.name, t.count))


def check_types(ifd, rep, planes):
    for tag, allowed in ALLOWED_TYPES.items():
        t = ifd.tags.get(tag)
        if t is None or t.type in allowed:
            continue
        msg = "%s: %s is %s, the DNG spec needs %s. Adobe's DNG SDK ignores the tag" % (
            ifd.where, t.name, TYPE_NAMES.get(t.type, t.type), "/".join(TYPE_NAMES[a] for a in sorted(allowed)))
        (rep.fail if tag in REQUIRED_IF_COLOR and planes > 1 else rep.warn)(msg)


def image_data_layout(raw, rep):
    """Return (offsets, byte_counts, expected_uncompressed_bytes) for the raw IFD's strips or tiles."""
    width, height = raw.first(WIDTH, 0), raw.first(LENGTH, 0)
    spp = raw.first(SPP, 1)
    bits = raw.first(BPS, 8)
    if TILE_OFFSETS in raw.tags:
        offsets, counts = raw.get(TILE_OFFSETS, []), raw.get(TILE_BYTES, [])
        tw, tl = raw.first(TILE_WIDTH, 0), raw.first(TILE_LENGTH, 0)
        if not tw or not tl:
            rep.fail("raw IFD: TileOffsets without TileWidth / TileLength")
            return offsets, counts, 0
        across, down = -(-width // tw), -(-height // tl)
        if len(offsets) != across * down:
            rep.fail("raw IFD: %d tiles, but %d x %d tiles of %d x %d are needed for %d x %d" % (
                len(offsets), across, down, tw, tl, width, height))
        return offsets, counts, tw * tl * spp * bits // 8 * across * down
    offsets, counts = raw.get(STRIP_OFFSETS, []), raw.get(STRIP_BYTES, [])
    if not offsets:
        rep.fail("raw IFD: no StripOffsets or TileOffsets: there is no image data")
    rows = raw.first(ROWS_PER_STRIP, height) or height
    if offsets and len(offsets) != -(-height // rows):
        rep.fail("raw IFD: %d strips, but RowsPerStrip %d needs %d for %d rows" % (
            len(offsets), rows, -(-height // rows), height))
    return offsets, counts, width * height * spp * bits // 8


def check_pixels(tiff, raw, offsets, counts, white, black, rep):
    """Uncompressed 8/16-bit data only: compare the pixel values with WhiteLevel (sampled, needs numpy)."""
    try:
        import numpy as np
    except ImportError:
        return
    bits = raw.first(BPS, 8)
    if bits not in (8, 16) or TILE_OFFSETS in raw.tags:
        return
    dtype = np.dtype(np.uint8 if bits == 8 else (tiff.endian + "u2"))
    peak = 0
    for off, n in zip(offsets, counts):
        a = np.frombuffer(tiff.data, dtype=dtype, count=n // dtype.itemsize, offset=off)
        peak = max(peak, int(a[::97].max()) if a.size else 0)    # every 97th value: fast, and plenty for a peak
    white_min = min(white)
    if peak > white_min:
        rep.warn("pixel values reach %d, above WhiteLevel %d: they will be clipped" % (peak, white_min))
    elif peak - max(black, default=0) < (white_min - max(black, default=0)) / 4:
        rep.warn("the brightest pixels (%d) use under 1/4 of the BlackLevel..WhiteLevel range (%d..%d): the "
                 "image will look 2+ stops dark. Is WhiteLevel right for %d-bit data in a %d-bit container?" % (
                     peak, max(black, default=0), white_min, max(peak.bit_length(), 1), bits))
    rep.info.append("pixel peak (sampled)  %d of WhiteLevel %d" % (peak, white_min))


def check_color(ifd0, raw, planes, rep):
    cm = ifd0.get(COLOR_MATRIX1)
    if cm is None:
        if planes > 1:
            rep.fail("Missing ColorMatrix1 (required for colour DNGs)")
        return
    if len(cm) != 3 * planes:
        rep.fail("ColorMatrix1 has %d values, a %d-plane DNG needs %d (%d x 3)" % (len(cm), planes, 3 * planes, planes))
        return
    rep.info.append("ColorMatrix1          %s" % [round(x, 4) for x in cm])
    illum = ifd0.first(CAL_ILLUMINANT1)
    if illum is None:
        rep.warn("ColorMatrix1 without CalibrationIlluminant1: readers assume an unknown illuminant")
    white = ILLUMINANT_XYZ.get(illum, ILLUMINANT_XYZ[21])
    rows = [cm[3 * i:3 * i + 3] for i in range(planes)]
    for i, row in enumerate(rows):
        response = sum(a * b for a, b in zip(row, white))
        if response <= 0.01:
            rep.fail("ColorMatrix1 row %d gives %.4f for the illuminant's white: that channel reads as black "
                     "(converters show a black or wrongly coloured image)" % (i + 1, response))
    if planes == 3:
        (a, b, c), (d, e, f), (g, h, k) = rows
        det = a * (e * k - f * h) - b * (d * k - f * g) + c * (d * h - e * g)
        if abs(det) < 1e-6:
            rep.fail("ColorMatrix1 is singular (determinant %.2g): it can't be inverted to camera -> XYZ" % det)
    for tag in (ANALOG_BALANCE, AS_SHOT_NEUTRAL):
        v = ifd0.get(tag)
        if v is None:
            continue
        name = TAG_NAMES[tag]
        if len(v) != planes:
            rep.fail("%s has %d values, a %d-plane DNG needs %d" % (name, len(v), planes, planes))
        elif any(x <= 0 for x in v):
            rep.fail("%s has a value <= 0: %s" % (name, [round(x, 4) for x in v]))
        elif tag == AS_SHOT_NEUTRAL and any(x > 1.0 for x in v):
            rep.warn("AsShotNeutral has a value above 1 (%s): it should be normalised so the largest is <= 1" % (
                [round(x, 4) for x in v]))
        elif tag == ANALOG_BALANCE and any(not 0.1 <= x <= 10 for x in v):
            rep.warn("AnalogBalance %s is far from 1: it multiplies the raw values per channel" % (
                [round(x, 4) for x in v]))
    if AS_SHOT_NEUTRAL in ifd0.tags and AS_SHOT_WHITE_XY in ifd0.tags:
        rep.warn("both AsShotNeutral and AsShotWhiteXY are set: the DNG spec allows only one")
    be = ifd0.first(BASELINE_EXPOSURE)
    if be is not None:
        rep.info.append("BaselineExposure      %+.2f EV" % be)


def check_levels(tiff, raw, offsets, counts, compression, rep):
    bits, spp = raw.first(BPS, 8), raw.first(SPP, 1)
    max_value = (1 << bits) - 1
    white = raw.get(WHITE_LEVEL) or [max_value]
    black = raw.get(BLACK_LEVEL) or [0]
    if len(white) not in (1, spp):
        rep.fail("WhiteLevel has %d values, needs 1 or SamplesPerPixel (%d)" % (len(white), spp))
    if any(w > max_value for w in white):
        rep.fail("WhiteLevel %s is above the %d-bit maximum %d" % (white, bits, max_value))
    if max(black) >= min(white):
        rep.fail("BlackLevel %s is not below WhiteLevel %s" % ([round(b, 2) for b in black], white))
    rep.info.append("levels                black %s  white %s  (%d-bit samples)" % (
        [round(b, 2) for b in black][:4], white, bits))
    if compression == 1:
        check_pixels(tiff, raw, offsets, counts, white, black, rep)


def check_crop(raw, rep):
    width, height = raw.first(WIDTH, 0), raw.first(LENGTH, 0)
    area = raw.get(ACTIVE_AREA)
    if area:
        if len(area) != 4:
            rep.fail("ActiveArea needs 4 values (top, left, bottom, right), has %d" % len(area))
        else:
            top, left, bottom, right = area
            if not (0 <= top < bottom <= height and 0 <= left < right <= width):
                rep.fail("ActiveArea %s is outside the %d x %d image" % (area, width, height))
            width, height = right - left, bottom - top
    origin, size = raw.get(DEFAULT_CROP_ORIGIN), raw.get(DEFAULT_CROP_SIZE)
    if origin and size:
        if origin[0] + size[0] > width + 0.5 or origin[1] + size[1] > height + 0.5:
            rep.fail("DefaultCrop (origin %s, size %s) is outside the %d x %d active area" % (
                origin, size, width, height))


def check_mono(ifd0, raw, planes, rep, required):
    if planes != 1:
        if required:
            rep.fail("--mono: the raw image has %d colour planes, a monochrome DNG has 1" % planes)
        return
    if raw.tags.get(BPS) is not None and raw.tags[BPS].count != 1:
        rep.fail("BitsPerSample has %d values, a monochrome DNG has 1" % raw.tags[BPS].count)
    cfa = [TAG_NAMES.get(t, str(t)) for t in (CFA_REPEAT, CFA_PATTERN, CFA_PLANE_COLOR) if t in raw.tags]
    if cfa:
        rep.fail("CFA tags %s in a monochrome DNG: raw converters will try to demosaic it" % cfa)


def validate(path, mono_required=False):
    """Checks one file: returns (Report, description of the raw image or None)."""
    rep = Report()
    try:
        tiff = TIFF(path)
    except (OSError, ValueError) as e:
        rep.fail(str(e))
        return rep, None
    try:
        return _validate(tiff, rep, mono_required)
    finally:
        tiff.close()                #release the file (Windows keeps a mapped file locked)


def _validate(tiff, rep, mono_required):
    ifds = read_ifds(tiff, rep)
    if not ifds:
        return rep, None
    check_structure(ifds, rep)
    ifd0 = ifds[0]
    raws = [i for i in ifds if i.first(NEW_SUBFILE_TYPE, 0) == 0]
    if not raws:
        rep.fail("no IFD with NewSubFileType 0: there is no main (raw) image")
        return rep, None
    raw = raws[0]

    if DNG_VERSION not in ifd0.tags:
        rep.fail("IFD0: missing DNGVersion: this is a TIFF, not a DNG")
    if UNIQUE_MODEL not in ifd0.tags:
        rep.fail("IFD0: missing UniqueCameraModel (required by the DNG spec)")

    width, height = raw.first(WIDTH, 0), raw.first(LENGTH, 0)
    spp, bps = raw.first(SPP, 1), raw.get(BPS, [8])
    if not width or not height:
        rep.fail("%s: missing ImageWidth / ImageLength" % raw.where)
    if len(bps) != spp or len(set(bps)) != 1:
        rep.fail("%s: BitsPerSample %s doesn't match SamplesPerPixel %d" % (raw.where, bps, spp))
    photometric = raw.first(PHOTOMETRIC)
    if photometric not in PHOTOMETRICS:
        rep.fail("%s: PhotometricInterpretation %s: a raw DNG image is CFA (32803) or LinearRaw (34892)" % (
            raw.where, photometric))
    planes = len(raw.get(CFA_PLANE_COLOR, [0, 1, 2])) if photometric == 32803 else spp
    compression = raw.first(COMPRESSION, 1)
    if compression not in COMPRESSIONS:
        rep.warn("%s: Compression %d is not one DNG readers commonly support" % (raw.where, compression))

    offsets, counts, expected = image_data_layout(raw, rep)
    if len(offsets) != len(counts):
        rep.fail("%s: %d data offsets but %d byte counts" % (raw.where, len(offsets), len(counts)))
    for off, n in zip(offsets, counts):
        if off + n > tiff.size:
            rep.fail("%s: image data (offset %d, %d bytes) runs past the end of the file: truncated?" % (
                raw.where, off, n))
            break
    if compression == 1 and sum(counts) < expected:
        rep.fail("%s: uncompressed image needs %d bytes, the byte counts add up to %d" % (
            raw.where, expected, sum(counts)))

    check_types(ifd0, rep, planes)
    if raw is not ifd0:
        check_types(raw, rep, planes)
    check_color(ifd0, raw, planes, rep)
    check_levels(tiff, raw, offsets, counts, compression, rep)
    check_crop(raw, rep)
    check_mono(ifd0, raw, planes, rep, mono_required)

    desc = "%d x %d %s, %d plane%s x %d bit, %s, raw image in %s" % (
        width, height, PHOTOMETRICS.get(photometric, "?"), planes, "s" if planes > 1 else "", bps[0],
        COMPRESSIONS.get(compression, "compression %d" % compression), raw.where)
    return rep, desc


def exiftool_validate(path, exe):
    """exiftool -validate as a second opinion: returns (ok, [messages])."""
    try:
        out = subprocess.run([exe, "-validate", "-warning", "-error", "-a", "-s", "-s", "-s", path],
                             capture_output=True, text=True, timeout=120).stdout.splitlines()
    except (OSError, subprocess.SubprocessError) as e:
        return True, ["exiftool did not run: %s" % e]
    out = [line.strip() for line in out if line.strip()]
    return (not out or out[0] == "OK"), out


def find_exiftool():
    return os.environ.get("EXIFTOOL") or shutil.which("exiftool")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check DNG files for problems that break third-party raw converters.")
    ap.add_argument("files", nargs="+", help="DNG files")
    ap.add_argument("--mono", action="store_true", help="require a monochrome (1 plane) DNG")
    ap.add_argument("--no-exiftool", action="store_true", help="don't add exiftool's -validate result")
    args = ap.parse_args(argv)
    exe = None if args.no_exiftool else find_exiftool()

    failed = 0
    for path in args.files:
        rep, desc = validate(path, args.mono)
        print("\n[%s]" % path)
        if desc:
            print("  " + desc)
        for line in rep.info:
            print("  " + line)
        if exe:
            ok, msgs = exiftool_validate(path, exe)
            for m in msgs[1:]:         #msgs[0] is the summary ("OK" or "2 Warnings"), printed below
                rep.warn("exiftool: " + m)
            print("  exiftool -validate    %s" % (msgs[0] if msgs else "OK"))
        for w in rep.warns:
            print("  WARN  " + w)
        for f in rep.fails:
            print("  FAIL  " + f)
        print("  " + ("FAIL" if rep.fails else "PASS"))
        failed += bool(rep.fails)
    if len(args.files) > 1:
        print("\n%d of %d files failed" % (failed, len(args.files)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
