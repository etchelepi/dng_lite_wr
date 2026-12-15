"""dng_lite_wr: write DNG files from numpy arrays, through a small C library with no dependencies.

Most programs want dng_lite_wr.raw2dng.write_dng(); this module is the low level writer it uses
(img_to_dng with a list of IFD tags). dng_lite_wr.validate checks DNG files.

Copyright (c) 2024, Evan Tchelepi. BSD 3-Clause License, see LICENSE.
This product includes DNG technology under license by Adobe.
"""
import ctypes
import ctypes.util
import struct
import copy
import numpy as np
import os
import sys
import argparse
from pathlib import Path

#Software and UniqueCameraModel when the caller sets none (the C library's DNG_LITE_WR_NAME)
DNG_LITE_WR_NAME = "DNG Lite Writer"

""" sRGB basic Color Matrix
"""
sRGB_to_XYZ = np.array ([   [0.4124564  ,0.3575761  ,0.1804375],
                            [0.2126729  ,0.7151522  ,0.0721750],
                            [0.0193339  ,0.1191920  ,0.9503041]])


neutral = np.array ([ 1.0  ,1.0  ,1.0])

""" Sample IFD TAG array for basic DNG and required constants
"""
#Tag Values
IFD_BYTE                            = 1
IFD_ASCII                           = 2
IFD_SHORT                           = 3
IFD_LONG                            = 4
IFD_RATIONAL                        = 5
IFD_SRATIONAL                       = 10
TIFF_D65                            = 21
TIFF_D50                            = 23
TIFF_Magic                          = 42
TIFF_Uncompressed                   = 1
TIFF_Compression_JPEG               = 7     #Lossless JPEG (SOF3) for raw data
TIFF_resoultionUnit_dpi             = 2
TIFF_PlanarConfig_Chunky            = 1

TIFF_LinearRaw            		    = 34892

TIFF_orin_horz                      = 1
TIFF_orin_horz_mirror               = 2
TIFF_orin_rot_180                   = 3
TIFF_orin_vert_mirror               = 4
TIFF_orin_horz_mirror_270           = 5
TIFF_orin_rot_90_cw                 = 6
TIFF_orin_horz_mirror_90_cw         = 7
TIFF_orin_rot_270_cw                = 8


#Tag IDS

TIFF_NewSubfileType                 = 254
TIFF_ImageWidth                     = 256  	
TIFF_ImageLength                    = 257  	
TIFF_BitsPerSample                  = 258  	
TIFF_Compression                    = 259  	
TIFF_PhotometricInterpretation      = 262  	
TIFF_StripOffsets                   = 273 
TIFF_Orientation                    = 274
TIFF_SamplesPerPixel                = 277  	
TIFF_RowsPerStrip                   = 278 
TIFF_StripByteCounts                = 279 
TIFF_xResolutionOffset			    = 282 
TIFF_yResolutionOffset			    = 283 
TIFF_PlanarConfiguration		    = 284
TIFF_TileWidth                      = 322
TIFF_TileLength                     = 323
TIFF_TileOffsets                    = 324
TIFF_TileByteCounts                 = 325
TIFF_ResolutionUnit				    = 296	
TIFF_Make                           = 271
TIFF_Model                          = 272
TIFF_softwareOffset				    = 305	
TIFF_DateTime                       = 306
DNG_DNGVersion                      = 50706
DNG_DNGBackwardVersion              = 50707 
DNG_UniqueCameraModel               = 50708 
DNG_BlackLevel                      = 50714
DNG_WhiteLevel                      = 50717 
DNG_ColorMatrix1                    = 50721 
DNG_ColorMatrix2                    = 50722
DNG_CameraCalibration1              = 50723
DNG_CameraCalibration2              = 50724
DNG_AnalogBalance                   = 50727     #(This ID used to be labelled CalibrationIlluminant1, so files got AnalogBalance = 21)
DNG_AsShotNeutral                   = 50728 
DNG_AsShotWhiteXY                   = 50729

DNG_BaselineExposure                = 50730
DNG_BaselineNoise                   = 50731
DNG_BaselineSharpness               = 50732
DNG_LinearResponseLimit             = 50734
DNG_CameraSerialNumber              = 50735
DNG_CalibrationIlluminant1          = 50778
DNG_CalibrationIlluminant2          = 50779
DNG_ForwardMatrix1                  = 50964
DNG_ForwardMatrix2                  = 50965

def swap32(x):
    return (((x << 24) & 0xFF000000) |
            ((x <<  8) & 0x00FF0000) |
            ((x >>  8) & 0x0000FF00) |
            ((x >> 24) & 0x000000FF))
            
def swap16(x):
    return (((x <<  8) & 0xFF00) |
            ((x >>  8) & 0x00FF))   
            
            
REFRENCE_IFD_TAGS = [   [TIFF_NewSubfileType            , IFD_LONG, 		1, 0                        ],
                        [TIFF_ImageWidth                , IFD_LONG, 		1, 0                        ],
                        [TIFF_ImageLength               , IFD_LONG, 		1, 0                        ],
                        [TIFF_BitsPerSample             , IFD_SHORT, 	    3, [16,16,16]               ],
                        [TIFF_Compression               , IFD_SHORT, 	    1, TIFF_Uncompressed        ],
                        [TIFF_PhotometricInterpretation , IFD_SHORT, 	    1, TIFF_LinearRaw           ],
                        [TIFF_StripOffsets              , IFD_LONG, 		1, 1                        ],
                        [TIFF_Orientation               , IFD_SHORT,        1, TIFF_orin_horz           ],
                        [TIFF_SamplesPerPixel           , IFD_SHORT, 	    1, 0                        ],
                        [TIFF_RowsPerStrip              , IFD_LONG, 		1, 0                        ],
                        [TIFF_StripByteCounts           , IFD_LONG, 		1, 0                        ],
                        [TIFF_xResolutionOffset         , IFD_RATIONAL, 	1, np.array ([72])          ],
                        [TIFF_yResolutionOffset         , IFD_RATIONAL, 	1, np.array ([72])          ],
                        [TIFF_PlanarConfiguration       , IFD_SHORT, 	    1, TIFF_PlanarConfig_Chunky ],
                        [TIFF_ResolutionUnit            , IFD_SHORT, 	    1, TIFF_resoultionUnit_dpi  ],
                        [TIFF_softwareOffset            , IFD_ASCII, 	    0, ""                       ],
                        [DNG_DNGVersion                 , IFD_BYTE, 		4, swap32(0x01040000)       ],
                        [DNG_DNGBackwardVersion         , IFD_BYTE, 		4, swap32(0x01010000)       ],
                        [DNG_UniqueCameraModel          , IFD_ASCII, 	    0, ""                       ],
                        [DNG_BlackLevel                 , IFD_SHORT, 	    1, 0                        ],
                        [DNG_WhiteLevel                 , IFD_SHORT, 	    1, (2**16) -1               ],
                        [DNG_ColorMatrix1               , IFD_SRATIONAL,    9, sRGB_to_XYZ              ],
                        [DNG_AsShotNeutral              , IFD_RATIONAL, 	3, neutral                  ],
                        [DNG_BaselineExposure           , IFD_SRATIONAL, 	1, np.array ([1])        ],
                        [DNG_BaselineNoise              , IFD_RATIONAL, 	1, np.array ([1])           ],
                        [DNG_BaselineSharpness          , IFD_RATIONAL, 	1, np.array ([1])           ],
                        [DNG_LinearResponseLimit        , IFD_RATIONAL, 	1, np.array ([0.90])        ],
                        [DNG_CalibrationIlluminant1     , IFD_SHORT, 	    1, TIFF_D65                 ]   ]



""" The C Data Type Defintion Section
"""
# --- 1. Define the ctypes Structure ---
# This class must exactly match the C struct's memory layout.
class IMAGE_DATA(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_uint16),
        ("height", ctypes.c_uint16),
        ("depth", ctypes.c_uint16),
        ("bitdepth", ctypes.c_uint16),
        # A pointer to an array of 16-bit unsigned integers
        ("data", ctypes.POINTER(ctypes.c_uint16)),
    ]

class DATA_BUFFER(ctypes.Structure):
    _fields_ = [
        ("buf_size", ctypes.c_uint32),
        ("data_size", ctypes.c_uint32),
        # A pointer to an array of 8-bit unsigned integers
        ("buffer", ctypes.POINTER(ctypes.c_uint8)),
    ]

# Define C-compatible types for clarity
c_uint16 = ctypes.c_uint16
c_uint32 = ctypes.c_uint32
c_int = ctypes.c_int

# -----------------------------------------------------------
# 1. IFD Helper Structs
# -----------------------------------------------------------



class IFD_HDR(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("num_tags", c_uint16),
    ]

class IFD_TAG(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("tagId",      c_uint16),
        ("dataType",   c_uint16),
        ("dataCount",  c_uint32),
        ("dataOffset", c_uint32),
    ]

class IFD_NEXT_HDR(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("offset", c_uint32),
    ]

# -----------------------------------------------------------
# 2. IFD Block
# -----------------------------------------------------------

class IFD_BLOCK(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("hdr",       IFD_HDR),
        # "IFD_TAG *" translates to a pointer to the structure
        ("ifd_tags",  ctypes.POINTER(IFD_TAG)),
        ("next_hdr",  IFD_NEXT_HDR),
    ]

# -----------------------------------------------------------
# 3. TIFF Data Structures
# -----------------------------------------------------------

class TIFF_IFD_DATA(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("ifd_block", IFD_BLOCK),
        ("data_size", c_uint32),
        # "int *" translates to pointer to c_int
        ("data",      ctypes.POINTER(c_int)), 
    ]

class TIFF_HDR(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("format",     c_uint16),
        ("tiff_magic", c_uint16),
        ("ifd_offset", c_uint32),
    ]

# -----------------------------------------------------------
# 4. DNG Header (The Main Return Type)
# -----------------------------------------------------------

class DNG_HDR(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("hdr",      TIFF_HDR),
        ("ifd_data", TIFF_IFD_DATA),
    ]

class TIFF_RATIONAL(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("numer", c_uint32),
        ("denom", c_uint32),
    ]
    
# --- 2. Load the Shared Library ---
# Determine the library extension based on the operating system
if sys.platform.startswith('win'):
    lib_name = 'dng_lite_wr.dll'
elif sys.platform.startswith('darwin'):
    lib_name = 'dng_lite_wr.dylib'
else: # Linux
    lib_name = 'dng_lite_wr.so'

# The compiled library sits in this package folder (make in csrc/); set DNG_LITE_WR_LIB to the full path of another build.
LIB_ENV_VAR = "DNG_LITE_WR_LIB"
full_lib_path = os.environ.get(LIB_ENV_VAR) or os.path.join(os.path.dirname(os.path.abspath(__file__)), lib_name)
try:
    if not os.path.isfile(full_lib_path):
        raise OSError("%s not found" % full_lib_path)
    dng_lib = ctypes.CDLL(full_lib_path,winmode=0)
except OSError as e:
    # Raise rather than sys.exit(): an importer can catch this, and the program isn't killed
    raise ImportError("dng_lite_wr: could not load %s (%s). Build it (make in csrc/), "
                      "or set %s to its full path." % (lib_name, e, LIB_ENV_VAR)) from e


# --- 3. Set Function Prototypes (Argument and Return types) ---
# This is a crucial step for ctypes to correctly handle types, especially pointers.

# Get a handle to the C standard library to manage the FILE* pointer
# This is platform-dependent
if sys.platform.startswith('win'):
    libc = ctypes.CDLL('msvcrt')
else:
    libc = ctypes.CDLL(ctypes.util.find_library('c'))

# Prototype for fopen: returns a pointer (c_void_p), takes two char pointers
libc.fopen.restype = ctypes.c_void_p
libc.fopen.argtypes = [ctypes.c_char_p, ctypes.c_char_p]

# Prototype for fclose: returns int, takes one pointer
libc.fclose.restype = ctypes.c_int
libc.fclose.argtypes = [ctypes.c_void_p]

# Prototype for our main function
write_dng_hdr_func = dng_lib.write_dng_header
write_dng_hdr_func.argtypes = [
    ctypes.POINTER(DNG_HDR), # First argument is a pointer to our struct
    ctypes.POINTER(DATA_BUFFER)
]
write_dng_hdr_func.restype = None # The function returns void

#Function to get the Basic DNG header
write_dng_img_dat_func = dng_lib.write_img_data
write_dng_img_dat_func.argtypes = [
    ctypes.POINTER(IMAGE_DATA), # First argument is a pointer to our struct
    ctypes.POINTER(DATA_BUFFER)
]
write_dng_img_dat_func.restype = None # The function returns void

#Function to print the Header
print_dng_hdr_func = dng_lib.print_dng_header
print_dng_hdr_func.argtypes = [
    ctypes.POINTER(DNG_HDR) # First argument is a pointer to our struct
]
print_dng_hdr_func.restype = None # The function returns void


def get_ref_ifd_list():
    """A fresh copy of the reference tags for one image. (Handing out the shared list let one image's changes,
    e.g. a 1 channel BitsPerSample, leak into the next image written by the same process.)"""
    return copy.deepcopy(REFRENCE_IFD_TAGS)


def get_tag_index(ifd_list,tag_id):
    index = -1
    
    for i,tag in enumerate(ifd_list):
        if(tag[0] == tag_id):
            index = i
            break
    return index

#We are going to make this easy to read. We could choose the minimal size, but this makes it a nice decimal looking 
def float_array_to_rational(float_arr):
  # print(float_arr)
  lin_arr = float_arr.flatten()

  result_arr = np.zeros(len(lin_arr), dtype=np.uint64)

  for index, f in enumerate(lin_arr):
    num, dem = rational_conv(f)
    rational = ((num & 0xFFFFFFFF) << 32) | (dem & 0xFFFFFFFF)
    result_arr[index] = rational

    # print("%10d %10d %10.8f %10.8f %16x"%(num,dem,(num/dem),f,rational))

  return result_arr


# Converts a pair of 32 bit numbers into a rational 64 bit number
def rational_conv(float_num):
  if float_num >= 0:
    neg = False
    f_num = float(float_num)
  else:
    neg = True
    f_num = float(float_num) * -1

  pow_10 = 1

  for i in range(0, 8):
    if round((f_num * pow_10) % 1, 8) == 0:
      break
    elif f_num * pow_10 * 10 >= 2**31:   #More decimals would overflow the 32 bit numerator
      break
    else:
      pow_10 = pow_10 * 10

  numer = int(round(f_num * pow_10))
  demon = int(pow_10)

  if neg:
    numer = numer * -1
  # print(float_num,numer,demon)

  return numer, demon
  
  
  

# We are going to make this easy to read. We could choose the minimal size, but this makes it a nice decimal looking
def rational_to_string(rational):
    #print("%x"%rational)
    
    num = (int(rational) >> 32) & 0xFFFFFFFF
    dem = int(rational) & 0xFFFFFFFF
    rational_str = "%08x%08x"%(swap32(num),swap32(dem))
    return rational_str

def _ascii_bytes(text):
    """The bytes of an ASCII tag: 7-bit ASCII (other characters become '?') up to any NUL, then the NUL.
    The tag's count is the length of this, so callers never have to count the terminator themselves."""
    if isinstance(text, (bytes, bytearray)):
        b = bytes(text)
    else:
        b = str(text).encode("ascii", "replace")
    return b.split(b"\0")[0] + b"\0"


def _inline_value(dataType, data):
    """A value of 4 bytes or less as the uint32 stored in the tag itself (little endian: the first bytes first).
    A plain number is the value already; a list of BYTE / SHORT values is packed."""
    if isinstance(data, (list, tuple, np.ndarray)):
        fmt = {IFD_BYTE: "B", IFD_SHORT: "H", IFD_LONG: "I"}.get(dataType)
        if fmt is None:
            raise ValueError("IFD type %d: a list value that fits in the tag is not supported" % dataType)
        raw = struct.pack("<%d%s" % (len(data), fmt), *[int(v) for v in data])
        return int.from_bytes(raw.ljust(4, b"\0"), "little")
    return int(data)


def ifd_offset_size(dataType,dataCount,data):
    """How a tag's value is stored: (bytes it takes after the IFD, True if it is stored there, its data).

    A value of 4 bytes or less goes in the tag itself (data is [the uint32 to store], or [] to store the given
    number as it is). A longer value goes after the IFD as a hex string. TIFF wants every value to start on a
    word (even) offset, so a value of odd length gets a zero pad byte: the bytes returned include it, the tag's
    count does not. For ASCII the count is the string's length plus its NUL (see _ascii_bytes), whatever
    dataCount says."""
    if dataType in (IFD_RATIONAL, IFD_SRATIONAL):
        rtn_data = [rational_to_string(f) for f in float_array_to_rational(data)]
        return 8 * dataCount, True, rtn_data                       #8 bytes a value: always even, never inline
    if dataType == IFD_ASCII:
        b = _ascii_bytes(data)
        if len(b) <= 4:
            return len(b), False, [int.from_bytes(b.ljust(4, b"\0"), "little")]
        if len(b) & 1:
            b += b"\0"
        return len(b), True, [b.hex()]
    if dataType == IFD_BYTE:
        if dataCount <= 4:
            return dataCount, False, ([_inline_value(dataType, data)] if isinstance(data, (list, tuple, np.ndarray)) else [])
        b = bytes(bytearray(int(v) & 0xFF for v in data))
        if len(b) & 1:
            b += b"\0"
        return len(b), True, [b.hex()]
    if dataType == IFD_SHORT:
        if dataCount <= 2:
            return 2 * dataCount, False, ([_inline_value(dataType, data)] if isinstance(data, (list, tuple, np.ndarray)) else [])
        return 2 * dataCount, True, ["%04x" % swap16(int(v)) for v in data]   #2 bytes a value: even
    if dataType == IFD_LONG:
        if dataCount <= 1:
            return 4 * dataCount, False, ([_inline_value(dataType, data)] if isinstance(data, (list, tuple, np.ndarray)) else [])
        return 4 * dataCount, True, ["%08x" % swap32(int(v)) for v in data]   #Little endian, like the rest of the file
    raise ValueError("IFD type %d is not supported by dng_lite_wr (BYTE, ASCII, SHORT, LONG, RATIONAL, SRATIONAL)"
                     % dataType)


def dng_wb_corr(wb):
    return 1/wb

def _header_size(ifd_tag_list):
    """Bytes img_to_dng writes before the image data: TIFF header, IFD, and the tag values stored at offsets."""
    extra = 0
    for t in ifd_tag_list:
        off_bytes, offset, _ = ifd_offset_size(t[1], t[2], t[3])
        if offset:
            extra += off_bytes
    return (ctypes.sizeof(TIFF_HDR) + ctypes.sizeof(IFD_HDR) + len(ifd_tag_list) * ctypes.sizeof(IFD_TAG)
            + ctypes.sizeof(IFD_NEXT_HDR) + extra)

def _place_chunks(ifd_tag_list, chunks):
    """Fills in StripOffsets / TileOffsets (in place) for chunks written after the header, each on an even offset."""
    tile = get_tag_index(ifd_tag_list, TIFF_TileOffsets)
    i    = tile if tile >= 0 else get_tag_index(ifd_tag_list, TIFF_StripOffsets)
    if i < 0:
        raise ValueError("chunks need a StripOffsets or TileOffsets tag")
    n = len(chunks)
    if ifd_tag_list[i][2] != n:
        raise ValueError("%d chunks but the offsets tag has count %d" % (n, ifd_tag_list[i][2]))
    #The offset values don't change the header size, only the count does
    pos, offsets = _header_size(ifd_tag_list), []
    for c in chunks:
        pos += pos & 1
        offsets.append(pos)
        pos += len(c)
    if pos >= 2**32:
        raise ValueError("DNG would be over 4 GB")
    ifd_tag_list[i] = [ifd_tag_list[i][0], IFD_LONG, n, offsets[0] if n == 1 else offsets]

def img_to_dng(img,ifd_tag_list,output_filename = "output_image2.dng", chunks = None):
    """Writes a DNG: the header built from ifd_tag_list, then the image data.

    img     contiguous uint16 H x W (x C) array, written uncompressed as one strip at StripOffsets.
    chunks  instead of img: image data that is already encoded (e.g. compressed strips or tiles), a list of bytes
            written after the header in order, each starting on an even offset. StripOffsets or TileOffsets is
            filled in here. The caller sets Compression and StripByteCounts / TileByteCounts (the real lengths)."""
    #TIFF readers expect the tags in ascending ID order. (Copies of the entries, so the caller's list is untouched.)
    ifd_tag_list = sorted((list(t) for t in ifd_tag_list), key=lambda t: t[0])
    for t in ifd_tag_list:
        if t[1] == IFD_ASCII:                       #The count is the string's length plus its NUL
            t[2] = len(_ascii_bytes(t[3]))
    if chunks is not None:
        _place_chunks(ifd_tag_list, chunks)
    #The First Step is to Build a DNG Header
    IMG_DNG_HDR = DNG_HDR()
    
    IMG_DNG_HDR.hdr.format     = 0x4949;    #"II" (4949)
    IMG_DNG_HDR.hdr.tiff_magic = TIFF_Magic # Must be 42
    IMG_DNG_HDR.hdr.ifd_offset = 8          #sizeof(TIFF_HDR);
    
    NUM_TAGS = len(ifd_tag_list)
    
    IMG_DNG_HDR.ifd_data.ifd_block.hdr.num_tags = NUM_TAGS
    
    # Define an Array Type for 20 IFD_TAGs - In ctypes, you create an array type by multiplying the class by a number.
    TagArray20 = IFD_TAG * NUM_TAGS
    tag_array = TagArray20()
    
    base_hdr_size           = ctypes.sizeof(TIFF_HDR) + (ctypes.sizeof(IFD_HDR) + (IMG_DNG_HDR.ifd_data.ifd_block.hdr.num_tags * ctypes.sizeof(IFD_TAG)) + ctypes.sizeof(IFD_NEXT_HDR))
    hdr_data_ptr            = base_hdr_size
    offset_hdr_bytes        = 0
    offset_hdr_bytes_data   = "" #This needs to be an array of HEX value
    strip_offs_index        = -1
    # Fill the array with some data to verify it works
    for i in range(NUM_TAGS):
        tag_array[i].tagId          = ifd_tag_list[i][0]      # Example Tag ID
        tag_array[i].dataType       = ifd_tag_list[i][1]
        tag_array[i].dataCount      = ifd_tag_list[i][2]
        
        if(tag_array[i].tagId == TIFF_StripOffsets):
            strip_offs_index = i

        off_bytes,offset,rtn_data = ifd_offset_size(ifd_tag_list[i][1],ifd_tag_list[i][2],ifd_tag_list[i][3])
        
        if(offset):
            tag_array[i].dataOffset = hdr_data_ptr
            hdr_data_ptr        = hdr_data_ptr + off_bytes
            offset_hdr_bytes    = offset_hdr_bytes + off_bytes
            for r in rtn_data:
                offset_hdr_bytes_data = offset_hdr_bytes_data + r
        else:
            tag_array[i].dataOffset = rtn_data[0] if rtn_data else ifd_tag_list[i][3]   #rtn_data: an inline value packed for the tag
    
    hdr_size     = base_hdr_size + offset_hdr_bytes
    #Update Strip Offset (pre-encoded chunks already have theirs):
    if(strip_offs_index > 0 and chunks is None):
        tag_array[strip_offs_index].dataOffset = hdr_size
    
    #print(bytes.fromhex(offset_hdr_bytes_data), len(bytes.fromhex(offset_hdr_bytes_data)))
    #print(offset_hdr_bytes_data,len(offset_hdr_bytes_data)/2)
    # Assign the array to the pointer field
    # CRITICAL STEP: You cannot simply say block.ifd_tags = tag_array.
    # You must cast the array to a POINTER of the specific type.
    IMG_DNG_HDR.ifd_data.ifd_block.ifd_tags = ctypes.cast(tag_array, ctypes.POINTER(IFD_TAG))
    
    #print("Addtional Header Bytes: ", offset_hdr_bytes)
    
    
    hdr_size = base_hdr_size + offset_hdr_bytes
  
    #print("HDR size: %d \tTIFF HDR: %d \tIFT HDR: %d \tIFD Block Size: %d \tIFD Next Header %d"%(hdr_size,ctypes.sizeof(TIFF_HDR),ctypes.sizeof(IFD_HDR),(IMG_DNG_HDR.ifd_data.ifd_block.hdr.num_tags * ctypes.sizeof(IFD_TAG)),ctypes.sizeof(IFD_NEXT_HDR)))
    #print(ctypes.sizeof(TIFF_HDR),ctypes.sizeof(IFD_HDR) , (IMG_DNG_HDR.ifd_data.ifd_block.hdr.num_tags * ctypes.sizeof(IFD_TAG)) , ctypes.sizeof(IFD_NEXT_HDR))
    
    
    # --- Verification ---
    #print(f"Block Tag Count: {IMG_DNG_HDR.ifd_data.ifd_block.hdr.num_tags}")
    #print(f"Pointer Address: {hex(ctypes.addressof(IMG_DNG_HDR.ifd_data.ifd_block.ifd_tags.contents))}")
    
    #Setup a memory Block to copy
    # 2. Convert the bytearray of extra data into a ctypes buffer and attach it
    if len(offset_hdr_bytes_data) > 0:
        # Create a raw C-style array from the bytearray
        extra_data_bytes = bytearray(bytes.fromhex(offset_hdr_bytes_data))
        
        extra_data_type = ctypes.c_uint8 * len(extra_data_bytes)
        extra_data_buffer = extra_data_type.from_buffer(extra_data_bytes)
        
        # Update data_size and point the struct to this buffer
        IMG_DNG_HDR.ifd_data.data_size = len(extra_data_bytes)
        # We cast to POINTER(c_int) because that's how you defined TIFF_IFD_DATA.data
        IMG_DNG_HDR.ifd_data.data = ctypes.cast(extra_data_buffer, ctypes.POINTER(c_int))
    else:
        IMG_DNG_HDR.ifd_data.data_size = 0
        IMG_DNG_HDR.ifd_data.data = None
    
    
    
    if chunks is not None:
        #Only the header goes through the C library; the chunks are written straight to the file
        raw_buffer = (ctypes.c_uint8 * hdr_size)()
        output_buffer = DATA_BUFFER()
        output_buffer.buf_size = hdr_size
        output_buffer.data_size = 0
        output_buffer.buffer = ctypes.cast(raw_buffer, ctypes.POINTER(ctypes.c_uint8))
        write_dng_hdr_func(ctypes.byref(IMG_DNG_HDR),ctypes.byref(output_buffer))
        if output_buffer.data_size != hdr_size:
            raise RuntimeError("DNG header is %d bytes, expected %d" % (output_buffer.data_size, hdr_size))
        with open(output_filename, "wb") as f:
            f.write(memoryview(raw_buffer).cast('B')[:hdr_size])
            pos = hdr_size
            for c in chunks:
                if pos & 1:
                    f.write(b"\0"); pos += 1
                f.write(c); pos += len(c)
        return

    #Setup the Buffer to store the Data:
    img_struct              = IMAGE_DATA()

    # Fill the struct's fields
    img_struct.height       = img.shape[0]
    img_struct.width        = img.shape[1]
    if(len(img.shape)> 2):
        img_struct.depth    = img.shape[2]
    else:
        img_struct.depth    = 1
    img_struct.bitdepth     = 16 # Corresponds to uint16
    img_struct.data         = img.ctypes.data_as(ctypes.POINTER(ctypes.c_uint16))
    
    buffer_size                 = hdr_size + int((img_struct.height * img_struct.width * img_struct.depth * img_struct.bitdepth/8))
    raw_buffer = (ctypes.c_uint8 * buffer_size)()
    output_buffer = DATA_BUFFER()
    output_buffer.buf_size = buffer_size
    output_buffer.data_size = 0
    output_buffer.buffer = ctypes.cast(raw_buffer, ctypes.POINTER(ctypes.c_uint8))
    
    #print(output_buffer.buf_size)
    
    
    #print("Print the Header INFO")
    #print_dng_hdr_func(ctypes.byref(IMG_DNG_HDR))
    #print("Write the Header")
    write_dng_hdr_func(ctypes.byref(IMG_DNG_HDR),ctypes.byref(output_buffer))
    #print("Write the Image Data")
    write_dng_img_dat_func(ctypes.byref(img_struct), ctypes.byref(output_buffer))
    #print(output_buffer.data_size)
    
    #print("Writing to a file")
    # Assume output_buffer is the DATA_BUFFER instance after the DLL call
    

    # 1. Open the file in 'wb' (write binary) mode
    with open(output_filename, "wb") as f:
        # 2. Wrap the ctypes buffer in a memoryview and slice it
        # This points to the memory; it does NOT copy it.
        mv = memoryview(raw_buffer).cast('B')[:output_buffer.data_size]
        
        # 3. Write directly from C memory to disk
        f.write(mv)
    
    
    # with open(output_filename, "wb") as f:
        # # 2. Slice the raw_buffer to the actual data size and write
        # # Using bytes() converts the ctypes array slice into a standard Python bytes object
        # f.write(bytes(raw_buffer[:output_buffer.data_size]))
    


def test_img():
    import cv2      #Only this test needs OpenCV, to show the image
    img_height, img_width, img_depth = 1024, 1024 , 3
    img = np.zeros((img_height,img_width,img_depth), dtype=np.uint16, order='C')
    
    
    for y in range (0,img_height):
        for x in range (0,img_width):
            img[x,y,0] = int(x / (img_width - 1) * 65535)
            img[x,y,1] = int(y / (img_height - 1) * 65535)
            img[x,y,2] = 16384
            
    cv2.imshow("test_img",img)
    cv2.waitKey(0)
    return img

# --- 4. Prepare Data and Call the Function ---
def main():

    """ MAIN
    """
    parser = argparse.ArgumentParser()
    
    parser.add_argument('--output','-o',type=str,default="output.dng", help='OutputFilename')
    args = vars(parser.parse_args())
    
    # Define the output file path
    output_filename = Path(args["output"]).stem + ".dng"
    
    
    # Create a sample NumPy array. The dtype must match the C pointer type (uint16_t).
    #img_height, img_width, img_depth = 1024, 1024 , 3
    # Create a simple horizontal gradient image
    #numpy_array = np.arange(img_height * img_width, dtype=np.uint16).reshape(img_height, img_width)
    #img = np.zeros((img_height,img_width,img_depth), dtype=np.uint16, order='C')
    #img = img + 255
    
    img = test_img()
    # Python file objects are NOT the same as C FILE*. We must use libc's fopen.
    # The 'wb' mode means "write binary". We must encode strings to bytes for C.
    #file_pointer = libc.fopen(output_filename.encode('utf-8'), b'wb')
    
    #if not file_pointer:
    #    print(f"Failed to open file '{output_filename}' using C fopen.")
    #    return

    #print(f"Python: Opened '{output_filename}' with C fopen. Got FILE pointer: {file_pointer}")


    #Populate Our Refrence Data
    height,width,depth = img.shape
    bitdepth           = 16
    
    #print()
    
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_ImageWidth)][3]           = width
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_ImageLength)][3]          = height
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_SamplesPerPixel)][3]      = depth   
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_RowsPerStrip)][3]         = height   
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_StripByteCounts)][3]      =  width * height * depth * int(bitdepth / 8) #imageStripByteCount   
        
    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,TIFF_softwareOffset)][3]       = DNG_LITE_WR_NAME   #img_to_dng sets the count

    REFRENCE_IFD_TAGS[get_tag_index(REFRENCE_IFD_TAGS,DNG_UniqueCameraModel)][3]     = DNG_LITE_WR_NAME

    img_to_dng(img,REFRENCE_IFD_TAGS,output_filename)


if __name__ == "__main__":
    main()
