/******************************************************************************
* dng_lite_wr_test: writes the same 16 bit linear RGB test image two ways and
* checks them.
*
*   dng_lite_wr_test [OUT_PREFIX]
*
*   1. write_linear_dng:                 OUT_PREFIX_1.dng (default minimal_linear_1.dng)
*   2. write_dng_header + write_img_data, from a tag list built here, the way a
*      program that needs its own tags uses the library:  OUT_PREFIX_2.dng
*
* Both lay the file out the same way, so the two files must be byte-identical.
* Also checks the error cases of write_linear_dng and the even (word) alignment
* of every value stored at an offset. Prints PASS / FAIL lines; the exit code is
* the number of failures. Check the files with: python -m dng_lite_wr.validate
******************************************************************************/
#include "dng_lite_wr.h"

static int failures = 0;

#define CHECK(cond, msg) do { \
	if (cond) { printf("PASS  %s\n", msg); } \
	else      { printf("FAIL  %s\n", msg); failures++; } \
} while (0)

#define NUM_TAGS 20

/*The tags of the test DNG, in ascending ID order. dataOffset holds the value of an inline tag;
  tags whose value is in tag_values[] get their offset when the header is built.*/
static IFD_TAG tag_template[NUM_TAGS] = {
	{TIFF_ImageWidth,                IFD_LONG,      1, 0},
	{TIFF_ImageLength,               IFD_LONG,      1, 0},
	{TIFF_BitsPerSample,             IFD_SHORT,     3, 0},
	{TIFF_Compression,               IFD_SHORT,     1, TIFF_Uncompressed},
	{TIFF_PhotometricInterpretation, IFD_SHORT,     1, TIFF_LinearRaw},
	{TIFF_StripOffsets,              IFD_LONG,      1, 0},
	{TIFF_SamplesPerPixel,           IFD_SHORT,     1, 3},
	{TIFF_RowsPerStrip,              IFD_LONG,      1, 0},
	{TIFF_StripByteCounts,           IFD_LONG,      1, 0},
	{TIFF_xResolutionOffset,         IFD_RATIONAL,  1, 0},
	{TIFF_yResolutionOffset,         IFD_RATIONAL,  1, 0},
	{TIFF_PlanarConfiguration,       IFD_SHORT,     1, TIFF_PlanarConfig_Chunky},
	{TIFF_ResolutionUnit,            IFD_SHORT,     1, TIFF_resoultionUnit_dpi},
	{TIFF_softwareOffset,            IFD_ASCII,     0, 0},
	{DNG_DNGVersion,                 IFD_BYTE,      4, 0x00000401},     /*bytes 1 4 0 0*/
	{DNG_DNGBackwardVersion,         IFD_BYTE,      4, 0x00000101},     /*bytes 1 1 0 0*/
	{DNG_UniqueCameraModel,          IFD_ASCII,     0, 0},
	{DNG_ColorMatrix1,               IFD_SRATIONAL, 9, 0},
	{DNG_AsShotNeutral,              IFD_RATIONAL,  3, 0},
	{DNG_CalibrationIlluminant1,     IFD_SHORT,     1, TIFF_D65},
};

static uint32_t even(uint32_t n) { return (n + 1u) & ~1u; }

/******************************************************************************
* Builds the DNG header for a width x height x 3, 16 bit image from
* tag_template. values[i] points to the value of tag i when it doesn't fit in
* the tag (NULL otherwise). Every such value starts on an even offset; odd
* sizes get a zero pad byte. Free with free_header.
******************************************************************************/
static DNG_HDR* build_header(uint32_t width, uint32_t height, const char* name) {
	static const uint16_t bps[3] = {16, 16, 16};
	static const TIFF_RATIONAL resolution = {72, 1};
	static const TIFF_SRATIONAL color_matrix[9] = {         /*XYZ -> linear sRGB, D65 (see write_linear_dng)*/
		{32405, 10000}, {-15371, 10000}, {-4985, 10000},
		{-9693, 10000}, { 18760, 10000}, {  416, 10000},
		{  556, 10000}, { -2040, 10000}, {10572, 10000}};
	static const TIFF_RATIONAL neutral[3] = {{1, 1}, {1, 1}, {1, 1}};
	const void* values[NUM_TAGS] = {0};
	DNG_HDR* dng = (DNG_HDR*)calloc(1, sizeof(DNG_HDR));
	IFD_TAG* tags = (IFD_TAG*)malloc(sizeof(tag_template));
	uint32_t pos, data_size = 0, image_bytes = width * height * 3 * 2;
	int i;

	if (dng == NULL || tags == NULL)
		return NULL;
	memcpy(tags, tag_template, sizeof(tag_template));
	for (i = 0; i < NUM_TAGS; i++) {
		switch (tags[i].tagId) {
			case TIFF_ImageWidth:         tags[i].dataOffset = width;  break;
			case TIFF_ImageLength:        tags[i].dataOffset = height; break;
			case TIFF_RowsPerStrip:       tags[i].dataOffset = height; break;
			case TIFF_StripByteCounts:    tags[i].dataOffset = image_bytes; break;
			case TIFF_BitsPerSample:      values[i] = bps; break;
			case TIFF_xResolutionOffset:  values[i] = &resolution; break;
			case TIFF_yResolutionOffset:  values[i] = &resolution; break;
			case TIFF_softwareOffset:
			case DNG_UniqueCameraModel:   values[i] = name; tags[i].dataCount = (uint32_t)strlen(name) + 1; break;
			case DNG_ColorMatrix1:        values[i] = color_matrix; break;
			case DNG_AsShotNeutral:       values[i] = neutral; break;
		}
	}

	/*Pass 1: offsets. The values follow the IFD in tag order.*/
	pos = sizeof(TIFF_HDR) + sizeof(IFD_HDR) + NUM_TAGS * sizeof(IFD_TAG) + sizeof(IFD_NEXT_HDR);
	for (i = 0; i < NUM_TAGS; i++) {
		uint32_t size = ifd_size(tags[i].dataType) * tags[i].dataCount;
		if (values[i] != NULL && size > 4) {
			tags[i].dataOffset = pos;
			pos += even(size);
			data_size += even(size);
		}
	}
	for (i = 0; i < NUM_TAGS; i++)
		if (tags[i].tagId == TIFF_StripOffsets)
			tags[i].dataOffset = pos;                /*the image follows the values*/

	/*Pass 2: copy the values (calloc: the pad bytes are 0)*/
	uint8_t* data = (uint8_t*)calloc(data_size ? data_size : 1, 1);
	uint8_t* p = data;
	for (i = 0; i < NUM_TAGS; i++) {
		uint32_t size = ifd_size(tags[i].dataType) * tags[i].dataCount;
		if (values[i] != NULL && size > 4) {
			memcpy(p, values[i], size);
			p += even(size);
		} else if (values[i] != NULL) {
			memcpy(&tags[i].dataOffset, values[i], size);   /*fits in the tag*/
		}
	}

	dng->hdr.format     = 0x4949;                /*"II": little endian*/
	dng->hdr.tiff_magic = TIFF_Magic;
	dng->hdr.ifd_offset = sizeof(TIFF_HDR);
	dng->ifd_data.ifd_block.hdr.num_tags = NUM_TAGS;
	dng->ifd_data.ifd_block.ifd_tags     = tags;
	dng->ifd_data.ifd_block.next_hdr.offset = 0;
	dng->ifd_data.data_size = data_size;
	dng->ifd_data.data      = (int*)data;
	return dng;
}

static void free_header(DNG_HDR* dng) {
	free(dng->ifd_data.ifd_block.ifd_tags);
	free(dng->ifd_data.data);
	free(dng);
}

static int save(const char* path, const DATA_BUFFER* buf) {
	FILE* f = fopen(path, "wb");
	if (f == NULL)
		return 0;
	size_t n = fwrite(buf->buffer, 1, buf->data_size, f);
	fclose(f);
	return n == buf->data_size;
}

/*1 when every tag value stored at an offset starts on an even offset and lies inside the file*/
static int offsets_ok(const DATA_BUFFER* buf) {
	uint16_t n;
	uint32_t ifd, i;
	memcpy(&ifd, buf->buffer + 4, 4);
	memcpy(&n, buf->buffer + ifd, 2);
	for (i = 0; i < n; i++) {
		IFD_TAG t;
		memcpy(&t, buf->buffer + ifd + 2 + 12 * i, sizeof(t));
		uint32_t size = ifd_size(t.dataType) * t.dataCount;
		if (size > 4 && ((t.dataOffset & 1u) || t.dataOffset + size > buf->data_size))
			return 0;
		if (t.dataType == IFD_ASCII && size > 4 && buf->buffer[t.dataOffset + size - 1] != 0)
			return 0;                            /*ASCII must end in its NUL*/
	}
	return 1;
}

int main(int argc, char** argv) {
	const uint32_t width = 1024, height = 768, depth = 3;
	const char* prefix = argc > 1 ? argv[1] : "minimal_linear";
	char path1[512], path2[512];
	uint32_t x, y, i;

	snprintf(path1, sizeof(path1), "%s_1.dng", prefix);
	snprintf(path2, sizeof(path2), "%s_2.dng", prefix);

	/*A gradient test image: red across, green down, blue constant*/
	uint16_t* pixels = (uint16_t*)malloc((size_t)width * height * depth * sizeof(uint16_t));
	if (pixels == NULL) {
		printf("FAIL  out of memory\n");
		return 1;
	}
	for (y = 0; y < height; y++) {
		for (x = 0; x < width; x++) {
			uint16_t* px = &pixels[(y * width + x) * depth];
			px[0] = (uint16_t)((float)x / (width - 1) * 65535);
			px[1] = (uint16_t)((float)y / (height - 1) * 65535);
			px[2] = 16384;
		}
	}
	IMAGE_DATA img = {width, height, depth, 16, pixels};
	const uint32_t image_bytes = width * height * depth * 2;

	/*1. write_linear_dng*/
	DATA_BUFFER buf1 = {image_bytes + 4096, 0, NULL};
	buf1.buffer = (uint8_t*)malloc(buf1.buf_size);
	uint32_t written1 = write_linear_dng(&img, &buf1);
	CHECK(written1 > image_bytes && written1 == buf1.data_size, "write_linear_dng wrote the file");
	CHECK(offsets_ok(&buf1), "write_linear_dng: values on even offsets, inside the file, ASCII terminated");
	CHECK(save(path1, &buf1), path1);

	/*2. write_dng_header + write_img_data*/
	DNG_HDR* hdr = build_header(width, height, DNG_LITE_WR_NAME);
	CHECK(hdr != NULL, "build_header");
	if (hdr == NULL)
		return failures;
	uint32_t hdr_size = get_dng_hdr_size(hdr);
	DATA_BUFFER buf2 = {hdr_size + image_bytes, 0, NULL};
	buf2.buffer = (uint8_t*)malloc(buf2.buf_size);
	uint32_t hdr_written = write_dng_header(hdr, &buf2);
	uint32_t img_written = write_img_data(&img, &buf2);
	CHECK(hdr_written == hdr_size && img_written == image_bytes, "write_dng_header + write_img_data wrote the file");
	CHECK(offsets_ok(&buf2), "header from a tag list: values on even offsets, inside the file, ASCII terminated");
	CHECK(save(path2, &buf2), path2);
	CHECK(buf1.data_size == buf2.data_size && memcmp(buf1.buffer, buf2.buffer, buf1.data_size) == 0,
	      "the two methods write identical files");

	/*An odd length name: its value needs a pad byte, and the image must still land where StripOffsets says*/
	free_header(hdr);
	hdr = build_header(width, height, "Odd");      /*4 bytes with the NUL: fits in the tag*/
	DATA_BUFFER buf3 = {get_dng_hdr_size(hdr) + image_bytes, 0, NULL};
	buf3.buffer = (uint8_t*)malloc(buf3.buf_size);
	write_dng_header(hdr, &buf3);
	write_img_data(&img, &buf3);
	CHECK(offsets_ok(&buf3), "4 byte ASCII value stored in the tag");
	free_header(hdr);
	hdr = build_header(width, height, "Odd name");  /*9 bytes with the NUL: padded to 10*/
	DATA_BUFFER buf4 = {get_dng_hdr_size(hdr) + image_bytes, 0, NULL};
	buf4.buffer = (uint8_t*)malloc(buf4.buf_size);
	write_dng_header(hdr, &buf4);
	write_img_data(&img, &buf4);
	uint32_t strip = 0;
	for (i = 0; i < NUM_TAGS; i++)
		if (hdr->ifd_data.ifd_block.ifd_tags[i].tagId == TIFF_StripOffsets)
			strip = hdr->ifd_data.ifd_block.ifd_tags[i].dataOffset;
	CHECK(offsets_ok(&buf4) && strip == buf4.data_size - image_bytes && (strip & 1u) == 0,
	      "9 byte ASCII value padded: later values and the image stay on even offsets");
	free_header(hdr);

	/*Error cases*/
	IMAGE_DATA mono = img;
	mono.depth = 1;
	DATA_BUFFER buf5 = {image_bytes + 4096, 0, buf1.buffer};
	CHECK(write_linear_dng(&mono, &buf5) == 0, "write_linear_dng refuses a 1 plane image");
	DATA_BUFFER small = {image_bytes, 0, buf1.buffer};
	CHECK(write_linear_dng(&img, &small) == 0 && small.data_size == 0, "write_linear_dng refuses a buffer that is too small");

	free(buf1.buffer); free(buf2.buffer); free(buf3.buffer); free(buf4.buffer); free(pixels);
	printf("%d failure(s)\n", failures);
	return failures;
}
