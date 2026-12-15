/******************************************************************************
* dng_lite_wr: a small DNG writer in plain C, with no dependencies.
*
* Copyright (c) 2024, Evan Tchelepi. BSD 3-Clause License, see LICENSE.
*
* This product includes DNG technology under license by Adobe.
* (Adobe's DNG specification patent license; no Adobe code is used.)
******************************************************************************/

#ifndef DNG_LITE_WR_H_
#define DNG_LITE_WR_H_

#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>


#include "dng_tags.h"

/*Software and UniqueCameraModel that write_linear_dng and the Python writer use when the caller sets none*/
#define DNG_LITE_WR_NAME "DNG Lite Writer"




/*IFD definitions. These are blocks to make it easier to handle the IDF data*/

typedef struct __attribute__((packed)) ifd_hdr {
    uint16_t num_tags;			//How many Tags are in this?
} IFD_HDR;

typedef struct __attribute__((packed)) ifd_tag {
    uint16_t tagId;       // The tag identifier
    uint16_t dataType;    // The data type (e.g., 3 for SHORT, 4 for LONG)
    uint32_t dataCount;   // The number of values of dataType
    uint32_t dataOffset;  // The value or an offset to the value
} IFD_TAG;


typedef struct __attribute__((packed)) ifd_next_hdr {
    uint32_t offset;
} IFD_NEXT_HDR;



typedef struct __attribute__((packed)) ifd_block {
    IFD_HDR hdr;                    //How many Tags are in this?
    IFD_TAG * ifd_tags;	            //A list of the tags and their Data
    IFD_NEXT_HDR next_hdr;
} IFD_BLOCK;



/*Tiff Header Information*/

//This is an IDF block, along with an array for all the data elements that are not in the header itself.
typedef struct __attribute__((packed)) tiff_ifd_data {
	IFD_BLOCK ifd_block;
    uint32_t data_size;     //How much data is allocated in the Data Block
	int *    data;			//This is the extra data that exists at the end of the IDF block
} TIFF_IFD_DATA;



/* typedef struct tiff_tags {
	IFD_HDR         num_tags;			//How many Tags are in this?
	TIFF_IFD_DATA * ifd_data;	//The Entire set of information for the IDF
} TIFF_TAGS; */

typedef struct __attribute__((packed)) tiff_hdr {
	uint16_t format; //"II" (4949) for little-endian or "MM" (4D4D) for big-endian
	uint16_t tiff_magic; //Must be 42
	uint32_t ifd_offset; //Where the first IFD starts. Must be word aligned. 
} TIFF_HDR ; 

typedef struct __attribute__((packed)) dng_hdr {
    TIFF_HDR        hdr;
    TIFF_IFD_DATA   ifd_data;
} DNG_HDR;


typedef struct __attribute__((packed)) tiff_rational {
    uint32_t numer;
    uint32_t denom;
} TIFF_RATIONAL;

typedef struct __attribute__((packed)) tiff_srational {
    int32_t numer;
    int32_t denom;
} TIFF_SRATIONAL;



/*Data information*/


typedef struct image_data {
    uint16_t width;       	// How wide is the image
    uint16_t height;    	// How tall is the image
	uint16_t depth;			// What is the depth?
	uint16_t bitdepth;		// How many bits per pixel
    uint16_t* data;   		// Pointer to where the Data to be written for the image is
} IMAGE_DATA;

typedef struct dng_tags {
	char*  UniqueCameraModel;  //Pointer to string
	double ColorMatrix1[3][3]; //Forward Matrix 1. This is converted to fixed point but is provided as a double float.
} DNG_TAGS;

typedef struct data_buffer {
	uint32_t buf_size;
	uint32_t data_size;
	uint8_t  *buffer;
}  DATA_BUFFER;

// Define the function to be exported from the DLL
// On Windows, __declspec(dllexport) is needed to export the function
/* #ifdef _WIN32
    #define DLLEXPORT __declspec(dllexport)
#else
    #define DLLEXPORT
#endif

 */
/*Function Prototypes*/

uint32_t get_dng_hdr_size (DNG_HDR * dng_hdr);

uint32_t ifd_size(uint32_t size);

uint32_t write_dng_header(DNG_HDR * dng_hdr,DATA_BUFFER * data_stream);

uint32_t write_img_data(IMAGE_DATA *img_dat,DATA_BUFFER * data_stream);

void print_dng_header(DNG_HDR* hdr);
    
/*A complete DNG of a 16 bit linear sRGB image (depth 3). Returns the bytes written, 0 on failure.*/
uint32_t write_linear_dng (IMAGE_DATA *img_dat,DATA_BUFFER * data_stream);


#endif /* DNG_LITE_WR_H_ */