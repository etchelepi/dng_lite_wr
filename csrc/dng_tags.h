#ifndef DNG_TAGS_H_
#define DNG_TAGS_H_

/**
 * @file dng_tags.h
 * @brief Defines constants for Adobe DNG (Digital Negative) TIFF tags.
 *
 * The tags are grouped by the DNG specification version in which they were introduced.
 * The values are the decimal integer tag IDs.
 *
 * This file is based on the Adobe DNG Specification, Version 1.7.1 (September 2023).
 * DNG tags are in the private tag ranges assigned to Adobe (50706 and up, 51000s and 52500s).
 * Tag IDs were checked against ExifTool 13.01's tag table (tests/test_tag_ids.py repeats the check).
 */



/* ==================================================================================== */
/* == TIFF Specific Tags Required by DNG Specs                                       == */
/* ==================================================================================== */
#define IFD_BYTE 1
#define IFD_ASCII 2
#define IFD_SHORT 3
#define IFD_LONG 4
#define IFD_RATIONAL 5
#define IFD_SBYTE 6
#define IFD_UNDEFINED 7
#define IFD_SSHORT 8
#define IFD_SLONG 9
#define IFD_SRATIONAL 10
#define IFD_FLOAT 11
#define IFD_DOUBLE 12

/*Light source values (EXIF LightSource) for the CalibrationIlluminant tags*/
#define TIFF_D55 20
#define TIFF_D65 21
#define TIFF_D75 22
#define TIFF_D50 23


#define TIFF_Magic 42

#define TIFF_Uncompressed 1

#define TIFF_resoultionUnit_dpi 2  				/*Dots Per Inch*/
#define TIFF_resoultionUnit_dpcm 3				/*Dots Per CM*/

#define TIFF_PlanarConfig_Chunky 1				/*the data is stored as RGBRGBRGB*/
#define TIFF_PlanarConfig_Planar 2				/*For example, RGB data is stored with the Red components in one component plane, the Green in another, and the Blue in another*/

// --- A. Required in ALL DNG Files ---
#define TIFF_ImageWidth                 256  	/* The width of the image in pixels. */
#define TIFF_ImageLength                257  	/* The height of the image in pixels. */
#define TIFF_BitsPerSample              258  	/* The number of bits per sample. */
#define TIFF_Compression                259  	/* The compression method. Must be present. (e.g., 1 for None, 7 for JPEG, 52546 for JPEG XL). */
#define TIFF_PhotometricInterpretation  262  	/* The color space of the image data. (e.g., 32803 for CFA, 34892 for LinearRaw). */
#define TIFF_SamplesPerPixel            277  	/* The number of components per pixel. Required if not 1. */

#define TIFF_LinearRaw            		34892  	/* The number of components per pixel. Required if not 1. */
#define TIFF_ColorFilterArray           32803  	/* The number of components per pixel. Required if not 1. */

// --- B. Required Data Layout Tags (Must use either Strips or Tiles) ---
/* A DNG file must describe its image data layout using one of the following two methods. */
// B.1 For Strips:
#define TIFF_StripOffsets               273  	/* For each strip, the byte offset of that strip. */
#define TIFF_RowsPerStrip               278  	/* The number of rows per strip. */
#define TIFF_StripByteCounts            279  	/* For each strip, the number of bytes in that strip after compression. */

#define TIFF_xResolutionOffset			282 	/* */
#define TIFF_yResolutionOffset			283 	/* */

#define TIFF_PlanarConfiguration		284		/* */
#define TIFF_ResolutionUnit				296		/* */

#define TIFF_softwareOffset				305		/* */

// B.2 For Tiles:
#define TIFF_TileWidth                  322  	/* The width of each tile in pixels. */
#define TIFF_TileLength                 323  	/* The height of each tile in pixels. */
#define TIFF_TileOffsets                324  	/* For each tile, the byte offset of that tile. */
#define TIFF_TileByteCounts             325  	/* For each tile, the number of bytes in that tile after compression. */


// --- C. Required for Raw DNG files (PhotometricInterpretation = 32803, CFA) ---
/* These tags are mandatory if the DNG stores raw, mosaiced sensor data. */
#define TIFF_CFARepeatPatternDim        33421	/* The dimensions of the repeating Color Filter Array (CFA) pattern. */
#define TIFF_CFAPattern                 33422	/* The layout of colors in the CFA pattern. */


/* ========================================================================== */
/* == DNG Version 1.0.0.0 (September 2004)                                 == */
/* ========================================================================== */

#define DNG_DNGVersion                 50706 /* The DNG specification version. */
#define DNG_DNGBackwardVersion         50707 /* The minimum DNG version required to read the file. */
#define DNG_UniqueCameraModel          50708 /* A unique, non-localized name for the camera model. */
#define DNG_LocalizedCameraModel       50709 /* A localized (translated) camera model name. */
#define DNG_CFAPlaneColor              50710 /* Defines the color of each CFA plane. */
#define DNG_CFALayout                  50711 /* Describes the spatial layout of the CFA. */
#define DNG_LinearizationTable         50712 /* A lookup table to linearize sensor data. */
#define DNG_BlackLevelRepeatDim        50713 /* Dimensions of the repeating pattern for BlackLevel. */
#define DNG_BlackLevel                 50714 /* The zero light (black) encoding level for the sensor. */
#define DNG_BlackLevelDeltaH           50715 /* Horizontal differences in black level. */
#define DNG_BlackLevelDeltaV           50716 /* Vertical differences in black level. */
#define DNG_WhiteLevel                 50717 /* The fully saturated (white) encoding level for the sensor. */
#define DNG_DefaultScale               50718 /* Default scaling factors for each color channel. */
#define DNG_DefaultCropOrigin          50719 /* The top-left corner of the default crop rectangle. */
#define DNG_DefaultCropSize            50720 /* The size of the default crop rectangle. */
#define DNG_ColorMatrix1               50721 /* Color transformation matrix from camera space to CIE XYZ (Illuminant 1). */
#define DNG_ColorMatrix2               50722 /* Color transformation matrix from camera space to CIE XYZ (Illuminant 2). */
#define DNG_CameraCalibration1         50723 /* Calibration matrix to modify ColorMatrix1. */
#define DNG_CameraCalibration2         50724 /* Calibration matrix to modify ColorMatrix2. */
#define DNG_ReductionMatrix1           50725 /* Dimensionality reduction matrix for color space (Illuminant 1). */
#define DNG_ReductionMatrix2           50726 /* Dimensionality reduction matrix for color space (Illuminant 2). */
#define DNG_AnalogBalance              50727 /* Gain applied to each channel by the camera hardware before the data was stored. */
#define DNG_CalibrationIlluminant1     50778 /* Light source definition for *Matrix1 tags. */
#define DNG_CalibrationIlluminant2     50779 /* Light source definition for *Matrix2 tags. */
#define DNG_AsShotNeutral              50728 /* White balance neutral color in native camera space (Legacy). Use this ID for v1.0 files. */
#define DNG_AsShotWhiteXY              50729 /* White balance neutral color in XY coordinates. */
#define DNG_BaselineExposure           50730 /* Recommended exposure adjustment in EV units. */
#define DNG_BaselineNoise              50731 /* Relative noise level of the sensor. */
#define DNG_BaselineSharpness          50732 /* Recommended amount of sharpening. */
#define DNG_BayerGreenSplit            50733 /* Specifies how to handle the two green channels in a Bayer CFA. */
#define DNG_LinearResponseLimit        50734 /* The point at which the sensor response is no longer linear. */
#define DNG_CameraSerialNumber         50735 /* The serial number of the camera body. */
#define DNG_LensInfo                   50736 /* Information about the lens used. */
#define DNG_ChromaBlurRadius           50737 /* Radius for chroma blur to reduce color aliasing. */
#define DNG_AntiAliasStrength          50738 /* Strength of the camera's anti-aliasing filter. */
#define DNG_ShadowScale                50739 /* Used to adjust shadow tone rendition. */
#define DNG_DNGPrivateData             50740 /* Private data block for use by Adobe software. */
#define DNG_MakerNoteSafety            50741 /* Indicates if the MakerNote data is safe to copy. */

/* ========================================================================== */
/* == DNG Version 1.1.0.0 (February 2005)                                  == */
/* ========================================================================== */

#define DNG_RawDataUniqueID            50781 /* A unique identifier for the raw image data. */
#define DNG_OriginalRawFileName        50827 /* The filename of the original raw file if converted to DNG. */
#define DNG_OriginalRawFileData        50828 /* The complete, byte-for-byte original raw file. */
#define DNG_ActiveArea                 50829 /* The rectangle of active (non-masked) pixels. */
#define DNG_MaskedAreas                50830 /* A list of rectangles defining masked (optically black) pixel areas. */
#define DNG_AsShotICCProfile           50831 /* An ICC profile describing the camera's color space. */
#define DNG_AsShotPreProfileMatrix     50832 /* A matrix to be applied before the AsShotICCProfile. */
#define DNG_CurrentICCProfile          50833 /* An ICC profile for the processed image data in the file. */
#define DNG_CurrentPreProfileMatrix    50834 /* A matrix to be applied before the CurrentICCProfile. */
#define DNG_ColorimetricReference      50879 /* Specifies the colorimetric reference for the image (scene-referred or output-referred). */

/* ========================================================================== */
/* == DNG Version 1.2.0.0 (May 2008)                                       == */
/* ========================================================================== */

#define DNG_OpcodeList1                51008 /* List of processing instructions for the main image data. */
#define DNG_OpcodeList2                51009 /* List of processing instructions for a reduced-resolution version. */
#define DNG_OpcodeList3                51022 /* List of processing instructions for a proxy version (e.g., JPEG preview). */
#define DNG_NoiseProfile               51041 /* A model of the sensor's noise characteristics at different ISOs. */

/* ========================================================================== */
/* == DNG Version 1.3.0.0 (June 2009)                                      == */
/* ========================================================================== */

#define DNG_DefaultUserCrop            51125 /* The crop rectangle suggested by the user in-camera. */
#define DNG_DefaultBlackRender         51110 /* Specifies how to render the black areas of the image. */
#define DNG_BaselineExposureOffset     51109 /* An exposure offset applied at a specific ISO. */
#define DNG_ProfileLookTableDims       50981 /* The dimensions of the ProfileLookTableData. */
#define DNG_ProfileLookTableData       50982 /* A lookup table for applying a creative "look". */

/* ========================================================================== */
/* == DNG Version 1.4.0.0 (2012)                                           == */
/* ========================================================================== */

#define DNG_NoiseReductionApplied      50935 /* The amount of noise reduction already applied to the image data. */
#define DNG_ProfileName                50936 /* The name of the camera profile. */
#define DNG_ProfileHueSatMapDims       50937 /* Dimensions of the hue/saturation/value mapping table. */
#define DNG_ProfileHueSatMapData1      50938 /* The hue/saturation/value mapping table for Illuminant 1. */
#define DNG_ProfileHueSatMapData2      50939 /* The hue/saturation/value mapping table for Illuminant 2. */
#define DNG_ProfileToneCurve           50940 /* A tone curve to be applied as part of the camera profile. */
#define DNG_ProfileEmbedPolicy         50941 /* Rules for embedding this profile in exported images. */
#define DNG_ProfileCopyright           50942 /* Copyright information for the camera profile. */
#define DNG_ForwardMatrix1             50964 /* Transformation matrix for an alternate color space (Illuminant 1). */
#define DNG_ForwardMatrix2             50965 /* Transformation matrix for an alternate color space (Illuminant 2). */
#define DNG_PreviewApplicationName     50966 /* The name of the application that created the preview. */
#define DNG_PreviewApplicationVersion  50967 /* The version of the application that created the preview. */
#define DNG_PreviewSettingsName        50968 /* The name of the settings used to create the preview. */
#define DNG_PreviewSettingsDigest      50969 /* A digest of the settings used for the preview. */
#define DNG_PreviewColorSpace          50970 /* The color space of the preview image. */
#define DNG_OriginalDefaultFinalSize   51089 /* The default final dimensions of the original image data. */
#define DNG_OriginalBestQualityFinalSize 51090 /* The best quality final dimensions of the original image data. */
#define DNG_OriginalDefaultCropSize    51091 /* The default crop size of the original image data. */
#define DNG_NewRawImageDigest          51111 /* A digest of the processed raw image data after stage 1 opcodes. */
#define DNG_RawToPreviewGain           51112 /* The gain applied to convert raw data to preview data. */

/* ========================================================================== */
/* == DNG Version 1.5.0.0 (May 2017)                                       == */
/* ========================================================================== */

#define DNG_DepthFormat                51177 /* Data format of the depth map. */
#define DNG_DepthNear                  51178 /* The distance corresponding to the minimum depth value. */
#define DNG_DepthFar                   51179 /* The distance corresponding to the maximum depth value. */
#define DNG_DepthUnits                 51180 /* The units of measurement for the depth map (e.g., meters). */
#define DNG_DepthMeasureType           51181 /* How the depth was measured (e.g., optical axis, front of lens). */
#define DNG_EnhanceParams              51182 /* Parameters used by an "enhance" processing step. */

/* ========================================================================== */
/* == DNG Version 1.6.0.0 (December 2020)                                  == */
/* ========================================================================== */

#define DNG_ProfileGainTableMap        52525 /* A 2.5D lookup table for applying complex color adjustments. */
#define DNG_SemanticName               52526 /* The name of a semantic mask (e.g., "Sky", "Person"). */
#define DNG_SemanticInstanceID         52528 /* A unique identifier for a specific instance within a semantic mask. */
#define DNG_MaskSubArea                52536 /* Defines a smaller active area within a larger mask IFD. */
#define DNG_RGBTable                   52543 /* An arbitrary 3-channel lookup table. */

/* ========================================================================== */
/* == DNG Version 1.7.0.0 / 1.7.1 (May 2023 / September 2023)              == */
/* ========================================================================== */

#define DNG_ColorMatrix3               52531 /* Color transformation matrix for a third illuminant. */
#define DNG_CameraCalibration3         52530 /* Calibration matrix to modify ColorMatrix3. */
#define DNG_ReductionMatrix3           52538 /* Dimensionality reduction matrix for a third illuminant. */
#define DNG_CalibrationIlluminant3     52529 /* Light source definition for *Matrix3 tags. */
#define DNG_ProfileHueSatMapData3      52537 /* Hue/saturation/value mapping table for a third illuminant. */
#define DNG_ForwardMatrix3             52532 /* Transformation matrix for an alternate color space (Illuminant 3). */
#define DNG_IlluminantData1            52533 /* Detailed spectral data for Illuminant 1. */
#define DNG_IlluminantData2            52534 /* Detailed spectral data for Illuminant 2. */
#define DNG_IlluminantData3            52535 /* Detailed spectral data for Illuminant 3. */
#define DNG_FrameRate                  51044 /* Intended frame rate for a video sequence, stored as a rational. */
#define DNG_JXLDistance                52553 /* JPEG XL: the encoder's distance setting. */
#define DNG_JXLEffort                  52554 /* JPEG XL: the encoder's effort setting. */
#define DNG_JXLDecodeSpeed             52555 /* JPEG XL: the encoder's decode speed setting. */
#define TIFF_Compression_JXL           52546 /* Compression value for JPEG XL (DNG 1.7). */


#endif /* DNG_TAGS_H_ */