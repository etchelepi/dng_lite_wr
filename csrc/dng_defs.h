/******************************************************************************
* X3_DEFS:
*			The following are all the defintions needed to deciper contents of
*			X3 style files. These should be defined such that any value is
*			obvious. As this should also be useful to understand X3 Formatting
******************************************************************************/
#ifndef DNG_DEFS
#define DNG_DEFS

#include <stdint.h>
#include <unistd.h>


/******************************************************************************
* DNG TAGS
******************************************************************************/

typedef struct DNGVersion { /*REQUIRED*/
	uint8_t ver[4];
} DNG_VERSION;

typedef struct DNGBackwardVersion {
	uint8_t ver[4];
} DNG_BACKWARDS_VERSION;

typedef struct UniqueCameraModel {
	uint8_t* str;
} UNIQUE_CAMERA_MODEL;

typedef struct LocalizedCameraModel {
	uint8_t* str;
} LOCALIZED_CAMERA_MODEL;

typedef struct CFAPlaneColor {
	uint8_t num_color_planes;
} CFA_PLANE_COLOR;

typedef struct CFALayout {
	uint8_t num_color_planes;
} CFALAYOUT;

/******************************************************************************
* CAMERA PROFILE TAGS
******************************************************************************/

/******************************************************************************
* OPCODE TAGS
******************************************************************************/

/******************************************************************************
* CAMERA PROFILE TAGS
******************************************************************************/

/******************************************************************************
* CAMERA PROFILE TAGS
******************************************************************************/