"""Sky FOV plot: constellation lines/labels and RA wrap-around (obs_run.plotting)."""
from contextlib import nullcontext
from unittest import mock

import pandas as pd
from bokeh.models import CustomJSTickFormatter, LabelSet, MultiLine, Scatter
from django.test import SimpleTestCase

from obs_run import plotting
from obs_run.plotting import _try_load_constellation_lines, _unwrap_ra, plot_sky_fov_with_constellations


def _fake_hipparcos(rows):
    """Patch the Hipparcos download with a tiny catalogue: rows of (ra_deg, dec_deg, magnitude)."""
    df = pd.DataFrame(rows, columns=['ra_degrees', 'dec_degrees', 'magnitude'])
    return mock.patch.multiple(
        plotting,
        load=mock.Mock(open=mock.Mock(return_value=nullcontext(None))),
        hipparcos=mock.Mock(URL='hip_main.dat', load_dataframe=mock.Mock(return_value=df)),
    )


def _label_names(fig):
    names = []
    for item in fig.center:
        if isinstance(item, LabelSet):
            names.extend(item.source.data['name'])
    return names


def _glyphs(fig, glyph_type):
    return [r for r in fig.renderers if isinstance(getattr(r, 'glyph', None), glyph_type)]


class UnwrapRaTests(SimpleTestCase):
    def test_maps_into_window_around_centre(self):
        self.assertAlmostEqual(_unwrap_ra(-52.5, 307.5), 307.5)   # GeoJSON longitude -> RA
        self.assertAlmostEqual(_unwrap_ra(359.5, 1.0), -0.5)      # across RA 0 seen from RA 1
        self.assertAlmostEqual(_unwrap_ra(0.5, 359.0), 360.5)     # across RA 0 seen from RA 359
        self.assertAlmostEqual(_unwrap_ra(84.0, 84.0), 84.0)

    def test_works_on_series(self):
        out = _unwrap_ra(pd.Series([359.0, 1.0, 181.0]), 0.0)
        self.assertEqual(list(out), [-1.0, 1.0, -179.0])


class ConstellationDataTests(SimpleTestCase):
    def test_lines_and_labels_load(self):
        segments, labels = _try_load_constellation_lines()
        self.assertGreater(len(segments), 500)
        self.assertGreaterEqual(len(labels), 88)  # all IAU constellations
        self.assertIn('Orion', [name for _, _, name in labels])


class SkyFovConstellationTests(SimpleTestCase):
    def test_labels_shown_when_zoomed_out(self):
        with _fake_hipparcos([(84.0, 0.0, 2.0)]):
            fig = plot_sky_fov_with_constellations(84.0, 0.0, 4.0, 3.0, scale=12.0, show_constellations=True)
        self.assertIn('Orion', _label_names(fig))
        self.assertTrue(_glyphs(fig, MultiLine))

    def test_no_labels_when_zoomed_in(self):
        with _fake_hipparcos([(84.0, 0.0, 2.0)]):
            fig = plot_sky_fov_with_constellations(84.0, 0.0, 4.0, 3.0, scale=8.0, show_constellations=True)
        self.assertEqual(_label_names(fig), [])

    def test_ra_above_180_gets_lines_and_label(self):
        # Cygnus (RA ~ 310) is stored with negative longitudes in the GeoJSON files
        with _fake_hipparcos([(310.0, 42.0, 1.3)]):
            fig = plot_sky_fov_with_constellations(307.5, 45.0, 3.0, 3.0, scale=12.0, show_constellations=True)
        self.assertIn('Cygnus', _label_names(fig))
        lines = _glyphs(fig, MultiLine)
        self.assertTrue(lines)
        xs = [x for seg in lines[0].data_source.data['xs'] for x in seg]
        self.assertTrue(all(280.0 <= x <= 335.0 for x in xs), xs)

    def test_window_across_ra_zero(self):
        stars = [(359.5, 0.0, 3.0), (0.5, 0.0, 3.0), (180.0, 0.0, 3.0)]
        with _fake_hipparcos(stars):
            fig = plot_sky_fov_with_constellations(1.0, 0.0, 2.0, 2.0, scale=8.0, show_constellations=True)
        scatter = _glyphs(fig, Scatter)[0]
        self.assertEqual(sorted(scatter.data_source.data['x']), [-0.5, 0.5])
        self.assertIsInstance(fig.below[0].formatter, CustomJSTickFormatter)

    def test_no_wrap_formatter_inside_range(self):
        with _fake_hipparcos([(84.0, 0.0, 2.0)]):
            fig = plot_sky_fov_with_constellations(84.0, 0.0, 4.0, 3.0, scale=8.0)
        self.assertNotIsInstance(fig.below[0].formatter, CustomJSTickFormatter)
