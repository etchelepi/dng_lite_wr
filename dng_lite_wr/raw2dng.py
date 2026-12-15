"""raw2dng: write linear DNG files from image data, through the dng_lite_wr C library.

Nothing here knows about film or negatives. There are two halves:

  Reading   decode a camera RAW (rawpy / LibRaw) into linear camera RGB, and read its colour matrix and
            white balance.
  Writing   write_dng() takes any linear image (1 or 3 channels, uint16 or float) plus its colour data and
            writes a LinearRaw DNG.

The image can come from anywhere. An example with data that isn't from rawpy (the Foveon X3F layers, black
level subtracted, in camera layer space, with a WB gain and a camera -> linear sRGB matrix from CAMF):

    from dng_lite_wr import raw2dng as r2d
    cam_to_xyz = r2d.srgb_2_XYZ @ ccm @ np.diag(wb_gain)          # camera layers -> XYZ (D65)
    r2d.write_dng("out.dng", img,                                  # float32 H x W x 3
                  white_level   = clip_level,                      # the input value that is white
                  color_matrix  = r2d.xyz_to_camera_matrix(cam_to_xyz),
                  as_shot_neutral = 1.0 / wb_gain,
                  illuminant    = r2d.ILLUMINANT_D65,
                  orientation   = r2d.orientation_from_degrees(rotation),
                  make="SIGMA", model="sd Quattro")

Add bits=14, compression="ljpeg" for a 14-bit lossless-JPEG DNG (about half the size). That needs the
optional imagecodecs package; without it the DNG is written uncompressed, with a warning.
"""
import os
import json
import re
import subprocess
import atexit
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np

try:
    import rawpy        #Only needed for the RAW reading half
except ImportError:
    rawpy = None
try:
    import exiftool     #pyexiftool: keeps one exiftool process running instead of starting one per image
except ImportError:
    exiftool = None

#The C DNG writer (this package)
import dng_lite_wr as dl


# =============================================================================================================
# Colour constants
# =============================================================================================================
identity_mat    = np.eye(3)

srgb_2_XYZ      = np.array([    [0.4124564 ,0.3575761 ,0.1804375],
                                [0.2126729 ,0.7151522 ,0.0721750],
                                [0.0193339 ,0.1191920 ,0.9503041] ])
XYZ_2_srgb      = np.linalg.inv(srgb_2_XYZ)

proPhoto_2_XYZ  = np.array([    [0.7976749 ,0.1351917 ,0.0313534],
                                [0.2880402 ,0.7118741 ,0.0000857],
                                [0.0000000 ,0.0000000 ,0.8252100] ])
XYZ_2_proPhoto  = np.linalg.inv(proPhoto_2_XYZ)

#White points (XYZ, Y = 1)
D65_WHITE_XYZ   = np.array([0.95047, 1.0, 1.08883])
D50_WHITE_XYZ   = np.array([0.96422, 1.0, 0.82521])

#Bradford chromatic adaptation
D65_2_D50_brad = np.array([[ 1.0478112,  0.0228866, -0.0501270],
                           [ 0.0295424,  0.9904844, -0.0170491],
                           [-0.0092345,  0.0150436,  0.7521316]])
D50_2_D65_brad = np.array([[ 0.9555766, -0.0230393,  0.0631636],
                           [-0.0282895,  1.0099416,  0.0210077],
                           [ 0.0122982, -0.0204830,  1.3299098]])
A_WHITE_XYZ     = np.array([1.09850, 1.0, 0.35585])     #Standard illuminant A
D55_WHITE_XYZ   = np.array([0.95682, 1.0, 0.92149])

_BRADFORD = np.array([[ 0.8951,  0.2664, -0.1614],
                      [-0.7502,  1.7135,  0.0367],
                      [ 0.0389, -0.0685,  1.0296]])

def bradford(src_white_xyz, dst_white_xyz):
    """Bradford chromatic adaptation matrix (XYZ -> XYZ) taking src_white to dst_white."""
    s = _BRADFORD @ np.asarray(src_white_xyz, dtype=np.float64)
    d = _BRADFORD @ np.asarray(dst_white_xyz, dtype=np.float64)
    return np.linalg.inv(_BRADFORD) @ np.diag(d / s) @ _BRADFORD

#The A and D55 ones are computed: the hand-typed tables they replace didn't map one white onto the other
#(D65 -> D55 landed at xy 0.3262 0.3412 instead of 0.3324 0.3474).
D65_2_D55_brad = bradford(D65_WHITE_XYZ, D55_WHITE_XYZ)
D55_2_D65_brad = bradford(D55_WHITE_XYZ, D65_WHITE_XYZ)
D65_2_A_brad   = bradford(D65_WHITE_XYZ, A_WHITE_XYZ)
A_2_D65_brad   = bradford(A_WHITE_XYZ, D65_WHITE_XYZ)
D50_2_D55_brad = bradford(D50_WHITE_XYZ, D55_WHITE_XYZ)
D55_2_D50_brad = bradford(D55_WHITE_XYZ, D50_WHITE_XYZ)
D50_2_A_brad   = bradford(D50_WHITE_XYZ, A_WHITE_XYZ)
A_2_D50_brad   = bradford(A_WHITE_XYZ, D50_WHITE_XYZ)
D55_2_A_brad   = bradford(D55_WHITE_XYZ, A_WHITE_XYZ)
A_2_D55_brad   = bradford(A_WHITE_XYZ, D55_WHITE_XYZ)

#CalibrationIlluminant values (EXIF LightSource)
ILLUMINANT_UNKNOWN      = 0
ILLUMINANT_DAYLIGHT     = 1
ILLUMINANT_FLUORESCENT  = 2
ILLUMINANT_TUNGSTEN     = 3
ILLUMINANT_FLASH        = 4
ILLUMINANT_STD_A        = 17
ILLUMINANT_D55          = 20
ILLUMINANT_D65          = 21
ILLUMINANT_D75          = 22
ILLUMINANT_D50          = 23

#ColorMatrix1 for a 1 channel image: XYZ -> the single plane (the D50 white, as the B&W tools have always written)
MONO_COLOR_MATRIX       = np.array([0.9642, 1.0000, 0.8249])


def xyz_to_camera_matrix(camera_to_xyz, white_xyz=D65_WHITE_XYZ):
    """DNG ColorMatrix (XYZ -> camera) from a camera -> XYZ matrix, normalized the way the DNG spec expects:
    the calibration illuminant's white (white_xyz, Y = 1) maps to a camera value whose largest channel is 1.

    From a camera -> linear RGB matrix (applied after the white balance gains), camera_to_xyz is
    rgb_2_XYZ @ cam_to_rgb @ np.diag(wb_gains), e.g. srgb_2_XYZ for linear sRGB output."""
    m = np.linalg.inv(np.asarray(camera_to_xyz, dtype=np.float64))
    return m / float(np.max(m @ np.asarray(white_xyz, dtype=np.float64)))


# =============================================================================================================
# Orientation
# =============================================================================================================
# TIFF Orientation tag values
# 1 = Horizontal (normal)
# 2 = Mirror horizontal
# 3 = Rotate 180
# 4 = Mirror vertical
# 5 = Mirror horizontal and rotate 270 CW
# 6 = Rotate 90 CW
# 7 = Mirror horizontal and rotate 90 CW
# 8 = Rotate 270 CW

def orientation_from_degrees(degrees, mirror=False):
    """TIFF Orientation for an image that must be turned `degrees` clockwise (0, 90, 180, 270) to be upright,
    after mirroring it left to right if mirror is set."""
    plain  = {0: 1, 90: 6, 180: 3, 270: 8}
    mirr   = {0: 2, 90: 7, 180: 4, 270: 5}
    return (mirr if mirror else plain).get(int(degrees) % 360, 1)

def libraw_flip(degree):
    """LibRaw's user_flip code for a rotation (0, 90, 180, 270), used when decoding with rawpy."""
    return {90: 5, 180: 3, 270: 6}.get(degree, 0)

rotate_tag_tiff = libraw_flip   #Old name


# =============================================================================================================
# RAW input (rawpy / LibRaw)
# =============================================================================================================
def decode_raw(raw, rot=0, half_size=False, auto_wb=False):
    """Linear camera RGB (uint16, H x W x 3) from a rawpy RAW: no white balance, scaling, brightening or gamma.

    half_size: 2x2 binned instead of demosaiced, with the fast settings (linear, no noise reduction / median
    passes). It is a quarter of the pixels and much quicker, for previews and measuring.
    auto_wb: let LibRaw white balance the image (useful for B&W)."""
    if rawpy is None:
        raise ImportError("rawpy is needed to decode RAW files")
    kw = dict(gamma             = (1,1),
              half_size         = bool(half_size),
              no_auto_scale     = True,
              no_auto_bright    = True,
              use_camera_wb     = False,
              use_auto_wb       = auto_wb,
              user_flip         = libraw_flip(rot),
              user_wb           = [1,1,1,1],     #A list: rawpy 0.28 rejects a tuple
              output_color      = rawpy.ColorSpace.raw,
              output_bps        = 16)
    if half_size:
        kw.update(demosaic_algorithm   = rawpy.DemosaicAlgorithm.LINEAR,
                  fbdd_noise_reduction = rawpy.FBDDNoiseReductionMode.Off,
                  median_filter_passes = 0)
    return raw.postprocess(**kw)

def raw_decode_half(raw, rot, auto_wb=False):
    """Half size (2x2 binned, no demosaic) linear decode. See decode_raw."""
    return decode_raw(raw, rot=rot, half_size=True, auto_wb=auto_wb)

def raw_color_matrix(raw):
    """LibRaw's XYZ -> camera matrix (the Adobe D65 ColorMatrix for the camera), 3 x 3."""
    return np.array(raw.rgb_xyz_matrix[0:3, 0:3], dtype=np.float64)


# ---- White balance from the metadata -------------------------------------------------------------------------
_wb_reader = None

def _close_wb_reader():
    global _wb_reader
    if _wb_reader is not None:
        try:
            _wb_reader.terminate()
        except Exception:
            pass
        _wb_reader = None

def _exiftool_json(args):
    """exiftool's JSON output for args. Starting exiftool takes a good part of a second, so one process is kept
    running for the session. Falls back to a one-off run if pyexiftool is missing or fails."""
    global _wb_reader
    if exiftool is not None:
        try:
            if _wb_reader is None:
                _wb_reader = exiftool.ExifToolHelper(common_args=[], encoding="utf-8")
                atexit.register(_close_wb_reader)
            return _wb_reader.execute_json(*args)
        except Exception as e:
            print("Persistent exiftool failed, running it directly:", e)
            _close_wb_reader()
    proc = subprocess.run(["exiftool", "-j"] + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print("ExifTool error output:\n", proc.stderr)
        return None
    return json.loads(proc.stdout)

def read_raw_wb_tags_direct(filepath: str):
    """Every white balance tag exiftool finds in a RAW file, as {"Group:Tag": value}."""
    abs_path = os.path.abspath(filepath)
    if not os.path.exists(abs_path):
        raise FileNotFoundError(f"Path does not exist: {abs_path}")
    args = [
        "-charset", "filename=utf8", # Handle Windows UTF-8 paths cleanly
        "-charset", "exiftool=utf8",
        "-G1",                       # Include group names (e.g., MakerNotes)
        "-WB*",                      # Match all White Balance tags
        "-NumWBEntries",             # Panasonic indexed WB count
        "-EXIF:AsShotNeutral",
        abs_path
    ]
    try:
        data = _exiftool_json(args)
    except json.JSONDecodeError:
        print("Failed to decode JSON from ExifTool output.")
        return None
    return data[0] if data else None

def extract_panasonic_wb_normalized(metadata_dict: dict) -> dict:
    """Panasonic's indexed WB presets (WBTypeN + WB_RGBLevelsN) as {preset name: [R/G, 1.0, B/G]}."""
    normalized_wb = {}
    type_indices = set()
    for key in metadata_dict:
        match = re.search(r"WBType(\d+)$", key)
        if match:
            type_indices.add(match.group(1))

    for idx in sorted(type_indices, key=int):
        type_key = next((k for k in metadata_dict if k.endswith(f"WBType{idx}")), None)
        desc_val = str(metadata_dict[type_key]).strip() if type_key and metadata_dict[type_key] is not None else ""
        display_name = desc_val if desc_val else f":WBType{idx}"

        levels_key = next(
            (k for k in metadata_dict if k.endswith(f"WB_RGBLevels{idx}") or k.endswith(f"WB_Levels{idx}")),
            None
        )
        if not levels_key:
            continue

        raw_levels = metadata_dict[levels_key]
        if isinstance(raw_levels, str):
            coeffs = [float(x) for x in raw_levels.split()]
        elif isinstance(raw_levels, (list, tuple)):
            coeffs = [float(x) for x in raw_levels]
        else:
            continue

        # Normalize to Green = 1.0
        if len(coeffs) >= 3:
            r, g, b = coeffs[:3]
            if g > 0:
                normalized_wb[display_name] = [round(r / g, 6), 1.0, round(b / g, 6)]

    return normalized_wb

def raw_white_balance(raw, path=None, method="exif", preset="D55", debug=False):
    """Camera white balance multipliers [R, G, B] (G = 1) for a rawpy RAW.

    method "exif": the named preset from the maker notes (read with exiftool from path).
    method "daylight", or an exif preset that isn't there: LibRaw's daylight multipliers."""
    if method == "exif" and path:
        try:
            wb_tags = read_raw_wb_tags_direct(path)
            return np.array(extract_panasonic_wb_normalized(wb_tags)[preset], dtype=np.float64)
        except Exception:
            print("EXIF WB preset '%s' not found, using the RAW daylight WB" % preset)
    daylight = np.array(raw.daylight_whitebalance, dtype=np.float64)[0:3]
    if debug:
        print("RAW WB DAYLIGHT", daylight)
    return daylight / daylight[1]


# =============================================================================================================
# DNG output
# =============================================================================================================
DNG_WHITE_LEVEL = int((2**16) - 1) - 16    #White level written for float input
MIDDLE_GREY     = 0.18                      #Where an average scene should sit, as a fraction of white

def dng_black_level(img, nth=100):
    """A black level measured from the data: the nth smallest value, so a few stray pixels don't set it."""
    flat = np.asarray(img).ravel()
    n    = min(nth, flat.size)
    return float(np.partition(flat, n - 1)[n - 1])

def baseline_exposure(img, black, white=DNG_WHITE_LEVEL, target=MIDDLE_GREY):
    """DNG BaselineExposure in EV: how far the image's average has to move to land on middle grey, so the raw
    converter renders it at a normal brightness without touching the data. Like a camera's averaging meter it
    uses the plain mean of linear values, of the green channel (its white balance multiplier is 1)."""
    chan = img[..., 1] if img.ndim == 3 else img
    v    = (np.asarray(chan[::4, ::4], dtype=np.float64) - black) / max(float(white) - float(black), 1.0)
    mean = float(np.clip(v, 0.0, 1.0).mean())
    if not mean > 1e-6:
        return 0.0
    return float(np.clip(np.log2(target / mean), -4.0, 4.0))


def _set_tag(ifd, tag_id, dtype, count, value):
    """Sets a tag in an IFD list, adding it if it isn't there (dng_lite_wr sorts the tags when writing)."""
    i = dl.get_tag_index(ifd, tag_id)
    entry = [tag_id, dtype, count, value]
    if i < 0:
        ifd.append(entry)
    else:
        ifd[i] = entry

def _remove_tag(ifd, tag_id):
    i = dl.get_tag_index(ifd, tag_id)
    if i >= 0:
        del ifd[i]

def _set_ascii(ifd, tag_id, text):
    text = str(text).encode("ascii", "replace").decode("ascii")
    _set_tag(ifd, tag_id, dl.IFD_ASCII, len(text) + 1, text)

def _to_uint16(img, black_level, white_level, bits=None):
    """(uint16 image, black, white) to write; black and white are arrays (one value, or one per channel).
    uint16 data is written as it is (white defaults to 2**bits - 1, or 65535). Other data is scaled by one factor
    so the highest white_level (default: the image's max) lands on DNG_WHITE_LEVEL, or on 2**bits - 1 when bits
    is given; black and the other channels' whites are scaled with it. A channel is clipped at its own white."""
    black = np.atleast_1d(np.asarray(black_level, dtype=np.float64))
    top   = 2**bits - 1 if bits else 65535
    if img.dtype == np.uint16:
        white = np.atleast_1d(np.asarray(white_level if white_level is not None else top, dtype=np.float64))
        return np.ascontiguousarray(img), black, np.round(white).astype(np.int64)
    data   = np.asarray(img, dtype=np.float32)
    white  = np.atleast_1d(np.asarray(white_level if white_level is not None else np.max(data), dtype=np.float64))
    target = DNG_WHITE_LEVEL if bits in (None, 16) else top
    scale  = target / max(float(white.max()), 1e-12)
    out    = data * np.float32(scale)
    if white.size == 1:
        np.clip(out, 0, top, out=out)
        whites = np.array([target])
    else:
        whites = np.round(white * scale).astype(np.int64)
        for c in range(out.shape[-1]):
            np.clip(out[..., c], 0, whites[c], out=out[..., c])
    return np.ascontiguousarray(out.astype(np.uint16)), black * scale, whites


#Lossless JPEG through the optional imagecodecs package. It's imported the first time compression is asked
#for, so nothing else needs it installed.
_codecs = None          #None: not tried yet; False: unavailable (see _codecs_error)
_codecs_error = ""

def _imagecodecs():
    """The imagecodecs module if it can write lossless JPEG (it needs libjpeg-turbo 3+ inside), else None."""
    global _codecs, _codecs_error
    if _codecs is None:
        try:
            import imagecodecs
            imagecodecs.jpeg8_encode(np.zeros((16, 16), np.uint16), lossless=True, bitspersample=14)
            _codecs = imagecodecs
        except ImportError:
            _codecs, _codecs_error = False, "the imagecodecs package isn't installed (pip install imagecodecs)"
        except Exception as e:
            _codecs, _codecs_error = False, "imagecodecs can't write lossless JPEG (%s)" % e
    return _codecs or None

def ljpeg_available():
    """True if write_dng(..., compression="ljpeg") will compress (the imagecodecs package is usable)."""
    return _imagecodecs() is not None

def _ljpeg_encode(data, bits):
    """One lossless JPEG of data (H x W or H x W x 3 uint16): a JPEG component per channel, no colour conversion."""
    space = "GRAY" if data.ndim == 2 else "RGB"
    return _imagecodecs().jpeg8_encode(np.ascontiguousarray(data), lossless=True, bitspersample=bits,
                                       colorspace=space, outcolorspace=space)

def _ljpeg_tiles(data, bits, tile, threads):
    """Encodes data (H x W or H x W x 3 uint16) as lossless-JPEG tiles, row by row. Edge tiles are padded to the
    full tile size, as DNG requires, by repeating the last row / column."""
    h, w = data.shape[:2]
    tx   = -(-w // tile)
    n    = -(-h // tile) * tx
    if n == 1:
        return [None]           #write_dng writes a single strip instead
    def encode(k):
        y, x = divmod(k, tx)
        t = data[y * tile:(y + 1) * tile, x * tile:(x + 1) * tile]
        if t.shape[:2] != (tile, tile):
            t = np.pad(t, ((0, tile - t.shape[0]), (0, tile - t.shape[1])) + ((0, 0),) * (data.ndim - 2), mode="edge")
        return _ljpeg_encode(t, bits)
    if threads > 1:
        with ThreadPoolExecutor(threads) as pool:
            return list(pool.map(encode, range(n)))
    return [encode(k) for k in range(n)]

def write_dng(path, img, *,
              black_level           = 0,
              white_level           = None,
              color_matrix          = None,
              as_shot_neutral       = None,
              illuminant            = ILLUMINANT_D65,
              color_matrix2         = None,
              illuminant2           = None,
              forward_matrix        = None,
              forward_matrix2       = None,
              baseline_exposure     = 0.0,
              baseline_noise        = None,
              baseline_sharpness    = None,
              linear_response_limit = None,
              orientation           = dl.TIFF_orin_horz,
              unique_camera_model   = None,
              make                  = None,
              model                 = None,
              software              = dl.DNG_LITE_WR_NAME,
              camera_serial         = None,
              extra_tags            = None,
              bits                  = None,
              compression           = None,
              tile_size             = 256,
              threads               = 1):
    """Writes a linear (LinearRaw) DNG.

    img                 H x W (1 channel) or H x W x 3, linear, in the camera's native space. uint16 is written
                        as it is; anything else is scaled so white_level lands on DNG_WHITE_LEVEL (see _to_uint16).
    black_level         one value or one per channel, in the units of img.
    white_level         the value of img that is white: one value, or one per channel (e.g. each channel's own
                        clip level). Default 65535 for uint16, the image max otherwise.
    color_matrix        DNG ColorMatrix1: XYZ -> camera (3 x 3, or 1 x 3 for one channel). See xyz_to_camera_matrix.
                        Default: the data is linear sRGB (3 channels) / MONO_COLOR_MATRIX (1 channel).
    as_shot_neutral     the camera value of a neutral, i.e. 1 / white balance gains (3 channels only). Default 1 1 1.
    illuminant          CalibrationIlluminant1 (ILLUMINANT_*), the light color_matrix was made for.
    color_matrix2, illuminant2, forward_matrix, forward_matrix2
                        optional second calibration and forward matrices (camera -> XYZ D50), as in the DNG spec.
    baseline_exposure   EV the converter should add by default.
    orientation         TIFF Orientation (see orientation_from_degrees): how to turn the pixels to show them.
    unique_camera_model DNG UniqueCameraModel. Default "make model", or dl.DNG_LITE_WR_NAME ("DNG Lite Writer").
    extra_tags          more [tag id, dl.IFD_type, count, value] entries; they replace a tag with the same id.
    bits                bit depth of the data, 8..16. Float input is scaled so white lands on 2**bits - 1
                        (default: DNG_WHITE_LEVEL); for uint16 input it is the default white level and the values
                        must fit in it. Uncompressed files still store 16 bits per sample (BitsPerSample 16);
                        compressed ones store `bits`, which is where e.g. 14 bits saves space.
    compression         None (uncompressed) or "ljpeg": lossless JPEG in tile_size x tile_size tiles (DNG
                        Compression 7). Needs the optional imagecodecs package; if it can't be used the file is
                        written uncompressed and a warning says why (ljpeg_available() checks beforehand).
    tile_size           tile width and height for compression, a multiple of 16.
    threads             threads encoding tiles in parallel."""
    img = np.asarray(img)
    if img.ndim == 3 and img.shape[2] == 1:
        img = img[..., 0]
    if img.ndim not in (2, 3) or (img.ndim == 3 and img.shape[2] != 3):
        raise ValueError("write_dng needs a H x W or H x W x 3 image, got %s" % (img.shape,))
    if bits is not None and not 8 <= int(bits) <= 16:
        raise ValueError("bits must be 8..16, got %s" % bits)
    if compression not in (None, "none", "ljpeg"):
        raise ValueError("compression must be None or 'ljpeg', got %r" % (compression,))
    height, width   = img.shape[:2]
    depth           = 1 if img.ndim == 2 else 3
    data, black, white = _to_uint16(img, black_level, white_level, bits)

    if compression == "ljpeg" and _imagecodecs() is None:
        warnings.warn("write_dng: writing %s uncompressed: %s" % (os.path.basename(str(path)), _codecs_error))
        compression = None
    if compression == "ljpeg":
        if tile_size % 16 or tile_size <= 0:
            raise ValueError("tile_size must be a multiple of 16, got %s" % tile_size)
        if bits is None:        #Just enough bits for the data and the white level
            bits = max(8, int(max(int(white.max()), int(data.max()))).bit_length())
        elif int(data.max()) >= 2**bits:
            raise ValueError("data goes up to %d, which doesn't fit in %d bits" % (data.max(), bits))
        sample_bits = int(bits)
    else:
        sample_bits = 16        #Uncompressed samples are always 16 bit; WhiteLevel says how many are used

    ifd = dl.get_ref_ifd_list()
    if depth == 1:
        _set_tag(ifd, dl.TIFF_BitsPerSample, dl.IFD_SHORT, 1, sample_bits)
    else:
        _set_tag(ifd, dl.TIFF_BitsPerSample, dl.IFD_SHORT, 3, [sample_bits] * 3)
    _set_tag(ifd, dl.TIFF_ImageWidth,       dl.IFD_LONG,  1, width)
    _set_tag(ifd, dl.TIFF_ImageLength,      dl.IFD_LONG,  1, height)
    _set_tag(ifd, dl.TIFF_SamplesPerPixel,  dl.IFD_SHORT, 1, depth)
    _set_tag(ifd, dl.TIFF_RowsPerStrip,     dl.IFD_LONG,  1, height)
    _set_tag(ifd, dl.TIFF_StripByteCounts,  dl.IFD_LONG,  1, width * height * depth * 2)
    _set_tag(ifd, dl.TIFF_Orientation,      dl.IFD_SHORT, 1, int(orientation))

    if unique_camera_model is None:
        unique_camera_model = " ".join(s for s in (make, model) if s) or dl.DNG_LITE_WR_NAME
    _set_ascii(ifd, dl.TIFF_softwareOffset, software)
    _set_ascii(ifd, dl.DNG_UniqueCameraModel, unique_camera_model)
    if make:
        _set_ascii(ifd, dl.TIFF_Make, make)
    if model:
        _set_ascii(ifd, dl.TIFF_Model, model)
    if camera_serial:
        _set_ascii(ifd, dl.DNG_CameraSerialNumber, camera_serial)

    #Levels. BlackLevel may be one value or one per channel (BlackLevelRepeatDim is the default 1 x 1)
    black = np.maximum(np.round(black), 0).astype(np.int64)
    if black.size not in (1, depth):
        raise ValueError("black_level needs 1 or %d values" % depth)
    if black.size == 1 or np.all(black == black[0]):
        _set_tag(ifd, dl.DNG_BlackLevel, dl.IFD_SHORT, 1, int(black[0]))
    else:
        _set_tag(ifd, dl.DNG_BlackLevel, dl.IFD_SHORT, depth, [int(b) for b in black])
    if white.size not in (1, depth):
        raise ValueError("white_level needs 1 or %d values" % depth)
    if white.size == 1 or np.all(white == white[0]):
        _set_tag(ifd, dl.DNG_WhiteLevel, dl.IFD_SHORT, 1, int(white[0]))
    else:
        _set_tag(ifd, dl.DNG_WhiteLevel, dl.IFD_SHORT, depth, [int(w) for w in white])

    #Colour
    if color_matrix is None:
        color_matrix = MONO_COLOR_MATRIX if depth == 1 else xyz_to_camera_matrix(srgb_2_XYZ)
    def matrix_tag(tag_id, m, cols=3):
        m = np.asarray(m, dtype=np.float64).reshape(-1, cols)
        if m.shape[0] != (depth if cols == 3 else 3):
            raise ValueError("matrix for tag %d has the wrong shape %s" % (tag_id, m.shape))
        _set_tag(ifd, tag_id, dl.IFD_SRATIONAL, m.size, m)
    matrix_tag(dl.DNG_ColorMatrix1, color_matrix)
    _set_tag(ifd, dl.DNG_CalibrationIlluminant1, dl.IFD_SHORT, 1, int(illuminant))
    if color_matrix2 is not None:
        matrix_tag(dl.DNG_ColorMatrix2, color_matrix2)
        _set_tag(ifd, dl.DNG_CalibrationIlluminant2, dl.IFD_SHORT, 1, int(illuminant2 if illuminant2 is not None else ILLUMINANT_STD_A))
    if forward_matrix is not None:
        matrix_tag(dl.DNG_ForwardMatrix1, np.asarray(forward_matrix).reshape(3, depth), cols=depth)
    if forward_matrix2 is not None:
        matrix_tag(dl.DNG_ForwardMatrix2, np.asarray(forward_matrix2).reshape(3, depth), cols=depth)
    if depth == 3:
        neutral = np.ones(3) if as_shot_neutral is None else np.asarray(as_shot_neutral, dtype=np.float64).ravel()
        _set_tag(ifd, dl.DNG_AsShotNeutral, dl.IFD_RATIONAL, 3, neutral[:3])
    else:
        _remove_tag(ifd, dl.DNG_AsShotNeutral)  #Only meaningful with more than one colour plane

    _set_tag(ifd, dl.DNG_BaselineExposure, dl.IFD_SRATIONAL, 1, np.array([float(baseline_exposure)]))
    if baseline_noise is not None:
        _set_tag(ifd, dl.DNG_BaselineNoise, dl.IFD_RATIONAL, 1, np.array([float(baseline_noise)]))
    if baseline_sharpness is not None:
        _set_tag(ifd, dl.DNG_BaselineSharpness, dl.IFD_RATIONAL, 1, np.array([float(baseline_sharpness)]))
    if linear_response_limit is not None:
        _set_tag(ifd, dl.DNG_LinearResponseLimit, dl.IFD_RATIONAL, 1, np.array([float(linear_response_limit)]))

    for tag in (extra_tags or []):
        _set_tag(ifd, *tag)

    if compression != "ljpeg":
        dl.img_to_dng(data, ifd, path)
        return path
    chunks = _ljpeg_tiles(data, sample_bits, int(tile_size), max(1, int(threads)))
    for t in (dl.TIFF_StripOffsets, dl.TIFF_StripByteCounts, dl.TIFF_RowsPerStrip):
        _remove_tag(ifd, t)
    _set_tag(ifd, dl.TIFF_Compression,    dl.IFD_SHORT, 1, dl.TIFF_Compression_JPEG)
    n = len(chunks)
    if n == 1:
        #LibRaw reads a single tile as a strip as wide as the image, so a small image is one unpadded strip
        chunks = [_ljpeg_encode(data, sample_bits)]
        _set_tag(ifd, dl.TIFF_StripOffsets,    dl.IFD_LONG, 1, 0)                         #filled in by img_to_dng
        _set_tag(ifd, dl.TIFF_RowsPerStrip,    dl.IFD_LONG, 1, height)
        _set_tag(ifd, dl.TIFF_StripByteCounts, dl.IFD_LONG, 1, len(chunks[0]))
        dl.img_to_dng(None, ifd, path, chunks=chunks)
        return path
    _set_tag(ifd, dl.TIFF_TileWidth,      dl.IFD_LONG,  1, int(tile_size))
    _set_tag(ifd, dl.TIFF_TileLength,     dl.IFD_LONG,  1, int(tile_size))
    _set_tag(ifd, dl.TIFF_TileOffsets,    dl.IFD_LONG,  n, [0] * n)                     #filled in by img_to_dng
    _set_tag(ifd, dl.TIFF_TileByteCounts, dl.IFD_LONG,  n, [len(c) for c in chunks])
    dl.img_to_dng(None, ifd, path, chunks=chunks)
    return path
