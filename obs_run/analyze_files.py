import logging

from .analyze_fits_header import FitsHeaderUnreadable, analyze_fits
from .analyze_image_and_video_header import analyze_image, analyze_ser, analyze_video

logger = logging.getLogger(__name__)

############################################################################


def set_file_info(datafile):
    """
        Extract information from the data file and add those to the DataFile
        model

        Parameters
        ----------
        datafile        : `obs_run.models.DataFile` object
            DataFile instance

        # pk             : integer`
        #     ID of the DataFile model
    """
    #   File type
    file_type = datafile.file_type

    if file_type == 'FITS':
        #   Analyze FITS; not readable: keep the stored values (e.g. storage not mounted)
        try:
            analyze_fits(datafile)
        except FitsHeaderUnreadable as e:
            logger.warning('FITS header not readable, stored values kept: %s', e)

    elif file_type in ['JPG', 'CR2', 'TIFF']:
        #   Analyze image files
        analyze_image(datafile)

    elif file_type == 'SER':
        #   Analyze SER video files
        analyze_ser(datafile)

    elif file_type in ['AVI', 'MOV']:
        #   Analyze generic video files (minimal metadata)
        analyze_video(datafile)

