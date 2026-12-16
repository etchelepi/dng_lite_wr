# dng_lite_wr: a small DNG writer

dng_lite_wr writes DNG (Adobe Digital Negative) files from numpy arrays. The writer is a small
C library in plain C with no dependencies, plus a Python interface that needs only numpy.

Most DNG writers need Adobe's DNG SDK, or large libraries that have to be installed or built
first. dng_lite_wr is a few hundred lines of C that you can build anywhere, or use from Python
with `pip install`.

It writes **linear DNGs** (LinearRaw: demosaiced image data plus colour calibration), which raw
converters such as Lightroom / Camera Raw, Capture One, darktable and RawTherapee open as raw
files. It only writes DNGs; it does not read them.

```python
import numpy as np
from dng_lite_wr import raw2dng as r2d

img = np.random.default_rng(0).random((480, 640, 3), dtype=np.float32)   # linear sRGB, 0..1
r2d.write_dng("out.dng", img, white_level=1.0)
```

## Features

- 3 channel (colour) or 1 channel (monochrome) images, as uint16 or float.
- The colour data raw converters use: ColorMatrix1/2, CalibrationIlluminant1/2, ForwardMatrix1/2,
  AsShotNeutral (white balance), BlackLevel and WhiteLevel (one value or one per channel),
  BaselineExposure, Orientation, Make / Model / UniqueCameraModel.
- Optional lossless JPEG compression in tiles (DNG compression 7), about half the size of an
  uncompressed file. It needs the optional `imagecodecs` package.
- Any other tag can be added with `extra_tags`.
- `dng-validate`, a checker for the problems that stop DNGs opening in third-party raw converters.

## Install

```
pip install git+https://github.com/etchelepi/dng_lite_wr
```

- **Windows (64-bit):** the package includes a prebuilt `dng_lite_wr.dll`, so no compiler is needed.
- **Linux:** pip compiles the library during the install, so a C compiler is needed
  (for example `sudo apt install gcc`).
- **macOS:** pip compiles the library during the install, so Apple's command line tools are
  needed (`xcode-select --install`). It is built and tested on Apple Silicon by GitHub Actions.

Optional extras:

| Extra | Adds | For |
|---|---|---|
| `[raw]` | rawpy, PyExifTool, imagecodecs | reading camera RAW files, and lossless JPEG compression |
| `[examples]` | rawpy, opencv-python | `examples/bw2dng.py` |

For example: `pip install "dng_lite_wr[raw] @ git+https://github.com/etchelepi/dng_lite_wr"`.

Wheels for Windows, Linux and macOS (Apple Silicon and Intel) are attached to each
[GitHub release](https://github.com/etchelepi/dng_lite_wr/releases); install one with
`pip install <wheel URL>`, which needs no compiler.

## Writing DNGs: `dng_lite_wr.raw2dng.write_dng`

```python
from dng_lite_wr import raw2dng as r2d

r2d.write_dng(path, img,
              black_level     = 0,                 # one value or one per channel
              white_level     = None,              # the value that is white (default 65535 for uint16)
              color_matrix    = None,              # XYZ -> camera, 3 x 3 (default: img is linear sRGB)
              as_shot_neutral = None,              # 1 / white balance gains
              illuminant      = r2d.ILLUMINANT_D65,
              orientation     = 1,                 # see r2d.orientation_from_degrees()
              make = None, model = None,
              compression     = None)              # or "ljpeg"
```

`img` must be linear, in the camera's own colour space, with `color_matrix` describing that
space. `r2d.xyz_to_camera_matrix(camera_to_xyz)` builds the matrix from a camera → XYZ matrix,
normalized the way the DNG specification expects. The docstring of `write_dng` lists every
argument.

The Software and UniqueCameraModel tags default to `"DNG Lite Writer"`; pass `software=` and
`make=` / `model=` (or `unique_camera_model=`) to change them. Raw converters use
UniqueCameraModel to pick a camera profile.

### From a camera RAW file

With the `[raw]` extra, `raw2dng` also reads camera RAW files through rawpy (LibRaw):

```python
import rawpy
from dng_lite_wr import raw2dng as r2d

with rawpy.imread("photo.RW2") as raw:
    img = r2d.decode_raw(raw)                            # linear camera RGB, uint16
    wb  = r2d.raw_white_balance(raw, method="daylight")  # [R, G, B] gains, G = 1
    r2d.write_dng("photo.dng", img,
                  white_level     = int(img.max()),
                  color_matrix    = r2d.raw_color_matrix(raw),
                  as_shot_neutral = 1.0 / wb,
                  compression     = "ljpeg", threads=4)
```

### Low level

`dng_lite_wr.img_to_dng(img, ifd_tag_list, filename)` writes an image with a list of
`[tag id, type, count, value]` IFD entries; `dng_lite_wr.get_ref_ifd_list()` returns a working
starting list. `write_dng` is built on these.

## Checking DNGs: `dng-validate`

```
dng-validate FILE.dng [FILE.dng ...]
dng-validate --mono FILE.dng           # also require a monochrome (1 plane) DNG
python -m dng_lite_wr.validate FILE.dng
```

It reads the file's TIFF / DNG structure itself and checks:
- the structure, including word-aligned values and NUL-terminated strings;
- the required tags, and that each tag has a type Adobe's DNG SDK accepts;
- the image geometry, and the colour and level tags;
- the crop.

If `exiftool` is on the PATH, its `-validate` result is added as a second opinion. The exit code
is 0 when every file passes and 1 otherwise, so it can be used in scripts and CI. It checks any
DNG, not only ones written by dng_lite_wr.

## The C library

The library is in `csrc/`: `dng_lite_wr.c`, `dng_lite_wr.h` and the tag definitions in
`dng_tags.h`. `write_linear_dng()` writes a complete 16-bit linear DNG from an RGB image, and
`write_dng_header()` / `write_img_data()` build one from your own tag list. The library writes
into a memory buffer and does no file I/O.

```
cd csrc
make             # Windows DLL with MinGW-w64 (x86_64-w64-mingw32-gcc)
make linux       # Linux shared library with gcc
make test        # C test program (make linux_test on Linux); it writes two DNGs and checks them
make DEBUG=1     # either library, with debug info and a hex dump from write_linear_dng
```

## Tests

```
pip install pytest
cd tests
pytest
```

`test_dng_layout.py` writes DNGs with strings and arrays of every awkward length and reads them
back, to check that the offsets and padding are correct. `test_tag_ids.py` checks the tag numbers
in the C header and the Python module against each other, and against ExifTool's tag table when
`exiftool` is on the PATH.

## DNG technology notice

This product includes DNG technology under license by Adobe.

dng_lite_wr is written from the published DNG specification and uses no Adobe code. Adobe
licenses the DNG specification royalty free for reading and writing DNG files; see
[Adobe's DNG page](https://helpx.adobe.com/camera-raw/desktop/dng-and-file-formats/digital-negative.html). Adobe and DNG are
trademarks of Adobe; this project is not affiliated with or endorsed by Adobe.

## License

BSD 3-Clause. See [LICENSE](LICENSE).
