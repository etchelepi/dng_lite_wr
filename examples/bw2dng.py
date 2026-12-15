import os,sys
import cv2
import numpy as np
import argparse
import rawpy
from pathlib import Path
import glob


#The dng_lite_wr DNG writer
import dng_lite_wr as dl

idenity_mat = np.array([[1, 0 , 0],
                        [0, 1 , 0],
                        [0, 0 , 1]])
                        
srgb_2_XYZ      = np.array([    [0.4124564 ,0.3575761 ,0.1804375],
                                [0.2126729 ,0.7151522 ,0.0721750],
                                [0.0193339 ,0.1191920 ,0.9503041] ])
   
XYZ_2_srgb      = np.linalg.inv(srgb_2_XYZ)
  

D65_2_D50_brad  = np.array([    [ 1.0478112,  0.0228866, -0.0501270],
                                [ 0.0295424,  0.9904844, -0.0170491],
                                [-0.0092345,  0.0150436,  0.7521316]])
   
inv_mat = np.array([[-1, 0 , 0],
                        [0, -1 , 0],
                        [0, 0 , -1]])
                        
scale_16_bit = ((2**16)-1)
scale_14_bit = (((2**14) - 1)) #Mid Gray
scale_13_bit = (((2**13) - 1)) #Mid Gray

# ############################################################################# 
# LUT to apply the sRGB transfer Function
def sRGB_gamma_corr (x):
    if(x <= 0.0031308):
        y = x * 12.92
    else:
        y = ((1.055 * (x**(1/2.4)))) - 0.055
    
    return y
    
def sRGB_linear_corr (c):
    if(c <= 0.04045):
        cl = c/12.92
    else:
        cl =  ((c + 0.055)/1.055)**2.4
    
    return cl
    
def BGRify_RGB_mat(rgb_mat):
    bgr_to_xyz = rgb_mat[:, [2, 1, 0]]
    return bgr_to_xyz
    
def scale_img(img, long_edge):
    if(img.shape[0] > img.shape[1]):
        new_width   = long_edge
        new_height  = int(long_edge*(img.shape[1]/img.shape[0]))
    else:
        new_height  = long_edge
        new_width   = int(long_edge*(img.shape[1]/img.shape[0]))
        
    return cv2.resize(img, (new_width, new_height))


def mat_3x1_2_3x3(mat):
    new_mat = np.zeros((3,3))
    new_mat[0,0] = mat[0]/mat[1]
    new_mat[1,1] = mat[1]/mat[1]
    new_mat[2,2] = mat[2]/mat[1]
    
    return new_mat
    
    
#Display a Normalized Img in RGB format
def disp_norm_rgb(img,title="Unset",pause=True):
    
    gamma_corr_v    = np.vectorize(sRGB_gamma_corr)
    scaled_img      = scale_img(cv2.cvtColor(img.astype(np.float32), cv2.COLOR_RGB2BGR),1000)
    
    #adj_img         = adj_per_color_chn(scaled_img)
    
    #Lets Undo it.
    
    disp_img        = gamma_corr_v(scaled_img) * 255
    cv2.imshow(title, disp_img.astype(np.uint8))
    
    if(pause):
        cv2.waitKey(0)   
        cv2.destroyAllWindows()

def norm_range_float(img):
    
    normalized_array = (img - img.min()) / (img.max() - img.min())
    return normalized_array
    
def stretch_range(img):
    
    #This approach just shifts
    
    bot = np.percentile(img,0.5)
    
    if(bot > 127):
    
        rtn_img = img - (bot - 127)
        rtn_img[rtn_img < 0] = 0
    else:
        rtn_img = img
        
    mid = np.percentile(rtn_img,50)
    top = np.percentile(rtn_img,99.5)
    
    top_scale = (scale_16_bit-256)/top
    rtn_img = rtn_img * top_scale
    
    rtn_img[rtn_img > scale_16_bit] = scale_16_bit
    

    return rtn_img 
    
    
def per_chn_normalize(img):

    rtn_img = img

    for i in range(0,3):
        img_slice = rtn_img[:,:,i]
        
        top     = np.percentile(img_slice,99)
        mid     = np.percentile(img_slice,50)
        bottom  = np.percentile(img_slice,1)
        
        rtn_img[:,:,i] = stretch_range(img_slice) *0.5

    return rtn_img.astype(np.uint16)
    
    
""" -------------------------------------------------------------------------------- 
#   RAW to RGB and RGB to RAW Functions
#   Done as a single matrix transformation to reduce computation load
"""

def raw_color_2_rgb(img,xyz_2_cam,wb):
    #Transforms
    wb_matrix           = np.diag(wb)
    ccm                 = np.dot(xyz_2_cam,XYZ_2_srgb)
    brad_apt_ccm        = np.matmul(D65_2_D50_brad, ccm)
    #Bradford * CCM * WB_matrix
    wb_brad_apt_ccm     = np.matmul(brad_apt_ccm, wb_matrix)
    
    return np.matmul(img, wb_brad_apt_ccm.T)
   

def rgb_2_raw_color(img,xyz_2_cam,wb):
    
    wb_matrix           = np.diag(wb)
    ccm                 = np.dot(xyz_2_cam,XYZ_2_srgb)
    brad_apt_ccm        = np.matmul(D65_2_D50_brad, ccm)
    #Bradford * CCM * WB_matrix
    wb_brad_apt_ccm     = np.matmul(brad_apt_ccm, wb_matrix)
    inv_wb_brad_apt_ccm = np.linalg.inv(wb_brad_apt_ccm)
    
    #print(np.matmul(wb_brad_apt_ccm,inv_wb_brad_apt_ccm) ) #Sanity Check
    
    return np.matmul(img,inv_wb_brad_apt_ccm.T) 
    
""" -------------------------------------------------------------------------------- 
"""

#For BW processing we convert the Data into RGB with the correct WB corrections.   
def raw_2_bw_proc(raw_img,xyz_2_cam,wb):

    norm_img            = (raw_img/scale_16_bit)
    
    rgb_img             = raw_color_2_rgb(norm_img,xyz_2_cam,wb)
    
    gray_w              = rgb_img.shape[1]
    gray_h              = rgb_img.shape[0]
    
    gray_img            = np.zeros((gray_h,gray_w))
    
    gray_img            = rgb_img[:,:,0] + rgb_img[:,:,1] + rgb_img[:,:,2]
    
    gray_img            = 1.0 - norm_range_float(gray_img)
    
    #Now we need to remove the film base
    sample_window_size = int(np.min([gray_w,gray_h]) * .33)
    
    gray_w_offs = int((gray_w - sample_window_size)/2)
    gray_h_offs = int((gray_h - sample_window_size)/2)
    
    window = gray_img[gray_h_offs:gray_h_offs+sample_window_size,gray_w_offs:gray_w_offs+sample_window_size]
    
    img_white = np.max(gray_img)
    img_black = np.min(gray_img)
    
    win_white = np.max(window)
    win_black = np.min(window)
    
    target_white = ((img_white-win_white) / 4) + win_white
    target_black = ((img_black-win_black) / 4) + win_black
    
    # target_white = win_white
    # target_black = win_black
    
    print(target_white,target_black)
    
    print(sample_window_size)
    
    print("Full Image:   %10d %10d" % (img_black*scale_16_bit,img_white*scale_16_bit))
    print("Window Image: %10d %10d" % (win_black*scale_16_bit,win_white*scale_16_bit))
    print("Target Image: %10d %10d" % (target_black*scale_16_bit,target_white*scale_16_bit))
    
    
    gray_img = ((gray_img - target_black) / (target_white - target_black))*0.9
    gray_img[gray_img < 0] = 0
    gray_img[gray_img > 1.0] = 1
    
    
    #raw_img             = rgb_2_raw_color(rgb_img,xyz_2_cam,wb)
    
    disp_norm_rgb(norm_range_float(gray_img),"rgb_img",True)
    
    return norm_range_float(gray_img)
    
    
    
def raw2_dng(raw_path):
    IFD_LIST = dl.get_ref_ifd_list()
    
    raw                 = rawpy.imread(raw_path)
    #rgb_proc            = cv2.flip(raw.postprocess(gamma=(1,1),exp_shift = 2,exp_preserve_highlights =1.0, half_size=True, no_auto_bright=True, use_camera_wb = False, use_auto_wb  = True,output_color=rawpy.ColorSpace.raw,output_bps=16),0)
    raw_proc            = cv2.flip(raw.postprocess(gamma=(1,1), no_auto_scale = True, half_size=False, no_auto_bright=True, use_camera_wb = False, user_wb=(1,1,1,1),use_auto_wb  = False,output_color=rawpy.ColorSpace.raw,output_bps=16),0)
    
    
    matix               = raw.rgb_xyz_matrix
    wb                  = np.array(raw.camera_whitebalance)/raw.camera_whitebalance[1]
    
    raw_data            = raw_proc #- raw.black_level_per_channel[0]
    print(np.min(raw_data),np.max(raw_data))
    
    bw_img           = raw_2_bw_proc(raw_data,matix[:3,:3],wb[0:3]) 
    
    
    # rgb_proc_inv       = scale_16_bit - rgb_proc
    # rgb_proc_inv       = per_chn_normalize(rgb_proc_inv) 
    
    
    # rgb_proc_inv_gray   = cv2.cvtColor(rgb_proc_inv, cv2.COLOR_RGB2GRAY)

    
    #Populate Our Refrence Data
    img_data            = bw_img * scale_16_bit
    height,width = img_data.shape
    depth        = 1

    sw_str             = dl.DNG_LITE_WR_NAME
    model_str          = dl.DNG_LITE_WR_NAME
    bitdepth           = 16
    
    
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_BitsPerSample)][3]           = 16 
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_BitsPerSample)][2]           = 1 
    
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_ImageWidth)][3]              = width 
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_ImageLength)][3]             = height
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_SamplesPerPixel)][3]         = depth   
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_RowsPerStrip)][3]            = height   
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_StripByteCounts)][3]         = width * height * depth * int(bitdepth / 8) #imageStripByteCount   
        
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_softwareOffset)][2]          = len(sw_str) + 1  
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.TIFF_softwareOffset)][3]          = sw_str  

    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_UniqueCameraModel)][2]        = len(model_str) + 1  
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_UniqueCameraModel)][3]        = model_str     
    
    
    #sRGB_to_cam = np.dot(matix[0:3,0:3],srgb_XYZ_mat)
    #cam_to_sRGB = np.linalg.inv(sRGB_to_cam)
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_ColorMatrix1)][2]             = 3
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_ColorMatrix1)][3]             = np.array([0.9642,1.0000,0.8249])
    
    #One plane, so one AsShotNeutral value (the reference list has 3, for colour). dng_lite_wr.validate FAILs a mono DNG with 3
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_AsShotNeutral)][2]            = 1
    IFD_LIST[dl.get_tag_index(IFD_LIST,dl.DNG_AsShotNeutral)][3]            = np.array([1.0])
    
    
    out_img_path = Path(raw_path).stem + "_bw_inv.dng"
    
    dl.img_to_dng(img_data.astype(np.uint16),IFD_LIST,out_img_path)
    
    #print(dl.get_ref_ifd_list())

# #############################################################################
# https://www.numbercrunch.de/blog/2020/12/from-numbers-to-images-raw-image-processing-with-python/
def main():
    """ MAIN
    """

    #Get Arguments
    parser = argparse.ArgumentParser()
    parser.add_argument('--img','-i',required=True,help='Input Img')

    args = vars(parser.parse_args())
    
    
    files = glob.glob(args["img"])
    
    for f in files:
        if(os.path.isfile(f)):
            print("processing:", f)
            raw2_dng(f)

    

    
if __name__ == '__main__':
    sys.exit(main())