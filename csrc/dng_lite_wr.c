/******************************************************************************
* dng_lite_wr: a small DNG writer in plain C, with no dependencies.
*
* Copyright (c) 2024, Evan Tchelepi. BSD 3-Clause License, see LICENSE.
*
* This product includes DNG technology under license by Adobe.
* (Adobe's DNG specification patent license; no Adobe code is used.)
******************************************************************************/


#include "dng_lite_wr.h"
// A struct to represent a TIFF IFD (Image File Directory) entry.
// These must be sorted by tag ID.
struct TiffTag {
    uint16_t tagId;       // The tag identifier
    uint16_t dataType;    // The data type (e.g., 3 for SHORT, 4 for LONG)
    uint32_t dataCount;   // The number of values of dataType
    uint32_t dataOffset;  // The value or an offset to the value
};







/******************************************************************************
* 
*
*
******************************************************************************/


/*Bytes in one value of a TIFF field type (0 for an unknown type)*/
uint32_t ifd_size(uint32_t size) {
	switch (size) {
		case IFD_BYTE:      case IFD_ASCII:  case IFD_SBYTE:  case IFD_UNDEFINED:
			return 1;
		case IFD_SHORT:     case IFD_SSHORT:
			return 2;
		case IFD_LONG:      case IFD_SLONG:  case IFD_FLOAT:
			return 4;
		case IFD_RATIONAL:  case IFD_SRATIONAL:  case IFD_DOUBLE:
			return 8;
		default:
			return 0;
	}
}





//This function  is written to look a little like fwrite to make replacement easier. It also won't overwrite the buffer.
uint32_t buf_write(void* buffer,size_t size, size_t count,DATA_BUFFER* data_stream) {
	/*We do some safety Checking for this function*/
	uint32_t bytes_to_write = size*count;
	if( (data_stream->data_size + bytes_to_write) > data_stream->buf_size) {
		bytes_to_write = data_stream->buf_size - data_stream->data_size;
	}
	
	memcpy(data_stream->buffer+data_stream-> data_size, buffer, bytes_to_write);
	
	/*Update the internal pointer to the next free buffer location*/
	data_stream->data_size = data_stream-> data_size + bytes_to_write;
	
	
	
	/*Return the number written. Consider 0 to be an error. Technically anything less then we expected is an error. But 0 is for sure an error*/
	return bytes_to_write;
}

// Helper function to write a rational number (two uint32_t) to the file
void write_rational(DATA_BUFFER* data_stream, uint32_t numer, uint32_t denom) {
    buf_write(&numer, sizeof(uint32_t), 1, data_stream);
    buf_write(&denom, sizeof(uint32_t), 1, data_stream);
}



uint32_t get_dng_hdr_size (DNG_HDR * dng_hdr) {
    int32_t bytes = sizeof(TIFF_HDR) + sizeof(IFD_HDR) + (sizeof(IFD_TAG) * dng_hdr->ifd_data.ifd_block.hdr.num_tags) + sizeof(IFD_NEXT_HDR) + dng_hdr->ifd_data.data_size;
    
    return bytes;
}

/******************************************************************************
* This function is provided a list of IFD tags (For the header) and writes them
* into the data stream. The IFD is not checked
*
******************************************************************************/
uint32_t write_dng_header(DNG_HDR * dng_hdr,DATA_BUFFER * data_stream) {
	/*Luckily we have worked hard to make this as easy as possible for us*/
    /*First we write the tiff Header*/
    uint32_t bytes_written = 0;
    
    
    bytes_written = bytes_written + buf_write(&dng_hdr->hdr, sizeof(TIFF_HDR), 1, data_stream);
    /*Then we write the IFD header in Three pieces*/
    bytes_written = bytes_written + buf_write(&dng_hdr->ifd_data.ifd_block.hdr.num_tags, sizeof(IFD_HDR), 1, data_stream); //How Many Tags
    
    bytes_written = bytes_written + buf_write(dng_hdr->ifd_data.ifd_block.ifd_tags, sizeof(IFD_TAG), dng_hdr->ifd_data.ifd_block.hdr.num_tags, data_stream); //The TAG table
    // printf("IFD_TAGS SIZE: %ld Num Tags %d\n",sizeof(IFD_TAG),dng_hdr->ifd_data.ifd_block.hdr.num_tags);
    bytes_written = bytes_written + buf_write(&dng_hdr->ifd_data.ifd_block.next_hdr.offset, sizeof(IFD_NEXT_HDR), 1, data_stream);
    /*Then we write the rest of the data*/
    bytes_written = bytes_written + buf_write(dng_hdr->ifd_data.data, sizeof(uint8_t), dng_hdr->ifd_data.data_size, data_stream);
    
    /*And now the header is in the file stream and we can do the next step*/
    
    
    return bytes_written;
}


uint32_t write_img_data(IMAGE_DATA *img_dat,DATA_BUFFER * data_stream) {
    
    uint32_t bytes_written = 0;
    
    bytes_written = buf_write(img_dat->data, sizeof(uint16_t), img_dat->width * img_dat->height * img_dat->depth, data_stream);
    
    return bytes_written;
}


/*************************************/
void get_data_type(int datatype,char*str_buf,int buf_size) {
    switch (datatype) {
		case IFD_BYTE:
            snprintf (str_buf, buf_size, "%s", "IFD_BYTE");
			break;
		case IFD_ASCII:
			snprintf (str_buf, buf_size, "%s", "IFD_ASCII");
			break;
		case IFD_SHORT:
			snprintf (str_buf, buf_size, "%s", "IFD_SHORT");
			break;
		case IFD_LONG:
			snprintf (str_buf, buf_size, "%s", "IFD_LONG");
			break;
		case IFD_RATIONAL:
			snprintf (str_buf, buf_size, "%s", "IFD_RATIONAL");
			break;
		case IFD_SRATIONAL:
			snprintf (str_buf, buf_size, "%s", "IFD_SRATIONAL");
			break;
    }
}
/*************************************/
void get_tag_type(int tag,char*str_buf,int buf_size) {
    switch (tag) {
		case TIFF_ImageWidth:
            snprintf (str_buf, buf_size, "%s", "TIFF_ImageWidth");
			break;
		case TIFF_ImageLength:
			snprintf (str_buf, buf_size, "%s", "TIFF_ImageLength");
			break;
		case TIFF_BitsPerSample:
			snprintf (str_buf, buf_size, "%s", "TIFF_BitsPerSample");
			break;
		case TIFF_Compression:
			snprintf (str_buf, buf_size, "%s", "TIFF_Compression");
			break;
		case TIFF_PhotometricInterpretation:
			snprintf (str_buf, buf_size, "%s", "TIFF_PhotometricInterpretation");
			break;
		case TIFF_LinearRaw:
			snprintf (str_buf, buf_size, "%s", "TIFF_LinearRaw");
			break;
		case TIFF_StripOffsets:
			snprintf (str_buf, buf_size, "%s", "TIFF_StripOffsets");
			break;
		case TIFF_SamplesPerPixel:
			snprintf (str_buf, buf_size, "%s", "TIFF_SamplesPerPixel");
			break;
		case TIFF_RowsPerStrip:
			snprintf (str_buf, buf_size, "%s", "TIFF_RowsPerStrip");
			break;
		case TIFF_StripByteCounts:
			snprintf (str_buf, buf_size, "%s", "TIFF_StripByteCounts");
			break;
		case TIFF_xResolutionOffset:
			snprintf (str_buf, buf_size, "%s", "TIFF_xResolutionOffset");
			break;
		case TIFF_yResolutionOffset:
			snprintf (str_buf, buf_size, "%s", "TIFF_yResolutionOffset");
			break;
		case TIFF_PlanarConfiguration:
			snprintf (str_buf, buf_size, "%s", "TIFF_PlanarConfiguration");
			break;
		case TIFF_ResolutionUnit:
			snprintf (str_buf, buf_size, "%s", "TIFF_ResolutionUnit");
			break;   
		case TIFF_softwareOffset:
			snprintf (str_buf, buf_size, "%s", "TIFF_softwareOffset");
			break;    
        /*DNG TAGS*/   
		case DNG_DNGVersion:
			snprintf (str_buf, buf_size, "%s", "DNG_DNGVersion");
			break;    
		case DNG_DNGBackwardVersion:
			snprintf (str_buf, buf_size, "%s", "DNG_DNGBackwardVersion");
			break;    
		case DNG_UniqueCameraModel:
			snprintf (str_buf, buf_size, "%s", "DNG_UniqueCameraModel");
			break;    
		case DNG_ColorMatrix1:
			snprintf (str_buf, buf_size, "%s", "DNG_ColorMatrix1");
			break;      
		case DNG_CalibrationIlluminant1:
			snprintf (str_buf, buf_size, "%s", "DNG_CalibrationIlluminant1");
			break;   
		case DNG_CalibrationIlluminant2:
			snprintf (str_buf, buf_size, "%s", "DNG_CalibrationIlluminant2");
			break;   
            
		default:
            char default_str[50];
            sprintf(default_str, "%d", tag);
			snprintf (str_buf, buf_size, "%s", default_str);
			break;
    }
}

void ifd_data_print(uint32_t type, uint32_t count, uint8_t * data) {
	
	uint32_t i;
    // Switch statement
    switch (type) {
		case IFD_BYTE:
            for ( i = 0; i < count; i++) {
                printf("%d",data[i]);
            }
			break;
		case IFD_ASCII:
            for ( i = 0; i < count; i++) {
                printf("%c",data[i]);
            }
			break;
		case IFD_SHORT:
            uint16_t *cast_data_a = (uint16_t*)data;
            for ( i = 0; i < count; i++) {
                printf("%d ",cast_data_a[i]);
            }   
			break;
		case IFD_LONG:
            uint32_t *cast_data_b = (uint32_t*)data;     /*TIFF LONG is 32 bits*/
            for ( i = 0; i < count; i++) {
                printf("%u ",(unsigned)cast_data_b[i]);
            }   
			break;
		case IFD_RATIONAL:
            uint32_t *cast_data_c = (uint32_t*)data;
            for ( i = 0; i < count*2; i = i + 2) {
                uint32_t num = cast_data_c[i];
                uint32_t deom  = cast_data_c[i+1];
                printf("%f ",(1.0*num/deom));
            }   
			break;
		case IFD_SRATIONAL:
            int32_t *cast_data_d = (int32_t*)data;
            for ( i = 0; i < count*2; i = i + 2) {
                int32_t num = cast_data_d[i];
                int32_t deom  = cast_data_d[i+1];
                printf("%f ",(1.0*num/deom));
            }   
			break;
    }
    
    printf("\n");

}




uint8_t get_offset_type(int tag) {
    
    uint8_t offset = 0;
    
    switch (tag) {

		// case TIFF_StripOffsets:
			// offset = 1;
			// break;
		case TIFF_xResolutionOffset:
			offset = 1;
			break;
        case TIFF_BitsPerSample:
			offset = 1;
			break;
		case TIFF_yResolutionOffset:
			offset = 1;
			break;
		case TIFF_softwareOffset:
			offset = 1;
			break;    
        /*DNG TAGS*/     
		case DNG_UniqueCameraModel:
			offset = 1;
			break;    
		case DNG_ColorMatrix1:
			offset = 1;
			break;      
		case DNG_CalibrationIlluminant2:
			offset = 1;
			break;   
        case DNG_AsShotNeutral:
			offset = 1;
			break; 
    }
    
    return offset;
}

/*************************************/
void print_ifd_tag(IFD_TAG * tag,int hdr_size,uint8_t * data) {
    char tag_str_buf[100] = {0};
    char data_str_buf[100] = {0};
    uint8_t offset_type;
    get_data_type(tag->dataType,data_str_buf,100);
    get_tag_type(tag->tagId,tag_str_buf,100);
    
    offset_type = get_offset_type(tag->tagId);
    
    printf("\tTAG: %16s\n",tag_str_buf);
    
    if(offset_type) {
        printf("\t\t\t dataType: %12s dataCount: %4d dataOffset: %8d(%d)\n",data_str_buf,tag->dataCount,tag->dataOffset,tag->dataOffset-hdr_size);
        int base_offset = tag->dataOffset-hdr_size;
        printf("\t\t");
        ifd_data_print(tag->dataType, tag->dataCount,   data + base_offset);
        printf("\n");        
    } else {
        printf("\t\t\t dataType: %12s dataCount: %4d dataOffset: %8d\n",data_str_buf,tag->dataCount,tag->dataOffset);
    }
}
    
/*************************************/
void print_ifd_block (IFD_BLOCK* ifd_block,uint8_t * data) {
    int ifd_hdr_size = sizeof(IFD_HDR) + sizeof(IFD_NEXT_HDR) + (sizeof(IFD_TAG) * ifd_block->hdr.num_tags);
    printf("IFD Block (%d)\n",ifd_hdr_size);
    
    int hdr_size = sizeof(TIFF_HDR) + ifd_hdr_size;
    
    printf("\tNum IFD Tags: %d\n",ifd_block->hdr.num_tags);
    for (int i = 0; i < ifd_block->hdr.num_tags; i++) {
        print_ifd_tag(&ifd_block->ifd_tags[i],hdr_size,data);
    }
    printf("\tNext IFD Header: %d\n",ifd_block->next_hdr.offset);
    
};
// typedef struct tiff_ifd_data {
	// IFD_BLOCK ifd_block;
    //uint32_t data_size
	// void*    data;			//This is the extra data that exists at the end of the IDF block
// } TIFF_IFD_DATA;
/*************************************/
void print_ifd_data (TIFF_IFD_DATA * ifd_data) {
    print_ifd_block(&ifd_data->ifd_block,(uint8_t*)ifd_data->data);
    printf("\tIFD Data Block Size %8d\n",ifd_data->data_size);
    printf("IFD Data Block in HEX:\n\t");
    
    uint8_t *data_block = (uint8_t*)ifd_data->data;
    for (uint32_t i =0; i < ifd_data->data_size; i++ ) {
        printf("%x",data_block[i]);
    }
    printf("\nEND IFD Data Block in HEX\n");
}
/*************************************/
void print_tiff_hdr (TIFF_HDR* hdr) {
    printf("\t Format: %c%c (%d)\n",(char)(hdr->format&255),(char)((hdr->format>>8)&255),hdr->format);
    printf("\t Magic: %d\n",hdr->tiff_magic);
    printf("\t ifd_offset: %d\n",hdr->ifd_offset);
    
}

/*************************************/
/*We go through each layer of the header and print it's contents*/
void print_dng_header(DNG_HDR* hdr) {
    /*dng_hdr*/
    printf("DNG Header Print %lu: \n",(unsigned long)sizeof(DNG_HDR));
    print_tiff_hdr(&hdr->hdr);
    print_ifd_data(&hdr->ifd_data); 
}

/******************************************************************************
* write_linear_dng: a complete minimal DNG in one call. The image is 16 bit
* linear sRGB (D65), 3 samples per pixel, written uncompressed as one strip.
*
* Layout: TIFF header, IFD0, the tag values that don't fit in a tag (each
* starting on an even offset, as TIFF requires), then the image data.
* Software and UniqueCameraModel are DNG_LITE_WR_NAME; a program that wants
* other values builds its own header with write_dng_header.
*
* Returns the number of bytes written to data_stream, or 0 when img_dat is not
* 16 bit RGB or the image doesn't fit in what is left of the buffer.
* The file is little endian, and so must the host be (x86 / ARM).
******************************************************************************/
#define LINEAR_DNG_TAGS 20
static uint32_t even(uint32_t n) { return (n + 1u) & ~1u; }

static void write_padded(const void* data, uint32_t size, DATA_BUFFER* data_stream) {
	static const uint8_t zero = 0;
	buf_write((void*)data, 1, size, data_stream);
	if (size & 1u)
		buf_write((void*)&zero, 1, 1, data_stream);
}

uint32_t write_linear_dng (IMAGE_DATA *img_dat,DATA_BUFFER * data_stream) {
	const char     name[]       = DNG_LITE_WR_NAME;
	const uint32_t name_size    = (uint32_t)sizeof(name);           /*with the NUL*/
	uint32_t       start        = data_stream->data_size;

	if (img_dat == NULL || img_dat->data == NULL || img_dat->depth != 3 || img_dat->bitdepth != 16)
		return 0;

	const uint64_t image_bytes  = (uint64_t)img_dat->width * img_dat->height * img_dat->depth * sizeof(uint16_t);

	/*Where everything goes. The IFD follows the 8 byte TIFF header.*/
	const uint32_t ifd_size_b   = 2 + LINEAR_DNG_TAGS * 12 + 4;
	uint32_t pos                = 8 + ifd_size_b;
	const uint32_t bps_off      = pos;  pos += even(3 * 2);
	const uint32_t xres_off     = pos;  pos += 8;
	const uint32_t yres_off     = pos;  pos += 8;
	const uint32_t sw_off       = pos;  pos += even(name_size);
	const uint32_t model_off    = pos;  pos += even(name_size);
	const uint32_t cm_off       = pos;  pos += 9 * 8;
	const uint32_t neutral_off  = pos;  pos += 3 * 8;
	const uint32_t image_off    = pos;

	if ((uint64_t)data_stream->buf_size - data_stream->data_size < (uint64_t)image_off + image_bytes)
		return 0;

	/*Tags in ascending ID order. Values of 4 bytes or less sit in the tag (little endian, first bytes).*/
	IFD_TAG tags[LINEAR_DNG_TAGS] = {
		{TIFF_ImageWidth,                IFD_LONG,      1, img_dat->width},
		{TIFF_ImageLength,               IFD_LONG,      1, img_dat->height},
		{TIFF_BitsPerSample,             IFD_SHORT,     3, bps_off},
		{TIFF_Compression,               IFD_SHORT,     1, TIFF_Uncompressed},
		{TIFF_PhotometricInterpretation, IFD_SHORT,     1, TIFF_LinearRaw},
		{TIFF_StripOffsets,              IFD_LONG,      1, image_off},
		{TIFF_SamplesPerPixel,           IFD_SHORT,     1, img_dat->depth},
		{TIFF_RowsPerStrip,              IFD_LONG,      1, img_dat->height},
		{TIFF_StripByteCounts,           IFD_LONG,      1, (uint32_t)image_bytes},
		{TIFF_xResolutionOffset,         IFD_RATIONAL,  1, xres_off},
		{TIFF_yResolutionOffset,         IFD_RATIONAL,  1, yres_off},
		{TIFF_PlanarConfiguration,       IFD_SHORT,     1, TIFF_PlanarConfig_Chunky},
		{TIFF_ResolutionUnit,            IFD_SHORT,     1, TIFF_resoultionUnit_dpi},
		{TIFF_softwareOffset,            IFD_ASCII,     name_size, sw_off},
		{DNG_DNGVersion,                 IFD_BYTE,      4, 0x00000401},     /*bytes 1 4 0 0: DNG 1.4.0.0*/
		{DNG_DNGBackwardVersion,         IFD_BYTE,      4, 0x00000101},     /*bytes 1 1 0 0: readers of DNG 1.1 and up*/
		{DNG_UniqueCameraModel,          IFD_ASCII,     name_size, model_off},
		{DNG_ColorMatrix1,               IFD_SRATIONAL, 9, cm_off},
		{DNG_AsShotNeutral,              IFD_RATIONAL,  3, neutral_off},
		{DNG_CalibrationIlluminant1,     IFD_SHORT,     1, TIFF_D65},
	};
	const uint16_t num_tags   = LINEAR_DNG_TAGS;
	const uint32_t next_ifd   = 0;
	const uint8_t  header[8]  = {'I', 'I', 42, 0, 8, 0, 0, 0};             /*little endian, IFD0 at 8*/

	/*ColorMatrix1 (XYZ -> camera) for linear sRGB under D65, normalised so D65 white maps to a largest channel of 1.
	  The same matrix raw2dng.xyz_to_camera_matrix(srgb_2_XYZ) writes.*/
	const int32_t  color_matrix[9] = { 32405, -15371, -4985,
	                                   -9693,  18760,   416,
	                                     556,  -2040, 10572 };
	const uint16_t bps[3] = {16, 16, 16};
	int i;

	buf_write((void*)header, 1, sizeof(header), data_stream);
	buf_write((void*)&num_tags, sizeof(num_tags), 1, data_stream);
	buf_write(tags, sizeof(IFD_TAG), num_tags, data_stream);
	buf_write((void*)&next_ifd, sizeof(next_ifd), 1, data_stream);

	write_padded(bps, sizeof(bps), data_stream);
	write_rational(data_stream, 72, 1);
	write_rational(data_stream, 72, 1);
	write_padded(name, name_size, data_stream);
	write_padded(name, name_size, data_stream);
	for (i = 0; i < 9; i++)
		write_rational(data_stream, (uint32_t)color_matrix[i], 10000);      /*SRATIONAL: the bits of the signed numerator*/
	for (i = 0; i < 3; i++)
		write_rational(data_stream, 1, 1);                                  /*AsShotNeutral 1 1 1: already balanced*/

	if (data_stream->data_size - start != image_off)                       /*the layout above and what was written disagree*/
		return 0;
	buf_write(img_dat->data, sizeof(uint16_t), (size_t)img_dat->width * img_dat->height * img_dat->depth, data_stream);

#ifdef DNG_LITE_WR_DEBUG
	for (i = 0; i < num_tags; i++) {
		char tag_name[100];
		get_tag_type(tags[i].tagId, tag_name, sizeof(tag_name));
		printf("%-32s type %2u count %4u value/offset %u\n", tag_name, tags[i].dataType, tags[i].dataCount, tags[i].dataOffset);
	}
	printf("image at %u, %u bytes, file %u bytes\n", image_off, (uint32_t)image_bytes, data_stream->data_size - start);
#endif
	return data_stream->data_size - start;
}