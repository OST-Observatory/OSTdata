import logging
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from astropy.coordinates.angles import Angle
from astropy.io import fits
from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

# from users.models import get_sentinel_user
from tags.models import Tag

from .analyze_files import set_file_info
from .analyze_fits_header import canonical_instrument
from .exposure_type import effective_exposure_type as _effective_exposure_type
from .exposure_type import name_rule_exposure_type
from .filter_names import normalize_filter
from .image_quality import NOT_CHECKED as QUALITY_NOT_CHECKED
from .image_quality import QUALITY_FLAG_CHOICES

if TYPE_CHECKING:
    from django.db.models.fields.related_descriptors import RelatedManager
    from django.db.models.manager import Manager

logger = logging.getLogger(__name__)

############################################################################


class ObservationRun(models.Model):
    #   Name, unique: one run per run directory (merge_duplicate_runs merges older duplicates)
    name = models.CharField(max_length=200, unique=True)

    #   Rights management
    is_public = models.BooleanField(default=True)

    readonly_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='readonly_run',
        blank=True,
    )
    readwrite_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='readwrite_run',
        blank=True,
    )
    managers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='managed_run',
        blank=True,
    )

    #   Data reduction status
    PARTLY_REDUCED = 'PR'
    FULLY_REDUCED = 'FR'
    REDUCTION_FAILED = 'ER'
    NEW = 'NE'
    REDUCTION_STATUS_CHOICES = (
        (PARTLY_REDUCED, 'Partly reduced'),
        (FULLY_REDUCED, 'Fully reduced'),
        (REDUCTION_FAILED, 'Reduction error'),
        (NEW, 'New')
    )
    reduction_status = models.CharField(
        max_length=2,
        choices=REDUCTION_STATUS_CHOICES,
        default=NEW,
    )

    #   Observation type
    photometry = models.BooleanField(default=False)
    spectroscopy = models.BooleanField(default=False)

    #   Julian date of the middle of the observation
    mid_observation_jd = models.FloatField(default=0)

    #   Field to add notes etc.
    note = models.TextField(default='', blank=True)

    #   Tags
    # tags = models.ManyToManyField(Tag, related_name='runs', blank=True)
    tags = models.ManyToManyField(Tag, blank=True)

    #   Override flags to prevent automatic tasks from overwriting user changes
    name_override = models.BooleanField(default=False)
    is_public_override = models.BooleanField(default=False)
    reduction_status_override = models.BooleanField(default=False)
    photometry_override = models.BooleanField(default=False)
    spectroscopy_override = models.BooleanField(default=False)
    note_override = models.BooleanField(default=False)
    mid_observation_jd_override = models.BooleanField(default=False)

    #   SIMBAD auxiliary objects in the field (computed on demand, cached on run)
    AUX_STATUS_PENDING = 'pending'
    AUX_STATUS_READY = 'ready'
    AUX_STATUS_ERROR = 'error'
    AUX_STATUS_CHOICES = (
        (AUX_STATUS_PENDING, 'Pending'),
        (AUX_STATUS_READY, 'Ready'),
        (AUX_STATUS_ERROR, 'Error'),
    )
    aux_objects = models.JSONField(default=list, blank=True)
    aux_objects_meta = models.JSONField(default=dict, blank=True)
    aux_objects_status = models.CharField(
        max_length=16,
        choices=AUX_STATUS_CHOICES,
        blank=True,
        default='',
    )
    aux_objects_error = models.TextField(blank=True, default='')
    aux_objects_computed_at = models.DateTimeField(null=True, blank=True)
    aux_objects_started_at = models.DateTimeField(null=True, blank=True)

    #   Bookkeeping
    if TYPE_CHECKING:
        history: Manager[Any]
        # Reverse FK from DataFile.observation_run
        datafile_set: RelatedManager["DataFile"]
    else:
        history = HistoricalRecords()

    # added_on      = models.DateTimeField(auto_now_add=True)
    # last_modified = models.DateTimeField(auto_now=True)
    # added_by      = models.ForeignKey(
    #     settings.AUTH_USER_MODEL,
    #     on_delete=models.SET(get_sentinel_user),
    #     null=True,
    #     # related_name='added_run',
    # )

    #   String representation of self
    def __str__(self):
        return self.name

    class Meta:
        indexes = [
            models.Index(fields=['mid_observation_jd'], name='run_mid_jd_idx'),
            models.Index(fields=['reduction_status'], name='run_red_status_idx'),
            models.Index(fields=['is_public'], name='run_is_public_idx'),
        ]


SPECTROGRAPH_CHOICES = (
    ('D', 'DADOS'),
    ('B', 'BACHES'),
    ('E', 'EINSTEIN_TOWER'),
    ('U', 'UVEX'),
    ('N', 'NONE'),
)


class DataFile(models.Model):
    """
    Super class for any file that contains data.
    """
    #   DataFile belongs to an observation run and is deleted when the
    #   observation run is deleted.
    observation_run = models.ForeignKey(
        ObservationRun,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )

    #   The file
    datafile = models.FilePathField(max_length=150)

    #   File metadata for reconciliation and integrity
    file_size = models.BigIntegerField(default=0)
    content_hash = models.CharField(max_length=64, default='', db_index=True)

    #   File type (FITS, CR2, ...)
    file_type = models.CharField(max_length=50, default='')

    #   Exposure type
    BIAS = 'BI'
    DARK = 'DA'
    FLAT = 'FL'
    LIGHT = 'LI'
    WAVE = 'WA'
    UNKNOWN = 'UK'
    EXPOSURE_TYPE_POSSIBILITIES = (
        (BIAS, 'Bias'),
        (DARK, 'Dark'),
        (FLAT, 'Flat'),
        (LIGHT, 'Light'),
        (WAVE, 'Arc Frame'),
        (UNKNOWN, 'Unknown'),
    )
    exposure_type = models.CharField(
        max_length=2,
        choices=EXPOSURE_TYPE_POSSIBILITIES,
        default=UNKNOWN,
    )

    #   Name rule (obs_run/exposure_type.py): 'WA' for arc lamp names in file name or OBJECT when the header
    #   says light/unknown; kept in sync in save(); ranks above header and ML, below the user label
    exposure_type_rule = models.CharField(max_length=2, choices=EXPOSURE_TYPE_POSSIBILITIES, default='', blank=True)

    #   ML-based exposure type classification
    exposure_type_ml = models.CharField(
        max_length=2,
        choices=EXPOSURE_TYPE_POSSIBILITIES,
        default=UNKNOWN,
        blank=True,
        null=True,
        help_text='Exposure type determined by ML classification model',
    )
    exposure_type_ml_confidence = models.FloatField(
        default=None,
        blank=True,
        null=True,
        help_text='Confidence score from ML classification (0.0-1.0)',
    )
    #   Raw classifier output: best class also when abstaining (e.g. 'spectrum_dados') and the
    #   spectrograph of the predicted class before the constraints of obs_run/spectrograph.py
    ml_top_class = models.CharField(max_length=40, default='', blank=True)
    spectrograph_ml = models.CharField(max_length=1, choices=SPECTROGRAPH_CHOICES, null=True, blank=True)
    exposure_type_ml_abstained = models.BooleanField(
        default=False,
        help_text='Whether the ML model abstained (returned unknown)',
    )

    #   User-set exposure type
    exposure_type_user = models.CharField(
        max_length=2,
        choices=EXPOSURE_TYPE_POSSIBILITIES,
        default=None,
        blank=True,
        null=True,
        help_text='Exposure type manually set by user',
    )
    exposure_type_user_override = models.BooleanField(
        default=False,
        help_text='Override flag to prevent automatic updates to user-set exposure type',
    )

    #   Spectroscopy?
    spectroscopy = models.BooleanField(default=False)
    spectrograph_possibilities = SPECTROGRAPH_CHOICES
    spectrograph = models.CharField(
        max_length=1,
        choices=spectrograph_possibilities,
        default='N',
    )
    #   Spectrograph from the SPECTRO keyword, only for files written by OST_OCS (SWCREATE 'OST_OCS ...'),
    #   whose headers are reliable; None for other files. Takes precedence over classifier and heuristics
    #   (obs_run/spectrograph.py), a manually set spectrograph still wins
    spectrograph_header = models.CharField(
        max_length=1, choices=spectrograph_possibilities, null=True, blank=True,
    )

    #   Telescope and instrument (instrument: raw header value; instrument_normalized: canonical camera
    #   name, kept in sync in save())
    instrument = models.CharField(max_length=50, default='')
    instrument_normalized = models.CharField(max_length=50, default='', blank=True, db_index=True)
    telescope = models.CharField(max_length=50, default='')
    focal_length = models.FloatField(default=-1)

    #   Exposure parameters
    hjd = models.FloatField(default=-1)
    obs_date = models.CharField(max_length=50, default='')
    exptime = models.FloatField(default=-1)
    #   Time and site source (OST header specification v1.1, A41), as written; ''/None if missing.
    #   TIMESRC: 'GNSS-TIMEBOX', 'GNSS-PPS', 'GNSS-NMEA', 'NTP', 'UNSYNC' (free text before v1.1)
    time_source = models.CharField(max_length=20, default='', blank=True, db_index=True)
    #   TIMSYER: estimated systematic error of DATE-OBS in s
    time_error = models.FloatField(null=True, blank=True)
    #   SITESRC: 'PROFILE' or 'GNSS' (mobile setups)
    site_source = models.CharField(max_length=10, default='', blank=True)

    #   Camera parameters (for dark matching)
    ccd_temp = models.FloatField(default=-999)      # sensor temperature in °C
    gain = models.FloatField(default=-1)           
    egain = models.FloatField(default=-1)         
    pedestal = models.IntegerField(default=-1)       
    offset = models.IntegerField(default=-1)       
    readout_mode = models.CharField(max_length=50, default='') 
    #   Filter (FILTER keyword) as written in the header; '' if missing or a placeholder ('**LEER**', '-')
    image_filter = models.CharField(max_length=50, default='', blank=True, db_index=True)
    #   Canonical filter name (obs_run/filter_names.py), kept in sync in save()
    filter_normalized = models.CharField(max_length=50, default='', blank=True, db_index=True)
    binning_x = models.IntegerField(default=1)     
    binning_y = models.IntegerField(default=1)     

    #   Image parameters
    naxis1 = models.FloatField(default=-1)
    naxis2 = models.FloatField(default=-1)
    pixel_size = models.FloatField(default=-1)
    #   One-shot-color (Bayer/RGB) sensor: True/False, None = unknown. Used to tell apart cameras
    #   with the same sensor geometry (FITS: BAYERPAT; SER: ColorID)
    color_sensor = models.BooleanField(null=True, blank=True)

    #   Filed of view
    fov_x = models.FloatField(default=-1)
    fov_y = models.FloatField(default=-1)

    #   Target info
    main_target = models.CharField(max_length=50, default='-')
    header_target_name = models.CharField(max_length=50, default='-')
    ra = models.FloatField(default=-1)
    dec = models.FloatField(default=-1)

    #   Observing conditions
    air_mass = models.FloatField(default=-1)
    #   Ambient temperature in deg C
    ambient_temperature = models.FloatField(default=-1)
    #   Dewpoint in deg C
    dewpoint = models.FloatField(default=-1)
    #   Barometric pressure in hPa
    pressure = models.FloatField(default=-1)
    #   Humidity in %
    humidity = models.FloatField(default=-1)
    #   Wind speed in m/s
    wind_speed = models.FloatField(default=-1)
    #   Wind direction in deg
    wind_direction = models.FloatField(default=-1)

    #   Tags
    # tags = models.ManyToManyField(Tag, related_name='datafile', blank=True)
    tags = models.ManyToManyField(Tag, blank=True)

    #   Bookkeeping
    if TYPE_CHECKING:
        history: Manager[Any]
    else:
        history = HistoricalRecords()

    #   Status
    parameter_status_possibilities = (
        ('FIT', 'FITS'),
        ('CLA', 'CLASSIC_IMAGE_ANALYSIS'),
        ('AIA', 'AI_IMAGE_ANALYSIS'),
    )
    status_parameters = models.CharField(
        max_length=3,
        choices=parameter_status_possibilities,
        default='FIT',
    )

    #   Override flags to prevent automatic tasks from overwriting user changes
    exposure_type_override = models.BooleanField(default=False)
    spectroscopy_override = models.BooleanField(default=False)
    spectrograph_override = models.BooleanField(default=False)
    instrument_override = models.BooleanField(default=False)
    telescope_override = models.BooleanField(default=False)
    status_parameters_override = models.BooleanField(default=False)
    wcs_override = models.BooleanField(default=False)
    #   Target chosen manually (admin link/unlink or API edit): header analysis and object
    #   re-evaluation keep main_target and the object associations
    main_target_override = models.BooleanField(default=False)

    #   File integrity (obs_run/file_check.py): [{'level': 'error'|'warning', 'message': ...}] of the last
    #   check, e.g. truncated files or non-compliant FITS headers; listed on the admin maintenance page
    file_issues = models.JSONField(default=list, blank=True)
    #   Highest level of file_issues ('' = no issues), for filtering and counting
    file_issue_level = models.CharField(max_length=10, default='', blank=True, db_index=True)
    file_issues_checked_at = models.DateTimeField(null=True, blank=True)

    #   Lab course AI notice (obs_run/ai_notice.py): when the AINOTICE keyword was written into the file
    #   (None: not in the file), manual exemption from the admin, last write error
    ai_notice_added_at = models.DateTimeField(null=True, blank=True)
    ai_notice_exempt = models.BooleanField(default=False)
    ai_notice_error = models.CharField(max_length=500, default='', blank=True)

    #   Image quality (obs_run/image_quality.py): over-exposed / empty / unreadable frames
    quality_flag = models.CharField(
        max_length=2, choices=QUALITY_FLAG_CHOICES, default=QUALITY_NOT_CHECKED, db_index=True,
    )
    quality_flag_override = models.BooleanField(default=False)
    saturated_fraction = models.FloatField(null=True, blank=True)
    median_level = models.FloatField(null=True, blank=True)

    #   Plate Solving
    plate_solved = models.BooleanField(default=False)
    plate_solve_attempted_at = models.DateTimeField(null=True, blank=True)
    plate_solve_error = models.TextField(null=True, blank=True)
    plate_solve_tool = models.CharField(max_length=50, null=True, blank=True)
    re_evaluated_after_plate_solve = models.BooleanField(
        default=False,
        help_text='True if re_evaluate_plate_solved_files has processed this file (avoids double evaluation).'
    )

    #   WCS (World Coordinate System) parameters from plate solving
    wcs_ra = models.FloatField(null=True, blank=True)
    wcs_dec = models.FloatField(null=True, blank=True)
    wcs_ra_hms = models.CharField(max_length=20, null=True, blank=True)
    wcs_dec_dms = models.CharField(max_length=20, null=True, blank=True)
    wcs_field_radius = models.FloatField(null=True, blank=True)
    wcs_orientation = models.FloatField(null=True, blank=True)
    wcs_pix_scale = models.FloatField(null=True, blank=True)
    wcs_parity = models.CharField(max_length=20, null=True, blank=True)
    wcs_field_width = models.FloatField(null=True, blank=True)
    wcs_field_height = models.FloatField(null=True, blank=True)
    # FITS WCS parameters
    wcs_cd1_1 = models.FloatField(null=True, blank=True)
    wcs_cd1_2 = models.FloatField(null=True, blank=True)
    wcs_cd2_1 = models.FloatField(null=True, blank=True)
    wcs_cd2_2 = models.FloatField(null=True, blank=True)
    wcs_cdelt1 = models.FloatField(null=True, blank=True)
    wcs_cdelt2 = models.FloatField(null=True, blank=True)
    wcs_crota1 = models.FloatField(null=True, blank=True)
    wcs_crota2 = models.FloatField(null=True, blank=True)
    wcs_crpix1 = models.FloatField(null=True, blank=True)
    wcs_crpix2 = models.FloatField(null=True, blank=True)
    wcs_crval1 = models.FloatField(null=True, blank=True)
    wcs_crval2 = models.FloatField(null=True, blank=True)

    def save(self, *args, **kwargs):
        normalized = canonical_instrument(
            self.instrument, self.naxis1, self.naxis2, self.pixel_size, self.binning_x, self.binning_y,
            self.color_sensor,
        )
        if normalized != self.instrument_normalized:
            self.instrument_normalized = normalized
            update_fields = kwargs.get('update_fields')
            if update_fields is not None and 'instrument_normalized' not in update_fields:
                kwargs['update_fields'] = [*update_fields, 'instrument_normalized']
        name_rule = name_rule_exposure_type(self.exposure_type, self.datafile, self.header_target_name)
        if name_rule != self.exposure_type_rule:
            self.exposure_type_rule = name_rule
            update_fields = kwargs.get('update_fields')
            if update_fields is not None and 'exposure_type_rule' not in update_fields:
                kwargs['update_fields'] = [*update_fields, 'exposure_type_rule']
        filter_normalized = normalize_filter(self.image_filter)
        if filter_normalized != self.filter_normalized:
            self.filter_normalized = filter_normalized
            update_fields = kwargs.get('update_fields')
            if update_fields is not None and 'filter_normalized' not in update_fields:
                kwargs['update_fields'] = [*update_fields, 'filter_normalized']
        super().save(*args, **kwargs)

    #   Get information
    def set_info(self):
        """
            Get information to fill the model
        """
        # return get_file_info(self.pk)
        set_file_info(self)

    #   Get FITS header
    def get_fits_header(self, hdu=0, raise_errors=False):
        """
            Get FITS Header ({} for files that are not FITS).

            raise_errors: re-raise if the file cannot be read (missing, unreadable, broken) instead of
            returning {}. Callers that store values from the header need this: an empty header must not
            overwrite the stored values with defaults.
        """
        try:
            # Only attempt for FITS files
            path = Path(self.datafile)
            ext = path.suffix.lower()
            file_type = (self.file_type or '').upper()
            is_fits = (file_type == 'FITS') or (ext in ['.fits', '.fit', '.fts'])
            if not is_fits:
                return {}

            # Tolerate some malformed headers without spamming logs
            header = fits.getheader(self.datafile, hdu, ignore_missing_simple=True)
            h = OrderedDict()
            #   Sanitize header
            for k, v in header.items():
                if (k != 'comment' and
                        k != 'history' and
                        k != '' and
                        type(v) is not fits.card.Undefined):
                    h[k] = v
        except Exception as e:
            if raise_errors:
                raise
            logger.warning('FITS header of %s not readable: %s', self.datafile, e)
            h = {}
        return h

    #   hms and dms representation for ra and dec
    def ra_hms(self):
        if self.ra != -1:
            try:
                a = Angle(float(self.ra), unit='degree').hms
            except Exception:
                # return self.ra
                return '-'
            return "{:02.0f}:{:02.0f}:{:05.2f}".format(*a)
        else:
            return '-'

    def dec_dms(self):
        if self.ra != -1:
            try:
                a = Angle(float(self.dec), unit='degree').dms
            except Exception:
                # return self.dec
                return '-'
            return "{:+03.0f}:{:02.0f}:{:05.2f}".format(
                a[0],
                abs(a[1]),
                abs(a[2]),
            )
        else:
            return '-'

    #   Effective exposure type based on priority logic
    @property
    def effective_exposure_type(self):
        """
        Effective exposure type combining header, ML and user label.
        Rules: see obs_run/exposure_type.py (setting EXPOSURE_TYPE_EFFECTIVE_RULE).
        """
        return _effective_exposure_type(self.exposure_type, self.exposure_type_ml, self.exposure_type_user,
                                        name_rule=self.exposure_type_rule)

    def get_effective_exposure_type_display(self):
        """
        Get the human-readable label for the effective exposure type.
        """
        effective_type = self.effective_exposure_type
        for code, label in self.EXPOSURE_TYPE_POSSIBILITIES:
            if code == effective_type:
                return label
        return 'Unknown'

    #   String representation of self
    def __str__(self):
        return "{} - {} - {}".format(
            self.file_type,
            self.exposure_type,
            self.obs_date,
        )

    if TYPE_CHECKING:
        from objects.models import Object

        # Reverse of Object.datafiles M2M (basedpyright; django-stubs plugin normally provides this)
        object_set: RelatedManager[Object]
        # FK pk accessor
        observation_run_id: int | None

    class Meta:
        indexes = [
            models.Index(fields=['observation_run'], name='df_run_idx'),
            # First/last file of a run by HJD (run start/end time subqueries of the run list)
            models.Index(fields=['observation_run', 'hjd'], name='df_run_hjd_idx'),
            models.Index(fields=['file_type'], name='df_file_type_idx'),
            models.Index(fields=['exposure_type'], name='df_expo_type_idx'),
            models.Index(fields=['exposure_type_ml'], name='df_expo_type_ml_idx'),
            models.Index(fields=['exposure_type_user'], name='df_expo_type_user_idx'),
            models.Index(fields=['exptime'], name='df_exptime_idx'),
            models.Index(fields=['hjd'], name='df_hjd_idx'),
            models.Index(fields=['instrument'], name='df_instrument_idx'),
            models.Index(fields=['telescope'], name='df_telescope_idx'),
            models.Index(fields=['main_target'], name='df_main_target_idx'),
            models.Index(fields=['ccd_temp'], name='df_ccd_temp_idx'),
            models.Index(fields=['gain'], name='df_gain_idx'),
            models.Index(fields=['egain'], name='df_egain_idx'),
            models.Index(fields=['binning_x', 'binning_y'], name='df_binning_idx'),
        ]
        constraints = [
            # One entry per file (two concurrent ingests of the same file created duplicates)
            models.UniqueConstraint(fields=['datafile'], name='datafile_unique_path'),
        ]


class DownloadJob(models.Model):
    """Background job to prepare ZIP archives of data files.
    Stores minimal state for polling and retrieval.
    """
    STATUS_CHOICES = (
        ('queued', 'Queued'),
        ('running', 'Running'),
        ('done', 'Done'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('expired', 'Expired'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='download_jobs',
    )
    run = models.ForeignKey(
        ObservationRun,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='download_jobs',
    )
    selected_ids = models.JSONField(null=True, blank=True)
    filters = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='queued')
    progress = models.IntegerField(default=0)
    bytes_total = models.BigIntegerField(default=0)
    bytes_done = models.BigIntegerField(default=0)
    file_path = models.CharField(max_length=512, blank=True, default='')
    error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    # SHA-256 hex digest of one-time access token for anonymous jobs (plaintext never stored)
    access_token_hash = models.CharField(max_length=64, blank=True, default='')

    if TYPE_CHECKING:
        # FK pk accessors (django-stubs mypy plugin; basedpyright needs these declared)
        user_id: int | None
        run_id: int | None

    class Meta:
        indexes = [
            models.Index(fields=['status', 'created_at'], name='dljob_status_created_idx'),
            models.Index(fields=['user', 'status'], name='dljob_user_status_idx'),
            models.Index(fields=['access_token_hash'], name='dljob_token_hash_idx'),
        ]

    def __str__(self):
        return f"DownloadJob #{self.pk} ({self.status})"


class SpectrographSuggestion(models.Model):
    """
    Spectrograph suggested by the heuristics in obs_run/spectrograph_heuristics.py for a file without a
    manually set spectrograph. Recomputed as a whole; only files where a heuristic differs are stored.
    """
    datafile = models.OneToOneField(
        DataFile,
        on_delete=models.CASCADE,
        related_name='spectrograph_suggestion',
    )
    #   Majority spectrograph of the file's run (None if no clear majority or equal to the file's value)
    run_majority = models.CharField(
        max_length=1, choices=DataFile.spectrograph_possibilities, null=True, blank=True,
    )
    #   Spectrograph indicated by words in the file path
    path_token = models.CharField(
        max_length=1, choices=DataFile.spectrograph_possibilities, null=True, blank=True,
    )
    computed_at = models.DateTimeField()

    def __str__(self):
        return f"SpectrographSuggestion(datafile={self.datafile_id}, run={self.run_majority}, token={self.path_token})"


class PlateSolveFailure(models.Model):
    """
    A plate solver found no solution for a file (nearby and blind search). Each solver gets one chance
    per file: the automatic plate solving only tries solvers without a failure here. Reset per solver
    in the admin, e.g. after installing a new solver version (obs_run.plate_solving).
    """
    datafile = models.ForeignKey(DataFile, on_delete=models.CASCADE, related_name='plate_solve_failures')
    tool = models.CharField(max_length=50)
    error = models.TextField(blank=True, default='')
    failed_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['datafile', 'tool'], name='plate_solve_failure_unique_tool'),
        ]
        indexes = [models.Index(fields=['tool'], name='psf_tool_idx')]

    def __str__(self):
        return f"PlateSolveFailure(datafile={self.datafile_id}, tool={self.tool})"


class HeuristicReport(models.Model):
    """Latest result of a heuristic evaluation (e.g. spectrograph suggestions), shown in the admin UI."""
    name = models.CharField(max_length=100, unique=True)
    computed_at = models.DateTimeField()
    params = models.JSONField(default=dict)
    data = models.JSONField(default=dict)

    def __str__(self):
        return f"HeuristicReport({self.name}, {self.computed_at:%Y-%m-%d %H:%M})"
