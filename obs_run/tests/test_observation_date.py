"""Observation time of data files: unknown (-1, '') instead of placeholder dates (1858, 2000) when the
file has no usable time, and placeholder times never become an object's first observation."""
import tempfile
from types import SimpleNamespace
from unittest import mock

from astropy.io import fits
from astropy.time import Time
from django.test import SimpleTestCase

from obs_run.analyze_fits_header import UNKNOWN_HJD, extract_fits_header_info
from obs_run.analyze_image_and_video_header import analyze_image, analyze_video
from utilities import update_first_hjd


def _header(**cards):
    header = fits.Header()
    for key, value in cards.items():
        header[key] = value
    return header


def _time(header):
    info = extract_fits_header_info(header)
    return info['hjd'], info['obs_date']


class FitsObservationTimeTest(SimpleTestCase):
    def test_no_time_is_unknown(self):
        self.assertEqual(_time(_header()), (UNKNOWN_HJD, ''))

    def test_date_obs(self):
        hjd, obs_date = _time(_header(**{'DATE-OBS': '2024-05-01T22:30:00.5'}))
        self.assertAlmostEqual(hjd, Time('2024-05-01T22:30:00.5').jd)
        self.assertEqual(obs_date, '2024-05-01 22:30:00.5')

    def test_date_obs_with_separate_ut(self):
        hjd, obs_date = _time(_header(**{'DATE-OBS': '2024-05-01', 'UT': '22:30:00'}))
        self.assertAlmostEqual(hjd, Time('2024-05-01T22:30:00').jd)
        self.assertEqual(obs_date, '2024-05-01')

    def test_date_only_is_midnight(self):
        # Formerly no time at all (1858); the date is known, so it is kept with day precision
        hjd, obs_date = _time(_header(**{'DATE-OBS': '2024-05-01'}))
        self.assertAlmostEqual(hjd, Time('2024-05-01T00:00:00').jd)
        self.assertEqual(obs_date, '2024-05-01')

    def test_unreadable_date_obs(self):
        hjd, obs_date = _time(_header(**{'DATE-OBS': '2000-00-00'}))
        self.assertEqual(hjd, UNKNOWN_HJD)
        self.assertEqual(obs_date, '2000-00-00')

    def test_julian_date_keywords_without_date_obs(self):
        jd = Time('2024-05-01T22:30:00').jd
        for cards in ({'HJD': jd}, {'BJD': jd}, {'MJD': jd - 2400000.5}):
            with self.subTest(cards=cards):
                hjd, obs_date = _time(_header(**cards))
                self.assertAlmostEqual(hjd, jd, places=6)
                self.assertTrue(obs_date.startswith('2024-05-01 22:30:00'), obs_date)


def _datafile(path):
    return SimpleNamespace(datafile=path, file_type='JPG', exposure_type='UK', exposure_type_override=False,
                           save=mock.Mock())


class ImageAndVideoObservationTimeTest(SimpleTestCase):
    def test_image_without_exif_date(self):
        with tempfile.NamedTemporaryFile(suffix='.jpg') as f, \
                mock.patch('obs_run.analyze_image_and_video_header.exifread.process_file', return_value={}):
            datafile = _datafile(f.name)
            analyze_image(datafile)
        self.assertEqual((datafile.hjd, datafile.obs_date), (UNKNOWN_HJD, ''))
        datafile.save.assert_called_once()

    def test_image_exif_date_local_time_to_utc(self):
        tags = {'EXIF DateTimeOriginal': SimpleNamespace(values='2024:07:01 23:30:00')}
        with tempfile.NamedTemporaryFile(suffix='.jpg') as f, \
                mock.patch('obs_run.analyze_image_and_video_header.exifread.process_file', return_value=tags):
            datafile = _datafile(f.name)
            analyze_image(datafile)
        self.assertEqual(datafile.obs_date, '2024-07-01 21:30:00')
        self.assertAlmostEqual(datafile.hjd, Time('2024-07-01T21:30:00').jd)

    def test_video_without_mtime(self):
        datafile = _datafile('/nonexistent/video.avi')
        with mock.patch('obs_run.analyze_image_and_video_header.video_frame_size', return_value=(-1, -1)):
            analyze_video(datafile)
        self.assertEqual((datafile.hjd, datafile.obs_date), (UNKNOWN_HJD, ''))


class FirstHjdTest(SimpleTestCase):
    VALID = Time('2024-05-01T22:30:00').jd

    def _obj(self, first_hjd, override=False):
        return SimpleNamespace(first_hjd=first_hjd, first_hjd_override=override)

    def test_placeholder_times_are_ignored(self):
        for hjd in (UNKNOWN_HJD, 0., 2400000., Time('2000-01-01T00:00:00').jd):
            with self.subTest(hjd=hjd):
                obj = self._obj(0.)
                self.assertFalse(update_first_hjd(obj, hjd))
                self.assertEqual(obj.first_hjd, 0.)

    def test_unset_or_placeholder_first_hjd_is_replaced(self):
        for first_hjd in (0., -1., 2400000.):
            with self.subTest(first_hjd=first_hjd):
                obj = self._obj(first_hjd)
                self.assertTrue(update_first_hjd(obj, self.VALID))
                self.assertEqual(obj.first_hjd, self.VALID)

    def test_only_earlier_times_replace(self):
        obj = self._obj(self.VALID)
        self.assertFalse(update_first_hjd(obj, self.VALID + 1))
        self.assertTrue(update_first_hjd(obj, self.VALID - 1))
        self.assertEqual(obj.first_hjd, self.VALID - 1)

    def test_override_is_respected(self):
        obj = self._obj(2400000., override=True)
        self.assertFalse(update_first_hjd(obj, self.VALID))
        self.assertEqual(obj.first_hjd, 2400000.)
