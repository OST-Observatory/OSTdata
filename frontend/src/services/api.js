import { useAuthStore } from '@/store/auth'
import router from '@/router'
import { useNotifyStore } from '@/store/notify'
import { withCsrfIfNeeded, refreshCsrfToken, isUnsafeMethod } from '@/utils/csrf'

const API_BASE_URL = import.meta.env?.VITE_API_BASE || '/api'

async function fetchWithAuth(url, options = {}, retriedCsrf = false) {
  const authStore = useAuthStore()
  const method = (options.method || 'GET').toUpperCase()
  if (isUnsafeMethod(method)) {
    await refreshCsrfToken()
  }
  const headers = withCsrfIfNeeded(method, {
    ...options.headers,
  })

  // Only set Content-Type if not FormData (browser will set it automatically for FormData)
  if (!(options.body instanceof FormData)) {
    if (!headers['Content-Type'] && !headers['content-type']) {
      headers['Content-Type'] = 'application/json'
    }
  }

  // Handle query parameters
  let fullUrl = `${API_BASE_URL}${url}`
  if (options.params) {
    const searchParams = new URLSearchParams()
    const hasLimitProvided = Object.prototype.hasOwnProperty.call(options.params, 'limit')
    Object.entries(options.params).forEach(([key, value]) => {
      if (value !== undefined && value !== null) {
        // Preserve original key; if value is an array, append each entry
        if (Array.isArray(value)) {
          value.forEach((v) => {
            if (v !== undefined && v !== null && v !== '') {
              searchParams.append(key, v)
            }
          })
        } else {
          searchParams.append(key, value)
        }
        // Add compatibility alias when page_size is provided (support both PageNumber and LimitOffset pagination)
        if (key === 'page_size' && !hasLimitProvided) {
          searchParams.append('limit', value)
        }
      }
    })
    const queryString = searchParams.toString()
    if (queryString) {
      fullUrl += `?${queryString}`
    }
  }

  const response = await fetch(fullUrl, {
    ...options,
    headers,
    credentials: 'include', // Include cookies for session authentication
  })

  // Global 401 handling: clear auth and redirect to login
  if (response.status === 401) {
    try {
      await authStore.logout()
    } catch (e) {
      // ignore
    }
    try {
      const path = window?.location?.pathname || '/'
      const search = window?.location?.search || ''
      const hash = window?.location?.hash || ''
      const next = `${path}${search}${hash}`
      if (router.currentRoute.value.path !== '/login') {
        router.push({ path: '/login', query: { next } })
      }
    } catch (e) {
      // Router not available (unlikely); hard redirect
      if (typeof window !== 'undefined') {
        window.location.href = '/login'
      }
    }
    const error = new Error('Unauthorized')
    error.status = 401
    throw error
  }

  const acceptable = Array.isArray(options.acceptableStatus) ? options.acceptableStatus : []
  if (!response.ok && !acceptable.includes(response.status)) {
    let errorDetail = ''
    try {
      const preview = await response.clone().json()
      errorDetail = String(preview?.detail || preview?.error || '')
    } catch {
      // non-JSON body
    }
    if (
      response.status === 403
      && isUnsafeMethod(method)
      && !retriedCsrf
      && /csrf/i.test(errorDetail)
    ) {
      await refreshCsrfToken()
      return fetchWithAuth(url, options, true)
    }
    const error = new Error(`API error: ${response.status}`)
    error.status = response.status
    try {
      const data = await response.json()
      error.data = data
    } catch (e) {
      // Handle non-JSON response silently
    }
    try {
      const notify = useNotifyStore()
      const msg = error?.data?.detail || error?.data?.error || `API error ${response.status}`
      notify.error(msg)
    } catch {}
    throw error
  }

  // Try JSON; if no JSON body (e.g., 204 No Content), return empty object
  try {
    return await response.json()
  } catch {
    return {}
  }
}

export const api = {
  // Dashboard Stats (aggregiert aus verschiedenen Endpunkten)
  getDashboardStats: async () => {
    const response = await fetchWithAuth('/runs/dashboard/stats/')
    return response
  },

  // Observation Runs
  // Recent runs: order by newest mid_observation_jd first
  getRecentRuns: () => fetchWithAuth('/runs/runs/?limit=20&ordering=-mid_observation_jd'),
  getObservationRun: (id) => fetchWithAuth(`/runs/runs/${id}/`),
  getRunAuxObjects: (runId, { refresh = false } = {}) =>
    fetchWithAuth(`/runs/runs/${runId}/aux-objects/`, {
      params: refresh ? { refresh: 1 } : undefined,
    }),
  getObservationRuns: (params) => fetchWithAuth('/runs/runs/', { params }),
  // Names of all visible runs, newest first (choices of run selects; much faster than the full list)
  getObservationRunNames: () => fetchWithAuth('/runs/runs/names/'),
  updateObservationRun: (id, data) => fetchWithAuth(`/runs/runs/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteObservationRun: (id) => fetchWithAuth(`/runs/runs/${id}/`, { method: 'DELETE', acceptableStatus: [404] }),
  // getRunDataFiles: deprecated in favor of paged datafiles endpoint
  getRunDataFilesPaged: (runId, params = {}) => {
    const queryParams = {
      observation_run: runId,
      page: params.page || 1,
      limit: params.limit || 10,
    }
    if (params.file_type) queryParams.file_type = params.file_type
    if (params.binning) queryParams.binning = params.binning
    if (params.instrument) queryParams.instrument = params.instrument
    if (params.image_filter) queryParams.image_filter = params.image_filter
    if (params.main_target) queryParams.main_target = params.main_target
    if (params.exptime_min != null) queryParams.exptime_min = params.exptime_min
    if (params.exptime_max != null) queryParams.exptime_max = params.exptime_max
    if (params.exposure_type && Array.isArray(params.exposure_type) && params.exposure_type.length) {
      // MultipleChoiceFilter: repeated query params
      params.exposure_type.forEach(v => {
        if (v != null && v !== '') {
          if (!queryParams.exposure_type) queryParams.exposure_type = []
          queryParams.exposure_type.push(v)
        }
      })
    }
    if (params.spectroscopy != null) queryParams.spectroscopy = params.spectroscopy
    if (params.file_name) queryParams.file_name = params.file_name
    if (params.obs_date_contains) queryParams.obs_date_contains = params.obs_date_contains
    if (params.plate_solved != null && params.plate_solved !== '') queryParams.plate_solved = params.plate_solved
    if (params.pixel_count_min != null) queryParams.pixel_count_min = params.pixel_count_min
    if (params.pixel_count_max != null) queryParams.pixel_count_max = params.pixel_count_max
    return fetchWithAuth('/runs/datafiles/', { params: queryParams })
  },
  getDataFileSkyView: (pk, w = 2048) => fetchWithAuth(`/runs/datafiles/${pk}/sky/`, { params: { w } }),
  getDataFileSkyImageUrl: (pk, w = 2048, version = '') =>
    `${API_BASE_URL}/runs/datafiles/${pk}/sky/image/?w=${encodeURIComponent(w)}` +
    (version ? `&v=${encodeURIComponent(version)}` : ''),
  getDataFileThumbnailUrl: (pk, w = 512) => {
    const base = API_BASE_URL
    const url = `${base}/runs/datafiles/${pk}/thumbnail/?w=${encodeURIComponent(w)}`
    return url
  },
  getDataFileHeader: (pk) => fetchWithAuth(`/runs/datafiles/${pk}/header/`),
  getDataFileDownloadUrl: (pk) => {
    const base = API_BASE_URL
    return `${base}/runs/datafiles/${pk}/download/`
  },
  getRunDataFilesZipUrl: (runId, ids = [], filters) => {
    const base = API_BASE_URL
    const params = new URLSearchParams()
    if (ids && ids.length) params.set('ids', ids.join(','))
    // carry over current filters if present (subset used by backend)
    const carry = ['file_type','instrument','main_target','exptime_min','exptime_max','file_name','pixel_count_min','pixel_count_max','exposure_type','spectroscopy','obs_date_contains','plate_solved']
    if (filters && typeof filters === 'object') {
      carry.forEach(k => {
        const v = filters[k]
        if (v == null || v === '') return
        if (Array.isArray(v)) {
          v.forEach(x => params.append(k, x))
        } else {
          params.set(k, v)
        }
      })
    }
    const qs = params.toString()
    return `${base}/runs/runs/${runId}/download/${qs ? `?${qs}` : ''}`
  },
  // Async download jobs for a run
  createRunDownloadJob: (runId, ids = [], filters = {}) => {
    return fetchWithAuth(`/runs/runs/${runId}/download-jobs/`, {
      method: 'POST',
      body: JSON.stringify({ ids, filters })
    })
  },
  getDownloadJobStatus: (jobId, jobToken = null) => {
    const headers = {}
    if (jobToken) headers['X-Download-Token'] = jobToken
    return fetchWithAuth(`/runs/jobs/${jobId}/status`, { headers })
  },
  getDownloadJobDownloadUrl: (jobId) => {
    const base = API_BASE_URL
    return `${base}/runs/jobs/${encodeURIComponent(jobId)}/download`
  },
  downloadJobFile: async (jobId, jobToken = null) => {
    const url = `${API_BASE_URL}/runs/jobs/${encodeURIComponent(jobId)}/download`
    const headers = {}
    if (jobToken) headers['X-Download-Token'] = jobToken
    const resp = await fetch(url, { credentials: 'include', headers })
    if (!resp.ok) {
      let msg = `Download failed (${resp.status})`
      try {
        const data = await resp.json()
        msg = data?.detail || data?.error || msg
      } catch {}
      try { const notify = useNotifyStore(); notify.error(msg) } catch {}
      throw new Error(msg)
    }
    const blob = await resp.blob()
    // Try to get filename from header
    let filename = `download_job_${jobId}.zip`
    const cd = resp.headers.get('Content-Disposition') || resp.headers.get('content-disposition')
    if (cd) {
      const m = cd.match(/filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i)
      const val = (m && (m[1] || m[2])) ? decodeURIComponent(m[1] || m[2]) : null
      if (val) filename = val
    }
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = filename
    document.body.appendChild(link)
    link.click()
    setTimeout(() => {
      URL.revokeObjectURL(link.href)
      link.remove()
    }, 0)
  },
  getDataFilesZipUrl: (ids = [], filters) => {
    // Deprecated sync ZIP helper kept for compatibility; prefer createBulkDownloadJob
    const base = API_BASE_URL
    const params = new URLSearchParams()
    if (ids && ids.length) params.set('ids', ids.join(','))
    const carry = ['file_type','instrument','main_target','exptime_min','exptime_max','file_name','pixel_count_min','pixel_count_max','exposure_type','spectroscopy','obs_date_contains','plate_solved']
    if (filters && typeof filters === 'object') {
      carry.forEach(k => {
        const v = filters[k]
        if (v == null || v === '') return
        if (Array.isArray(v)) {
          v.forEach(x => params.append(k, x))
        } else {
          params.set(k, v)
        }
      })
    }
    const qs = params.toString()
    return `${base}/runs/datafiles/download/${qs ? `?${qs}` : ''}`
  },
  // Async bulk (across runs) download jobs
  createBulkDownloadJob: (ids = [], filters = {}) => {
    return fetchWithAuth('/runs/datafiles/download-jobs/', {
      method: 'POST',
      body: JSON.stringify({ ids, filters })
    })
  },
  cancelDownloadJob: (jobId, jobToken = null) => {
    const headers = {}
    if (jobToken) headers['X-Download-Token'] = jobToken
    return fetchWithAuth(`/runs/jobs/${jobId}/cancel`, { method: 'POST', headers })
  },

  // Objects
  getObjects: (params) => {
    // Ensure pagination parameters are properly formatted
    const queryParams = {
      ...params,
      page: params.page || 1
    }

    // Handle limit parameter
    if (params.limit !== undefined) {
      queryParams.limit = params.limit
    }

    // Handle search parameter
    if (params.search) {
      queryParams.name = params.search
    }

    // Handle type filter
    if (params.object_type) {
      queryParams.object_type = params.object_type
    }

    // Handle ordering
    if (params.ordering) {
      queryParams.ordering = params.ordering
    }

    return fetchWithAuth('/objects/', { params: queryParams })
  },
  getObjectsVuetify: (params) => {
    const queryParams = {
      page: params.page || 1,
      limit: params.itemsPerPage === -1 ? 10000 : (params.itemsPerPage || 10),
      sortBy: params.sortBy ? (params.sortBy.startsWith('-') ? params.sortBy.substring(1) : params.sortBy) : 'name',
      sortDesc: params.sortBy ? params.sortBy.startsWith('-') : false,
      search: params.search || '',
      object_type: params.object_type || '',
      observation_run: params.observation_run || ''
    }
    // Add coordinate filter if present
    if (params.ra !== undefined) queryParams.ra = params.ra
    if (params.dec !== undefined) queryParams.dec = params.dec
    if (params.radius !== undefined) queryParams.radius = params.radius
    // Add observation type filters if present
    if (params.photometry !== undefined && params.photometry !== null) queryParams.photometry = params.photometry
    if (params.spectroscopy !== undefined && params.spectroscopy !== null) queryParams.spectroscopy = params.spectroscopy
    // Add lights count filters if present
    if (params.n_light_min !== undefined && params.n_light_min !== null && params.n_light_min !== '') queryParams.n_light_min = params.n_light_min
    if (params.n_light_max !== undefined && params.n_light_max !== null && params.n_light_max !== '') queryParams.n_light_max = params.n_light_max
    return fetchWithAuth('/objects/vuetify', { params: queryParams })
  },
  getObject: (id) => fetchWithAuth(`/objects/${id}/`),
  getObjectSolarImageUrl: (id) => `${API_BASE_URL}/objects/${encodeURIComponent(id)}/solar-image/`,
  getObjectObservationRuns: (id) => fetchWithAuth(`/objects/${id}/observation_runs/`),
  getObjectDataFiles: (id) => fetchWithAuth(`/objects/${id}/datafiles/`),
  // Use last_modified (supported server-side) instead of created_at
  getRecentObjects: () => fetchWithAuth('/objects/?limit=10&ordering=-last_modified'),
  createObject: (data) => fetchWithAuth('/objects/', {
    method: 'POST',
    body: JSON.stringify(data)
  }),
  updateObject: (id, data) => fetchWithAuth(`/objects/${id}/`, {
    method: 'PATCH',
    body: JSON.stringify(data)
  }),
  deleteObject: (id) => fetchWithAuth(`/objects/${id}/`, { method: 'DELETE' }),
  mergeObjects: (targetId, sourceIds = [], combineTags = true) => fetchWithAuth('/objects/merge/', {
    method: 'POST',
    body: JSON.stringify({ target_id: targetId, source_ids: sourceIds, combine_tags: !!combineTags })
  }),

  // Tags
  getTags: (params = {}) => fetchWithAuth('/tags/', { params }),
  getTag: (id) => fetchWithAuth(`/tags/${id}/`),
  createTag: (data) => fetchWithAuth('/tags/', { method: 'POST', body: JSON.stringify(data) }),
  updateTag: (id, data) => fetchWithAuth(`/tags/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteTag: (id) => fetchWithAuth(`/tags/${id}/`, { method: 'DELETE' })
,

  // Admin - Users
  adminListUsers: (params = {}) => fetchWithAuth('/users/admin/users/', { params }),
  adminUpdateUser: (id, data) => fetchWithAuth(`/users/admin/users/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  adminDeleteUser: (id) => fetchWithAuth(`/users/admin/users/${id}/`, { method: 'DELETE' }),
  adminLdapTest: (payload = {}) => fetchWithAuth('/users/admin/ldap/test/', { method: 'POST', body: JSON.stringify(payload) })
,
  // Admin - ACL
  adminAclGet: () => fetchWithAuth('/users/admin/acl/'),
  adminAclSet: (matrix = {}) => fetchWithAuth('/users/admin/acl/set', { method: 'POST', body: JSON.stringify({ matrix }) }),

  // Admin - System Health & Maintenance (moved under /api/admin)
  adminHealth: () => fetchWithAuth('/admin/health/'),
  adminWatchdogStatus: (includeErrors = true) => fetchWithAuth('/admin/watchdog/', { params: { errors: includeErrors ? 1 : 0 } }),
  adminWatchdogResetErrors: () => fetchWithAuth('/admin/watchdog/reset-errors/', { method: 'POST' }),
  adminAuditLog: (params = {}) => fetchWithAuth('/admin/audit-log/', { params }),
  adminMaintenanceCleanup: () => fetchWithAuth('/admin/maintenance/cleanup-downloads/', { method: 'POST' }),
  adminMaintenanceReconcile: (dryRun = true) => fetchWithAuth('/admin/maintenance/reconcile/', { method: 'POST', body: JSON.stringify({ dry_run: !!dryRun }) }),
  adminMaintenanceOrphansHashcheck: (opts = {}) => {
    const body = {
      dry_run: opts.dry_run !== undefined ? !!opts.dry_run : true,
      fix_missing_hashes: opts.fix_missing_hashes !== undefined ? !!opts.fix_missing_hashes : true,
      limit: opts.limit != null ? opts.limit : null,
    }
    return fetchWithAuth('/admin/maintenance/orphans-hashcheck/', { method: 'POST', body: JSON.stringify(body) })
  },
  adminMaintenanceScanMissing: (opts = {}) => {
    const body = {
      dry_run: opts.dry_run !== undefined ? !!opts.dry_run : true,
      limit: opts.limit != null ? opts.limit : null,
    }
    return fetchWithAuth('/admin/maintenance/scan-missing/', { method: 'POST', body: JSON.stringify(body) })
  },
  adminMaintenanceOrphanObjects: (opts = {}) => {
    const body = {
      dry_run: opts.dry_run !== undefined ? !!opts.dry_run : true,
    }
    return fetchWithAuth('/admin/maintenance/orphan-objects/', { method: 'POST', body: JSON.stringify(body) })
  },
  adminMaintenanceUnlinkNonLightDatafiles: (opts = {}) => {
    const body = {
      dry_run: opts.dry_run !== undefined ? !!opts.dry_run : true,
    }
    return fetchWithAuth('/admin/maintenance/unlink-non-light-datafiles/', { method: 'POST', body: JSON.stringify(body) })
  },
  adminMaintenanceRefreshDashboardStats: () => fetchWithAuth('/admin/maintenance/refresh-dashboard-stats/', { method: 'POST' }),
  adminMaintenanceCheckFiles: (opts = {}) => fetchWithAuth('/admin/maintenance/check-files/', {
    method: 'POST',
    body: JSON.stringify({
      only_unchecked: !!opts.only_unchecked,
      only_issues: !!opts.only_issues,
      limit: opts.limit ?? null,
    }),
  }),
  adminFileIssues: (params = {}) => fetchWithAuth('/admin/maintenance/file-issues/', { params }),
  adminPreviewCache: () => fetchWithAuth('/admin/maintenance/preview-cache/'),
  adminPreviewCacheCleanup: (opts = {}) => fetchWithAuth('/admin/maintenance/preview-cache/cleanup/', {
    method: 'POST',
    body: JSON.stringify({ max_age_days: opts.max_age_days ?? null, dry_run: !!opts.dry_run }),
  }),
  adminAiNotice: (params = {}) => fetchWithAuth('/admin/ai-notice/', { params }),
  adminAiNoticeSync: () => fetchWithAuth('/admin/ai-notice/sync/', { method: 'POST' }),
  adminAiNoticeExempt: (pk, exempt) => fetchWithAuth(`/admin/ai-notice/${pk}/exempt/`, {
    method: 'POST',
    body: JSON.stringify({ exempt: !!exempt }),
  }),
  adminMaintenanceTriggerPlateSolve: () => fetchWithAuth('/admin/maintenance/plate-solving/', { method: 'POST' }),
  adminMaintenanceReEvaluatePlateSolved: () => fetchWithAuth('/admin/maintenance/re-evaluate-plate-solved/', { method: 'POST' }),
  getAllDataFiles: (params = {}) => fetchWithAuth('/runs/datafiles/', { params }),
  getDataFileFilterNames: (params = {}) => fetchWithAuth('/runs/datafiles/filter-names/', { params }),
  adminReEvaluateDataFiles: (ids = []) => fetchWithAuth('/admin/datafiles/re-evaluate/', {
    method: 'POST',
    body: JSON.stringify({ ids }),
  }),
  adminLinkDatafilesToObject: (datafileIds, objectId) => fetchWithAuth('/admin/datafiles/link-objects/', {
    method: 'POST',
    body: JSON.stringify({ datafile_ids: datafileIds, object_id: objectId }),
  }),
  adminUnlinkDatafilesFromObjects: (datafileIds) => fetchWithAuth('/admin/datafiles/unlink-objects/', {
    method: 'POST',
    body: JSON.stringify({ datafile_ids: datafileIds }),
  }),
  // Admin - Runs date tools
  adminSetRunDate: (runId, payload = {}) => fetchWithAuth(`/admin/runs/${encodeURIComponent(runId)}/set-date/`, { method: 'POST', body: JSON.stringify(payload) }),
  adminRecomputeRunDate: (runId) => fetchWithAuth(`/admin/runs/${encodeURIComponent(runId)}/recompute-date/`, { method: 'POST' }),
  adminReEvaluateRun: (runId) => fetchWithAuth(`/admin/runs/${encodeURIComponent(runId)}/re-evaluate/`, { method: 'POST' }),
  adminClearOverrideFlag: (modelType, instanceId, fieldName) => fetchWithAuth(`/admin/override-flags/${encodeURIComponent(modelType)}/${encodeURIComponent(instanceId)}/${encodeURIComponent(fieldName)}/clear/`, { method: 'POST' }),
  adminClearAllOverrides: (modelType, instanceId) => fetchWithAuth(`/admin/override-flags/${encodeURIComponent(modelType)}/${encodeURIComponent(instanceId)}/clear-all/`, { method: 'POST' }),
  adminListOverrideFlags: () => fetchWithAuth('/admin/override-flags/list/'),
  adminDeleteObjectAliases: (objectId) => fetchWithAuth(`/admin/objects/${encodeURIComponent(objectId)}/delete-aliases/`, { method: 'POST' }),
  adminListSolarSystemImages: () => fetchWithAuth('/admin/objects/solar-system-images/'),
  adminUploadSolarSystemImage: (objectId, file) => {
    const fd = new FormData()
    fd.append('object_id', String(objectId))
    fd.append('file', file)
    return fetchWithAuth('/admin/objects/solar-system-images/upload/', { method: 'POST', body: fd })
  },
  adminDeleteSolarSystemImage: (objectId) => fetchWithAuth(
    `/admin/objects/solar-system-images/${encodeURIComponent(objectId)}/`,
    { method: 'DELETE' },
  ),
  adminUpdateObjectIdentifiers: (objectId, matchMethod, dryRun) => fetchWithAuth(`/admin/objects/${encodeURIComponent(objectId)}/update-identifiers/`, {
    method: 'POST',
    body: JSON.stringify({
      match_method: matchMethod,
      dry_run: dryRun,
    }),
  }),
  adminReanalyseObject: (objectId, options = {}) => fetchWithAuth(`/admin/objects/${encodeURIComponent(objectId)}/reanalyse/`, {
    method: 'POST',
    body: JSON.stringify({
      fixed_radius_arcmin: options.fixed_radius_arcmin ?? 10,
      dry_run: options.dry_run ?? false,
    }),
  }),
  // Site-wide Banner
  getBanner: () => fetchWithAuth('/runs/banner/'),
  adminGetBanner: () => fetchWithAuth('/admin/banner/'),
  adminSetBanner: (payload = { enabled: true, message: '', level: 'warning' }) => fetchWithAuth('/admin/banner/set', { method: 'POST', body: JSON.stringify(payload) }),
  adminClearBanner: () => fetchWithAuth('/admin/banner/clear', { method: 'POST' }),

  // Admin - Jobs
  adminListDownloadJobs: (params = {}) => fetchWithAuth('/runs/jobs/', { params }),
  adminCancelDownloadJob: (jobId) => fetchWithAuth(`/runs/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }),
  adminBatchCancelJobs: (ids = []) => fetchWithAuth('/runs/jobs/batch/cancel', { method: 'POST', body: JSON.stringify({ ids }) }),
  adminBatchExtendJobsExpiry: (ids = [], hours = 48) => fetchWithAuth('/runs/jobs/batch/extend-expiry', { method: 'POST', body: JSON.stringify({ ids, hours }) }),
  adminBatchExpireJobsNow: (ids = []) => fetchWithAuth('/runs/jobs/batch/expire-now', { method: 'POST', body: JSON.stringify({ ids }) }),

  // Dark Finder
  darkFinderSearch: (params) => fetchWithAuth('/runs/dark-finder/', { 
    method: 'POST', 
    body: JSON.stringify(params) 
  }),
  parseFitsHeader: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return fetchWithAuth('/runs/parse-fits-header/', { 
      method: 'POST', 
      body: formData,
      headers: {} // Kein Content-Type für FormData
    })
  },
  getInstruments: () => fetchWithAuth('/runs/instruments/'),
  getInstrumentCatalog: () => fetchWithAuth('/runs/instrument-catalog/'),

  // Data file classification (Admin): manual exposure type / spectrograph, spectrograph suggestions
  getAdminDataFiles: (params = {}) => fetchWithAuth('/admin/datafiles/', { params }),
  updateExposureTypeUser: (datafileId, data) => fetchWithAuth(`/admin/datafiles/${encodeURIComponent(datafileId)}/exposure-type-user/`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  }),
  updateSpectrograph: (datafileId, data) => fetchWithAuth(`/admin/datafiles/${encodeURIComponent(datafileId)}/spectrograph/`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  }),
  // Bulk update; only keys present in data are changed (exposure_type_user, exposure_type_user_override,
  // spectrograph, spectrograph_override)
  updateClassification: (ids, data) => fetchWithAuth('/admin/datafiles/classification/', {
    method: 'POST',
    body: JSON.stringify({ ids, ...data }),
  }),
  getSpectrographSuggestionEvaluation: () => fetchWithAuth('/admin/spectrograph-suggestions/evaluation/'),
  recomputeSpectrographSuggestions: () => fetchWithAuth('/admin/spectrograph-suggestions/recompute/', {
    method: 'POST',
  }),
  // Plate Solving (Admin)
  getUnsolvedPlateFiles: (params = {}) => {
    const queryParams = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        queryParams.append(key, value)
      }
    })
    const queryString = queryParams.toString()
    return fetchWithAuth(`/admin/datafiles/plate-solving/unsolved/${queryString ? `?${queryString}` : ''}`)
  },
  triggerPlateSolve: (fileIds) => fetchWithAuth('/admin/datafiles/plate-solving/trigger/', {
    method: 'POST',
    body: JSON.stringify({ file_ids: fileIds }),
  }),
  getPlateSolveTriggerStatus: (fileIds, since) => {
    const params = new URLSearchParams({ ids: fileIds.join(','), since })
    return fetchWithAuth(`/admin/datafiles/plate-solving/trigger/status/?${params}`)
  },
  getPlateSolveStats: () => fetchWithAuth('/admin/datafiles/plate-solving/stats/'),
  resetPlateSolveFailures: (tool) => fetchWithAuth('/admin/datafiles/plate-solving/reset-failures/', {
    method: 'POST',
    body: JSON.stringify({ tool }),
  }),
  getPlateSolvingTaskEnabled: () => fetchWithAuth('/admin/datafiles/plate-solving/task-enabled/'),
  setPlateSolvingTaskEnabled: (enabled) => fetchWithAuth('/admin/datafiles/plate-solving/task-enabled/set/', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  }),
  getObservationRunsForPlateSolving: () => fetchWithAuth('/admin/datafiles/plate-solving/observation-runs/'),
  getAuxObjectsStats: () => fetchWithAuth('/admin/runs/aux-objects/stats/'),
  triggerAuxObjects: (payload) => fetchWithAuth('/admin/runs/aux-objects/trigger/', {
    method: 'POST',
    body: JSON.stringify(payload || {}),
  }),
  triggerAuxObjectsQueue: () => fetchWithAuth('/admin/runs/aux-objects/queue/', { method: 'POST' }),
  getAuxObjectsTaskEnabled: () => fetchWithAuth('/admin/runs/aux-objects/task-enabled/'),
  setAuxObjectsTaskEnabled: (enabled) => fetchWithAuth('/admin/runs/aux-objects/task-enabled/set/', {
    method: 'POST',
    body: JSON.stringify({ enabled: !!enabled }),
  }),
}