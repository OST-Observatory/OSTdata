"""FITS thumbnails: block averaging before the stretch and the pixel limit."""
import shutil
import tempfile
from io import BytesIO
from pathlib import Path

import numpy as np
from astropy.io import fits
from django.conf import settings
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APITestCase

from obs_run.models import DataFile, ObservationRun
from obs_run.sky_view import reduce_image


class ReduceImageTest(TestCase):
    def test_integer_blocks_are_averaged_and_edges_cropped(self):
        data = np.arange(10 * 7, dtype=np.uint16).reshape(7, 10)
        reduced = reduce_image(data, max_dim=3)  # k = 10 // 3 = 3: 2 x 3 blocks, last row/column cropped
        self.assertEqual(reduced.dtype, np.float32)
        self.assertEqual(reduced.shape, (2, 3))
        self.assertAlmostEqual(float(reduced[0, 0]), float(data[:3, :3].mean()))

    def test_nan_blocks_ignore_missing_pixels(self):
        data = np.ones((4, 4), dtype=np.float32)
        data[0, 0] = np.nan
        data[2:, 2:] = np.nan
        reduced = reduce_image(data, max_dim=2)
        self.assertEqual(float(reduced[0, 0]), 1.0)
        self.assertTrue(np.isnan(reduced[1, 1]))

    def test_small_images_are_kept(self):
        data = np.zeros((40, 30), dtype=np.int16)
        self.assertEqual(reduce_image(data, max_dim=512).shape, (40, 30))


class FitsThumbnailApiTest(APITestCase):
    def setUp(self):
        root = Path(settings.DATA_DIRECTORY)
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(dir=root))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        rng = np.random.default_rng(3)
        data = rng.normal(1000, 20, (1200, 1800)).astype(np.uint16)
        path = self.tmp / 'frame.fits'
        fits.PrimaryHDU(data).writeto(path)
        run = ObservationRun.objects.create(name='2024-10-15', is_public=True)
        self.datafile = DataFile.objects.create(observation_run=run, datafile=str(path), file_type='FITS')
        self.url = f'/api/runs/datafiles/{self.datafile.pk}/thumbnail/'

    def test_large_frame_gives_thumbnail_of_requested_size(self):
        response = self.client.get(self.url, {'w': 256})
        self.assertEqual(response.status_code, 200)
        image = Image.open(BytesIO(response.content))
        self.assertEqual(max(image.size), 256)

    @override_settings(THUMBNAIL_MAX_PIXELS=1_000_000)
    def test_pixel_limit_still_protects_the_server(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'detail': 'Image too large for thumbnail'})
