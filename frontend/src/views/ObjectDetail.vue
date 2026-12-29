<template>
  <v-container fluid>
    <h1 class="text-headline-medium mb-2">{{ displayTitle }}</h1>
    <!-- <v-row>
      <v-col cols="12">
        <v-card>
          <v-card-title>
            <span class="sr-only">Object summary</span>
          </v-card-title>
        </v-card>
      </v-col>
    </v-row> -->

    <!-- Summary Section -->
    <v-row>
      <!-- Basic Data (wider when there is no data overview). md (960-1279px, container max. 900px):
           Basic Data + sky map side by side, the data overview gets its own row below (three cards would
           be ~260px each: values wrapped, the filter table cut off). From lg all three in one row; from xl
           the sky map gets the extra width, Basic Data then fits its single-column list exactly. -->
      <v-col cols="12" :md="hasDataSummary ? 6 : 9" :lg="hasDataSummary ? 4 : 9" :xl="hasDataSummary ? 3 : 9" class="d-flex flex-column">
        <v-card class="uniform-height basic-data-card">
          <v-card-title class="d-flex justify-space-between align-center">
            Basic Data
            <div class="d-flex align-center" style="gap: 8px">
              <v-tooltip v-if="canSimbadReanalyze" text="Re-analyse from SIMBAD (coordinates)" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    icon="mdi-magnify-scan"
                    size="small"
                    variant="text"
                    color="primary"
                    :loading="reanalyseLoading"
                    aria-label="Re-analyse from SIMBAD"
                    @click="reanalyseObjectFromSimbad"
                  ></v-btn>
                </template>
              </v-tooltip>
              <v-tooltip v-if="canObjectAdminEdit" text="Edit object (admin)" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    icon="mdi-pencil-box"
                    size="small"
                    variant="text"
                    aria-label="Edit object (admin)"
                    @click="openObjectEdit"
                  ></v-btn>
                </template>
              </v-tooltip>
              <v-tooltip v-if="canSimbadIdentifiers" text="Update identifiers from SIMBAD" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    icon="mdi-database-search"
                    size="small"
                    variant="text"
                    aria-label="Update identifiers from SIMBAD"
                    @click="openSimbadIdentifiersDialog"
                  ></v-btn>
                </template>
              </v-tooltip>
              <v-tooltip v-if="canEditBasic" text="Edit basic data" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    icon="mdi-pencil"
                    size="small"
                    variant="text"
                    aria-label="Edit basic data"
                    @click="openBasicDialog"
                  ></v-btn>
                </template>
              </v-tooltip>
            </div>
          </v-card-title>
          <v-card-text>
            <!-- Label/value pairs in two groups: side by side on wide cards, stacked on narrow ones -->
            <div class="kv-groups">
              <div class="kv-groups__grid">
                <dl class="kv-list">
                  <dt>Right Ascension</dt>
                  <dd class="font-mono">{{ formatRA(object?.ra) }}</dd>
                  <dt>Declination</dt>
                  <dd class="font-mono">{{ formatDec(object?.dec) }}</dd>
                  <template v-if="galacticCoords">
                    <dt>Galactic l, b</dt>
                    <dd class="font-mono">{{ galacticCoords }}</dd>
                  </template>
                  <dt>Object Type</dt>
                  <dd>{{ object?.object_type_display }}</dd>
                  <dt>SIMBAD Resolved</dt>
                  <dd>
                    <v-icon :color="object?.simbad_resolved ? 'success' : 'error'" size="small">{{ object?.simbad_resolved ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
                    {{ object?.simbad_resolved ? 'Yes' : 'No' }}
                  </dd>
                  <dt>Main Target</dt>
                  <dd>
                    <v-icon :color="object?.is_main ? 'success' : 'error'" size="small">{{ object?.is_main ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
                    {{ object?.is_main ? 'Yes' : 'No' }}
                  </dd>
                </dl>
                <dl class="kv-list">
                  <dt>Observation Runs</dt>
                  <dd>{{ observationRuns.length ?? 0 }}</dd>
                  <dt>Observed</dt>
                  <dd>{{ observedPeriod }}</dd>
                  <dt>Light Frames</dt>
                  <dd>{{ object?.n_light ?? '—' }}<span v-if="object?.n_light" class="text-medium-emphasis"> ({{ totalExposureTime }})</span></dd>
                  <dt>Observation Type</dt>
                  <dd class="kv-chips">
                    <v-chip v-if="object?.photometry" color="primary" size="small" variant="tonal">Photometry</v-chip>
                    <v-chip v-if="object?.spectroscopy" color="primary" size="small" variant="tonal">Spectroscopy</v-chip>
                    <span v-if="!object?.photometry && !object?.spectroscopy" class="text-medium-emphasis">n/a</span>
                  </dd>
                  <dt>Public</dt>
                  <dd>
                    <v-icon :color="object?.is_public ? 'success' : 'error'" size="small">{{ object?.is_public ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
                    {{ object?.is_public ? 'Yes' : 'No' }}
                  </dd>
                </dl>
              </div>
            </div>
          </v-card-text>
        </v-card>
      </v-col>

      <!-- Data overview: light frames per filter and/or spectra per instrument -->
      <v-col v-if="hasDataSummary" cols="12" lg="5" class="d-flex flex-column order-md-last order-lg-0">
        <v-card class="uniform-height summary-card">
          <v-card-title class="d-flex align-center">
            <v-tabs v-if="hasFilterSummary && hasSpectraSummary" v-model="summaryTab" density="compact" color="primary">
              <v-tab value="filters">Light frames per filter</v-tab>
              <v-tab value="spectra">Spectra</v-tab>
            </v-tabs>
            <template v-else>{{ hasFilterSummary ? 'Light frames per filter' : 'Spectra per instrument' }}</template>
          </v-card-title>
          <v-card-text>
            <FilterSummaryTable v-if="showFilterSummary" :summary="object.filter_summary" show-nights />
            <SpectraSummaryTable v-else :summary="object.spectra_summary" />
          </v-card-text>
        </v-card>
      </v-col>

      <!-- Sky map or solar-system preview image -->
      <v-col cols="12" :md="hasDataSummary ? 6 : 3" :lg="3" :xl="hasDataSummary ? 4 : 3" class="d-flex flex-column">
        <v-card class="uniform-height sky-map-card">
          <v-card-title>{{ shouldShowSolarImage ? '' : 'Sky Map' }}</v-card-title>
          <v-card-text class="map-panel-body">
            <div v-if="shouldShowSolarImage" class="solar-object-image-wrap">
              <v-img
                :src="solarImageSrc"
                :alt="object?.name || 'Object image'"
                cover
                class="solar-object-image"
                @error="onSolarImageError"
              />
            </div>
            <template v-else>
              <div v-if="aladinLoading" class="sky-map-panel d-flex align-center justify-center">
                <v-progress-circular indeterminate color="primary" />
              </div>
              <div v-show="!aladinLoading" id="aladin-lite-div" class="sky-map-panel"></div>
            </template>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <!-- Notes and tags (slim line or hidden when both are empty) -->
    <NotesTagsRow
      :note="object?.note || ''"
      :tags="normalizedObjectTags"
      :can-edit-notes="canEditNotes"
      :can-edit-tags="canEditTags"
      @edit-notes="openNotesDialog"
      @edit-tags="openTagDialog"
    />

    <!-- Edit Object Dialog (Admin) -->
    <v-dialog v-model="objectEditDialog" max-width="640" aria-labelledby="edit-object-title">
      <v-card>
        <v-card-title id="edit-object-title">Edit Object (Admin)</v-card-title>
        <v-card-text>
          <v-row density="compact" class="mb-2">
            <v-col cols="12" sm="6">
              <v-text-field v-model="objectEditForm.name" label="Name" variant="outlined" density="comfortable" hide-details />
            </v-col>
            <v-col cols="12" sm="6">
              <v-switch v-model="objectEditForm.is_public" inset hide-details color="primary" :label="`Public`" />
            </v-col>
          </v-row>
          <v-row density="compact" class="mb-2">
            <v-col cols="12" sm="6">
              <v-text-field
                v-model.number="objectEditForm.ra"
                label="Right Ascension (degrees)"
                type="number"
                variant="outlined"
                density="comfortable"
                hide-details
                step="0.000001"
              />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field
                v-model.number="objectEditForm.dec"
                label="Declination (degrees)"
                type="number"
                variant="outlined"
                density="comfortable"
                hide-details
                step="0.000001"
              />
            </v-col>
          </v-row>
          <v-row density="compact" class="mb-2">
            <v-col cols="12" sm="6">
              <v-text-field
                v-model="objectEditForm.raHms"
                label="Right Ascension (HMS, e.g. 23:13:43.9)"
                variant="outlined"
                density="comfortable"
                hide-details
                placeholder="HH:MM:SS.S"
                @blur="convertRaHmsToDeg"
              />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field
                v-model="objectEditForm.decDms"
                label="Declination (DMS, e.g. +61:26:58.0)"
                variant="outlined"
                density="comfortable"
                hide-details
                placeholder="±DD:MM:SS.S"
                @blur="convertDecDmsToDeg"
              />
            </v-col>
          </v-row>
          <v-row density="compact" class="mt-2">
            <v-col cols="12" sm="6">
              <v-text-field
                v-model.number="objectEditForm.first_hjd"
                label="First HJD (Heliocentric Julian Date)"
                type="number"
                variant="outlined"
                density="comfortable"
                hide-details
                step="0.0001"
              />
            </v-col>
          </v-row>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="objectEditDialog = false">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="objectEditSaving" @click="saveObjectEdit">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Update Identifiers from SIMBAD Dialog -->
    <v-dialog v-model="simbadIdentifiersDialog" max-width="540" aria-labelledby="simbad-identifiers-title">
      <v-card>
        <v-card-title id="simbad-identifiers-title">Update identifiers from SIMBAD</v-card-title>
        <v-card-text>
          <v-row density="compact">
            <v-col cols="12">
              <v-radio-group v-model="simbadMatchMethod" inline hide-details>
                <v-radio label="Match by Name" value="name" color="primary"></v-radio>
                <v-radio label="Match by Coordinates" value="coordinates" color="primary"></v-radio>
              </v-radio-group>
            </v-col>
            <v-col cols="12">
              <v-checkbox
                v-model="simbadDryRun"
                label="Dry run (show changes without applying)"
                color="primary"
                hide-details
              ></v-checkbox>
            </v-col>
            <v-col cols="12">
              <v-tooltip text="Fetch and update identifiers from SIMBAD" location="top">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="primary"
                    variant="outlined"
                    :loading="simbadUpdating"
                    @click="updateIdentifiersFromSimbad"
                  >
                    Update identifiers
                  </v-btn>
                </template>
              </v-tooltip>
            </v-col>
            <v-col cols="12" v-if="simbadResult">
              <v-alert
                :type="simbadResult.error ? 'error' : (simbadResult.dry_run ? 'info' : 'success')"
                variant="tonal"
                class="mt-2"
              >
                <div v-if="simbadResult.error" class="font-weight-bold">{{ simbadResult.error }}</div>
                <div v-else>
                  <div class="font-weight-bold mb-2">{{ simbadResult.message }}</div>
                  <div v-if="simbadResult.dry_run">
                    <div v-if="simbadResult.identifiers_to_delete && simbadResult.identifiers_to_delete.length > 0">
                      <div class="text-body-small font-weight-bold mt-2">Would delete ({{ simbadResult.identifiers_to_delete.length }}):</div>
                      <div class="text-body-small">{{ simbadResult.identifiers_to_delete.join(', ') }}</div>
                    </div>
                    <div v-if="simbadResult.identifiers_to_create && simbadResult.identifiers_to_create.length > 0">
                      <div class="text-body-small font-weight-bold mt-2">Would create ({{ simbadResult.identifiers_to_create.length }}):</div>
                      <div class="text-body-small">{{ simbadResult.identifiers_to_create.join(', ') }}</div>
                    </div>
                  </div>
                  <div v-else>
                    <div v-if="simbadResult.previous_identifiers && simbadResult.previous_identifiers.length > 0">
                      <div class="text-body-small font-weight-bold mt-2">Previous identifiers ({{ simbadResult.previous_identifiers.length }}):</div>
                      <div class="text-body-small">{{ simbadResult.previous_identifiers.join(', ') }}</div>
                    </div>
                    <div v-if="simbadResult.current_identifiers && simbadResult.current_identifiers.length > 0">
                      <div class="text-body-small font-weight-bold mt-2">New identifiers ({{ simbadResult.current_identifiers.length }}):</div>
                      <div class="text-body-small">{{ simbadResult.current_identifiers.join(', ') }}</div>
                    </div>
                  </div>
                </div>
              </v-alert>
            </v-col>
          </v-row>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" color="primary" @click="simbadIdentifiersDialog = false">Close</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Edit Basic Data Dialog -->
    <v-dialog v-model="basicDialog" max-width="520" @keydown.esc.prevent="closeBasicDialog" aria-labelledby="edit-basic-title">
      <v-card>
        <v-card-title id="edit-basic-title">Edit Basic Data</v-card-title>
        <v-card-text>
          <v-form>
            <v-select
              v-model="editObjectType"
              :items="objectTypeOptions"
              item-title="title"
              item-value="value"
              label="Object Type"
              variant="outlined"
              density="comfortable"
              hide-details
            />
            <div class="d-flex align-center mt-3" style="gap: 16px">
              <v-switch v-model="editSpectroscopy" label="Spectroscopy" color="primary" hide-details density="comfortable" />
              <v-switch v-model="editPhotometry" label="Photometry" color="primary" hide-details density="comfortable" />
            </div>
          </v-form>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="closeBasicDialog" ref="basicCloseBtn">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="savingBasic" @click="saveBasicData">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Sky Map and Aliases -->
    <v-row>

      <!-- Aliases -->
      <v-col cols="12" md="12">
        <v-card>
          <v-card-title class="d-flex align-center justify-space-between">
            <span>Aliases<span v-if="aliases?.length" class="text-medium-emphasis"> ({{ aliases.length }})</span></span>
            <v-tooltip v-if="canDeleteAliases && aliases?.length" text="Delete all aliases" location="top">
              <template #activator="{ props }">
                <v-btn
                  v-bind="props"
                  color="error"
                  variant="outlined"
                  size="small"
                  :loading="deletingAliases"
                  @click="confirmDeleteAllAliases"
                  aria-label="Delete all aliases"
                >
                  <v-icon start size="small">mdi-delete-empty</v-icon>
                  Delete all aliases
                </v-btn>
              </template>
            </v-tooltip>
          </v-card-title>
          <v-card-text>
            <div v-if="aliases?.length" class="d-flex flex-wrap gap-2 aliases-list">
              <v-chip
                v-for="alias in aliases"
                :key="alias.pk"
                variant="outlined"
                size="small"
              >
                <a v-if="alias.href" :href="alias.href" target="_blank" class="text-decoration-none">
                  {{ alias.name }}
                </a>
                <span v-else>{{ alias.name }}</span>
              </v-chip>
            </div>
            <div v-else class="text-grey">No aliases known</div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <!-- Delete All Aliases confirmation -->
    <v-dialog v-model="deleteAliasesDialog" max-width="420" persistent aria-labelledby="delete-aliases-title">
      <v-card>
        <v-card-title id="delete-aliases-title">Delete all aliases?</v-card-title>
        <v-card-text>
          This will remove all {{ aliases?.length || 0 }} alias(es) for this object. This action cannot be undone.
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="deleteAliasesDialog = false">Cancel</v-btn>
          <v-btn color="error" variant="flat" :loading="deletingAliases" @click="deleteAllAliases">
            Delete all
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Observation Runs Section -->
    <v-row @click="expandRunsIfCollapsed" :class="{ 'expand-clickable': !showObservationRuns }">
      <v-col cols="12">
        <v-card>
          <v-card-title class="d-flex justify-space-between align-center">
            Observation Runs ({{ observationRuns.length }})
            <v-tooltip :text="showObservationRuns ? 'Collapse section' : 'Expand section'" location="bottom">
              <template #activator="{ props }">
                <v-btn
                  v-bind="props"
                  :icon="showObservationRuns ? 'mdi-eye-off' : 'mdi-eye'"
                  size="small"
                  variant="text"
                  @click.stop="toggleObservationRuns"
                  :aria-label="showObservationRuns ? 'Collapse section' : 'Expand section'"
                  :aria-expanded="showObservationRuns ? 'true' : 'false'"
                  aria-controls="object-observation-runs"
                ></v-btn>
              </template>
            </v-tooltip>
          </v-card-title>
          <v-card-subtitle v-if="!showObservationRuns" class="text-body-small text-secondary px-4 pt-0 pb-2">
            Click anywhere on this section to expand.
          </v-card-subtitle>
          
          <v-expand-transition>
            <div v-show="showObservationRuns" id="object-observation-runs">
              <div class="px-4">
              <v-table class="custom-table">
                <thead>
                  <tr>
                    <th class="text-primary">Date</th>
                    <th class="text-primary">Nobs [FITS/IMG/SER]</th>
                    <th class="text-primary">Lights</th>
                    <th class="text-primary">Flats</th>
                    <th class="text-primary">Darks</th>
                    <th class="text-primary">Other</th>
                    <th class="text-primary">Exposure Time [s]</th>
                    <th class="text-primary">Tags</th>
                    <th class="text-primary">Status</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in obsRunPagedItems" :key="item.pk || item.id">
                    <td>
                      <router-link :to="`/observation-runs/${item.pk || item.id}`" class="text-decoration-none primary--text cell-truncate">
                        {{ formatRunName(item) }}
                      </router-link>
                    </td>
                    <td>{{ item.n_fits }}/{{ item.n_img }}/{{ item.n_ser }}</td>
                    <td>{{ getCount(item, ['n_light', 'lights']) }}</td>
                    <td>{{ getCount(item, ['n_flat', 'flats']) }}</td>
                    <td>{{ getCount(item, ['n_dark', 'darks']) }}</td>
                    <td>{{ getOtherCount(item) }}</td>
                    <td>{{ formatExposureTime(item.expo_time, 1) }}</td>
                    <td>
                      <div class="d-flex flex-wrap gap-1">
                        <TagChip v-for="tag in (item.tags || [])" :key="tag.pk || tag.name" :tag="tag" size="x-small" />
                      </div>
                    </td>
                    <td>
                      <v-chip :color="getStatusColor(item.reduction_status)" size="small">
                        {{ item.reduction_status || 'n/a' }}
                      </v-chip>
                    </td>
                  </tr>
                  <tr v-if="!Array.isArray(observationRuns) || observationRuns.length === 0">
                    <td colspan="5" class="text-body-small text-secondary">No runs.</td>
                  </tr>
                </tbody>
              </v-table>
              <v-card-actions class="d-flex align-center justify-space-between px-4 py-2 card-actions-responsive">
                <div class="d-flex align-center actions-left">
                  <span class="text-body-medium mr-4">Items per page:</span>
                  <v-select
                    v-model="runItemsPerPage"
                    :items="ITEMS_PER_PAGE_OPTIONS"
                    item-title="title"
                    item-value="value"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="items-per-page-select"
                    style="width: 100px"
                    @update:model-value="handleRunItemsPerPageChange"
                    aria-label="Items per page"
                  ></v-select>
                </div>

                <div class="d-flex align-center actions-right">
                  <span class="text-body-medium mr-4">
                    {{ obsRunPaginationInfo }}
                  </span>
                  <v-tooltip text="First page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-page-first"
                        variant="text"
                        :disabled="runPage === 1"
                        @click="handleRunPageChange(1)"
                        class="mx-1 pagination-btn"
                        aria-label="First page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Previous page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-chevron-left"
                        variant="text"
                        :disabled="runPage === 1"
                        @click="handleRunPageChange(runPage - 1)"
                        class="mx-1 pagination-btn"
                        aria-label="Previous page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Next page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-chevron-right"
                        variant="text"
                        :disabled="runPage >= obsRunTotalPages"
                        @click="handleRunPageChange(runPage + 1)"
                        class="mx-1 pagination-btn"
                        aria-label="Next page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Last page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-page-last"
                        variant="text"
                        :disabled="runPage >= obsRunTotalPages"
                        @click="handleRunPageChange(obsRunTotalPages)"
                        class="mx-1 pagination-btn"
                        aria-label="Last page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                </div>
              </v-card-actions>
              </div>
            </div>
          </v-expand-transition>
        </v-card>
      </v-col>
    </v-row>

    <!-- Data Files Section -->
    <v-row @click="expandDataFilesIfCollapsed" :class="{ 'expand-clickable': !showDataFiles }">
      <v-col cols="12">
        <v-card>
          <v-card-title class="d-flex justify-space-between align-center">
            <span class="d-flex align-center">
            Data Files ({{ filteredDataFiles.length }})
              <v-progress-circular v-if="loadingDataFiles" indeterminate size="16" width="2" class="ml-2" />
            </span>
            <v-tooltip :text="showDataFiles ? 'Collapse section' : 'Expand section'" location="bottom">
              <template #activator="{ props }">
                <v-btn
                  v-bind="props"
                  :icon="showDataFiles ? 'mdi-eye-off' : 'mdi-eye'"
                  size="small"
                  variant="text"
                  @click.stop="toggleDataFiles"
                  :aria-label="showDataFiles ? 'Collapse section' : 'Expand section'"
                  :aria-expanded="showDataFiles ? 'true' : 'false'"
                  aria-controls="object-data-files"
                ></v-btn>
              </template>
            </v-tooltip>
          </v-card-title>
          <v-card-subtitle v-if="!showDataFiles" class="text-body-small text-secondary px-4 pt-0 pb-2">
            Click anywhere on this section to expand.
          </v-card-subtitle>
          
          <v-expand-transition>
            <div v-show="showDataFiles" id="object-data-files">
              <div class="px-4">
              <!-- Filters (DataFilesView-style layout) -->
              <v-expansion-panels variant="accordion" class="mb-4">
                <v-expansion-panel>
                  <v-expansion-panel-title>Filters</v-expansion-panel-title>
                  <v-expansion-panel-text>
                    <v-row>
                      <v-col cols="12" md="4">
                        <v-expansion-panels variant="accordion" class="mb-2">
                          <v-expansion-panel>
                            <v-expansion-panel-title density="compact">File, Instrument & Run</v-expansion-panel-title>
                            <v-expansion-panel-text>
                              <v-select
                                v-model="dfFilterRunIds"
                                :items="dfObservationRunFilterItems"
                                item-title="title"
                                item-value="value"
                                label="Observation run"
                                multiple
                                chips
                                closable-chips
                                density="comfortable"
                                variant="outlined"
                                hide-details
                                clearable
                                class="mb-2"
                                :disabled="!dfObservationRunFilterItems.length"
                              />
                              <v-text-field v-model="dfFilterFileName" label="File name contains" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-text-field v-model="dfFilterType" label="File type contains" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-text-field v-model="dfFilterInstrument" label="Instrument contains" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-select v-model="dfFilterImageFilter" :items="dfFilterNameItems" item-title="title" item-value="value" label="Filter" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-select v-model="dfFilterBinning" :items="binningOptions" label="Binning" density="comfortable" variant="outlined" hide-details clearable />
                            </v-expansion-panel-text>
                          </v-expansion-panel>
                        </v-expansion-panels>
                      </v-col>
                      <v-col cols="12" md="4">
                        <v-expansion-panels variant="accordion" class="mb-2">
                          <v-expansion-panel>
                            <v-expansion-panel-title density="compact">Exposure & Binning</v-expansion-panel-title>
                            <v-expansion-panel-text>
                              <v-select v-model="dfFilterExposureTypes" :items="exposureTypeOptions" label="Exposure type" multiple chips closable-chips density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-select v-model="dfFilterSpectroscopy" :items="spectroscopyOptions" label="Spectroscopy" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-text-field v-model.number="dfFilterExpMin" type="number" label="Exp min [s]" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
                              <v-text-field v-model.number="dfFilterExpMax" type="number" label="Exp max [s]" density="comfortable" variant="outlined" hide-details clearable />
                            </v-expansion-panel-text>
                          </v-expansion-panel>
                        </v-expansion-panels>
                      </v-col>
                      <v-col cols="12" md="4">
                        <v-expansion-panels variant="accordion" class="mb-2">
                          <v-expansion-panel>
                            <v-expansion-panel-title density="compact">Date & Plate</v-expansion-panel-title>
                            <v-expansion-panel-text>
                              <v-text-field v-model="dfFilterTime" label="Date contains" density="comfortable" variant="outlined" hide-details clearable placeholder="e.g. 14:30 or 2021-02-24" class="mb-2" />
                              <v-select v-model="dfFilterPlateSolved" :items="plateSolvedOptions" item-title="title" item-value="value" label="Plate solved" density="comfortable" variant="outlined" hide-details clearable />
                            </v-expansion-panel-text>
                          </v-expansion-panel>
                        </v-expansion-panels>
                      </v-col>
                    </v-row>
                    <div class="d-flex align-center mt-2" style="gap: 8px">
                      <v-tooltip text="Reset all filters" location="top">
                        <template #activator="{ props }">
                          <v-btn v-bind="props" variant="text" color="secondary" prepend-icon="mdi-filter-remove" @click="resetDfFilters" aria-label="Reset filters">Reset filters</v-btn>
                        </template>
                      </v-tooltip>
                    </div>
                  </v-expansion-panel-text>
                </v-expansion-panel>
              </v-expansion-panels>

              <!-- Downloads -->
              <div class="d-flex align-center flex-wrap mb-2 px-4" style="gap: 12px" role="toolbar" aria-label="Data files actions">
                <v-tooltip text="Download all files of this object" location="top">
                <template #activator="{ props }">
                  <v-btn v-bind="props" color="primary" variant="flat" prepend-icon="mdi-download" @click="handleDownloadAllObjectFiles" :loading="downloadingAll" aria-label="Download all files">Download all</v-btn>
                </template>
              </v-tooltip>
              <v-tooltip text="Download currently filtered files" location="top">
                <template #activator="{ props }">
                  <v-btn v-bind="props" color="primary" variant="outlined" prepend-icon="mdi-download" :disabled="!filteredDataFiles.length" @click="handleDownloadFilteredObjectFiles" aria-label="Download filtered files">Download filtered</v-btn>
                </template>
              </v-tooltip>
              <v-tooltip :text="`Download selected files (${selectedIds.length})`" location="top">
                <template #activator="{ props }">
                  <v-btn v-bind="props" color="primary" variant="outlined" prepend-icon="mdi-download" :disabled="!selectedIds.length" @click="downloadSelectedObjectFiles" :aria-label="`Download selected (${selectedIds.length})`">Download selected ({{ selectedIds.length }})</v-btn>
                </template>
              </v-tooltip>
              </div>

              <v-skeleton-loader v-if="loadingDataFiles" type="table"></v-skeleton-loader>
              <template v-else>
                <v-data-table
                  v-if="filteredDataFiles.length"
                  :headers="objectDataFileHeaders"
                  :items="filteredDataFiles"
                  :items-per-page="objDfItemsPerPage === -1 ? filteredDataFiles.length : objDfItemsPerPage"
                  :page="objDfPage"
                  :sort-by="objDfSortBy"
                  :custom-key-sort="objDfCustomKeySort"
                  must-sort
                  @update:sort-by="handleObjDfSort"
                  @update:page="handleObjDfPageChange"
                  hide-default-footer
                  class="custom-table"
                  item-key="pk"
                  item-value="pk"
                >
                  <template v-slot:header.select>
                    <div class="d-flex justify-center">
                      <v-checkbox
                        :model-value="areAllPageItemsSelected"
                        :indeterminate="areSomePageItemsSelected && !areAllPageItemsSelected"
                        density="compact"
                        hide-details
                        @update:model-value="toggleSelectAllPageItems"
                        aria-label="Select all files on this page"
                      />
                    </div>
                  </template>
                  <template v-slot:item.select="{ item }">
                    <v-checkbox
                      v-model="selectedIds"
                      :value="(item.pk || item.id)"
                      density="compact"
                      hide-details
                      :aria-label="`Select ${item.file_name}`"
                    />
                  </template>
                  <template v-slot:item.file_name="{ item }">
                    {{ item.file_name }}
                  </template>
                  <template v-slot:item.obs_date="{ item }">
                    {{ formatDate(item.obs_date) }}
                  </template>
                  <template v-slot:item.main_target="{ item }">
                    <template v-if="(item.effective_exposure_type || item.effective_exposure_type_display === 'Light' || (item.exposure_type || '').toUpperCase() === 'LI')">
                      <template v-if="item.header_target_name && item.header_target_name.trim() && item.header_target_name !== '-'">
                        {{ item.header_target_name }}
                        <template v-if="item.main_target && item.main_target.trim() && item.main_target !== '-'">
                          <span class="text-secondary"> (</span>
                          <router-link
                            v-if="getObjectIdByTargetName(item.main_target)"
                            :to="`/objects/${getObjectIdByTargetName(item.main_target)}`"
                            class="text-decoration-none primary--text"
                          >{{ item.main_target }}</router-link>
                          <span v-else>{{ item.main_target }}</span>
                          <span class="text-secondary">)</span>
                        </template>
                      </template>
                      <span v-else>{{ (item.header_target_name && item.header_target_name !== '-') ? item.header_target_name : (item.main_target && item.main_target !== '-') ? item.main_target : '—' }}</span>
                    </template>
                    <span v-else class="text-secondary">—</span>
                  </template>
                  <template v-slot:item.coordinates="{ item }">
                    {{ item.ra_hms }} {{ item.dec_dms }}
                  </template>
                  <template v-slot:item.file_type="{ item }">
                    {{ item.file_type }}
                  </template>
                  <template v-slot:item.binning="{ item }">
                    {{ item.binning || '1x1' }}
                  </template>
                  <template v-slot:item.instrument="{ item }">
                    <template v-if="item.spectrograph && item.spectrograph !== 'N'">
                      {{ getSpectrographLabel(item.spectrograph) }} + {{ item.instrument ? ' ' + item.instrument : '' }}
                    </template>
                    <template v-else>
                      {{ item.instrument || '—' }}
                    </template>
                  </template>
                  <template v-slot:item.filter_normalized="{ item }">
                    <FilterChip :name="item.filter_normalized" :raw="item.image_filter" />
                  </template>
                  <template v-slot:item.effective_exposure_type_display="{ item }">
                    <v-chip size="small" :color="getExposureTypeColor(item.effective_exposure_type || item.exposure_type)" variant="flat">
                      {{ item.effective_exposure_type_display || item.exposure_type || '—' }}
                    </v-chip>
                  </template>
                  <template v-slot:item.exptime="{ item }">
                    {{ formatExposureTime(item.exptime) }}
                  </template>
                  <template v-slot:item.plate_solved="{ item }">
                    <v-chip size="x-small" :color="item.plate_solved ? 'success' : 'default'" variant="flat">
                      {{ item.plate_solved ? 'Yes' : 'No' }}
                    </v-chip>
                  </template>
                  <template v-slot:item.tools="{ item }">
                    <DataFileQuickActions :item="item" class="justify-end" @preview="openPreview" @header="openHeader" />
                  </template>
                </v-data-table>
                <div v-else class="text-body-small text-secondary">No data files.</div>
                </template>
              <v-card-actions class="d-flex align-center justify-space-between px-4 py-2 card-actions-responsive">
                <div class="d-flex align-center actions-left">
                  <span class="text-body-medium mr-4">Items per page:</span>
                  <v-select
                    v-model="objDfItemsPerPage"
                    :items="ITEMS_PER_PAGE_OPTIONS"
                    item-title="title"
                    item-value="value"
                    density="compact"
                      variant="outlined"
                    hide-details
                    class="items-per-page-select"
                    style="width: 100px"
                    @update:model-value="handleObjDfItemsPerPageChange"
                    aria-label="Items per page"
                  ></v-select>
                  </div>

                <div class="d-flex align-center actions-right">
                  <span class="text-body-medium mr-4">
                    {{ objDfPaginationInfo }}
                  </span>
                  <v-tooltip text="First page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-page-first"
                        variant="text"
                        :disabled="objDfPage === 1"
                        @click="handleObjDfPageChange(1)"
                        class="mx-1 pagination-btn"
                        aria-label="First page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Previous page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-chevron-left"
                        variant="text"
                        :disabled="objDfPage === 1"
                        @click="handleObjDfPageChange(objDfPage - 1)"
                        class="mx-1 pagination-btn"
                        aria-label="Previous page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Next page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-chevron-right"
                        variant="text"
                        :disabled="objDfPage >= objDfTotalPages"
                        @click="handleObjDfPageChange(objDfPage + 1)"
                        class="mx-1 pagination-btn"
                        aria-label="Next page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                  <v-tooltip text="Last page" location="top">
                    <template #activator="{ props }">
                      <v-btn
                        v-bind="props"
                        icon="mdi-page-last"
                        variant="text"
                        :disabled="objDfPage >= objDfTotalPages"
                        @click="handleObjDfPageChange(objDfTotalPages)"
                        class="mx-1 pagination-btn"
                        aria-label="Last page"
                      ></v-btn>
                    </template>
                  </v-tooltip>
                </div>
              </v-card-actions>
              </div>
            </div>
          </v-expand-transition>
        </v-card>
      </v-col>
    </v-row>

    <!-- Override Flags (Admin only) -->
    <v-row v-if="canObjectAdminEdit" @click="expandOverrideFlagsIfCollapsed" :class="{ 'expand-clickable': !showOverrideFlags }">
      <v-col cols="12">
        <v-card class="mb-4">
          <v-card-title class="d-flex justify-space-between align-center">
            Override Flags
            <div class="d-flex align-center" style="gap: 8px">
              <v-tooltip text="Clear all override flags" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    v-if="hasAnyOverride"
                    prepend-icon="mdi-lock-open-variant-outline"
                    size="default"
                    variant="outlined"
                    color="warning"
                    aria-label="Clear all override flags"
                    @click.stop="clearAllOverrides"
                    :loading="clearingOverrides"
                    :disabled="!showOverrideFlags"
                    class="override-clear-btn"
                  >
                    Clear all
                  </v-btn>
                </template>
              </v-tooltip>
              <v-tooltip :text="showOverrideFlags ? 'Collapse section' : 'Expand section'" location="bottom">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    :icon="showOverrideFlags ? 'mdi-eye-off' : 'mdi-eye'"
                    size="small"
                    variant="text"
                    @click.stop="toggleOverrideFlags"
                    :aria-label="showOverrideFlags ? 'Collapse section' : 'Expand section'"
                    :aria-expanded="showOverrideFlags ? 'true' : 'false'"
                    aria-controls="override-flags-section"
                  ></v-btn>
                </template>
              </v-tooltip>
            </div>
          </v-card-title>
          <v-card-subtitle v-if="!showOverrideFlags" class="text-body-small text-secondary px-4 pt-0 pb-2">
            Click anywhere on this section to expand.
          </v-card-subtitle>
          <v-expand-transition>
            <div v-show="showOverrideFlags" id="override-flags-section">
              <v-card-text>
                <v-list density="compact">
                  <v-list-item v-if="object?.name_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Name</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear name override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('name')"
                            :loading="clearingSingleOverride['name']"
                            aria-label="Clear name override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.is_public_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Public</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear public override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('is_public')"
                            :loading="clearingSingleOverride['is_public']"
                            aria-label="Clear public override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.ra_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>RA</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear RA override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('ra')"
                            :loading="clearingSingleOverride['ra']"
                            aria-label="Clear RA override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.dec_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Dec</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear Dec override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('dec')"
                            :loading="clearingSingleOverride['dec']"
                            aria-label="Clear Dec override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.first_hjd_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>First HJD</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear First HJD override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('first_hjd')"
                            :loading="clearingSingleOverride['first_hjd']"
                            aria-label="Clear First HJD override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.is_main_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Main</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear main override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('is_main')"
                            :loading="clearingSingleOverride['is_main']"
                            aria-label="Clear Main override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.photometry_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Photometry</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear photometry override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('photometry')"
                            :loading="clearingSingleOverride['photometry']"
                            aria-label="Clear photometry override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.spectroscopy_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Spectroscopy</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear spectroscopy override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('spectroscopy')"
                            :loading="clearingSingleOverride['spectroscopy']"
                            aria-label="Clear spectroscopy override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.simbad_resolved_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>SIMBAD</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear SIMBAD override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('simbad_resolved')"
                            :loading="clearingSingleOverride['simbad_resolved']"
                            aria-label="Clear SIMBAD override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.object_type_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Type</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear type override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('object_type')"
                            :loading="clearingSingleOverride['object_type']"
                            aria-label="Clear Type override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="object?.note_override">
                    <template v-slot:prepend>
                      <v-icon>mdi-lock</v-icon>
                    </template>
                    <v-list-item-title>Note</v-list-item-title>
                    <template v-slot:append>
                      <v-tooltip text="Clear note override" location="left">
                        <template #activator="{ props }">
                          <v-btn
                            v-bind="props"
                            icon="mdi-lock-open-variant-outline"
                            size="small"
                            variant="text"
                            color="warning"
                            @click.stop="clearSingleOverride('note')"
                            :loading="clearingSingleOverride['note']"
                            aria-label="Clear note override"
                          ></v-btn>
                        </template>
                      </v-tooltip>
                    </template>
                  </v-list-item>
                  <v-list-item v-if="!hasAnyOverride" title="No overrides" class="text-secondary" />
                </v-list>
              </v-card-text>
            </div>
          </v-expand-transition>
        </v-card>
      </v-col>
    </v-row>

    <!-- Preview dialog -->
    <v-dialog v-model="previewDialog" max-width="900" aria-labelledby="preview-title">
      <v-card>
        <v-card-title id="preview-title">{{ previewTitle }}</v-card-title>
        <v-card-text class="preview-container">
          <div v-if="previewLoading" class="d-flex align-center justify-center preview-placeholder">
            <v-progress-circular indeterminate color="primary" />
          </div>
          <v-img
            v-if="previewUrl"
            :src="previewUrl"
            alt="Preview"
            max-height="600"
            contain
            @load="handlePreviewLoad"
            @error="handlePreviewError"
          />
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" color="primary" @click="previewDialog = false">Close</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- FITS Header dialog -->
    <v-dialog v-model="headerDialog" max-width="800" aria-labelledby="header-title">
      <v-card>
        <v-card-title id="header-title">{{ headerTitle || 'FITS Header' }}</v-card-title>
        <v-card-text>
          <v-alert v-if="headerError" type="error" variant="tonal">{{ headerError }}</v-alert>
          <v-skeleton-loader v-else-if="headerLoading" type="table" />
          <template v-else>
            <v-table density="compact">
              <thead>
                <tr>
                  <th class="text-primary" style="width: 30%">Key</th>
                  <th class="text-primary">Value</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="([k, v], idx) in headerEntries" :key="k || idx">
                  <td class="font-mono">{{ k }}</td>
                  <td class="font-mono">{{ formatHeaderValue(v) }}</td>
                </tr>
              </tbody>
            </v-table>
            <div v-if="!headerEntries.length" class="text-body-small text-secondary">No header data.</div>
          </template>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" color="primary" @click="headerDialog = false">Close</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Tag Edit Dialog -->
    <v-dialog v-model="tagDialog" max-width="500px" @keydown.esc.prevent="closeTagDialog" aria-labelledby="edit-tags-title">
      <v-card>
        <v-card-title id="edit-tags-title">Edit Tags</v-card-title>
        <v-card-text role="group" aria-labelledby="tags-title">
        <h3 id="tags-title" class="sr-only">Select tags for this object</h3>
          <v-checkbox
            v-for="(tag, idx) in availableTags"
            :key="tag?.pk || tag?.name || idx"
            v-model="selectedTags"
            :value="tag?.pk"
            :label="tag?.name"
            :color="tag?.color"
          ></v-checkbox>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="closeTagDialog" ref="tagCloseBtn">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="savingTags" @click="saveTags">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Edit Notes Dialog -->
    <v-dialog v-model="notesDialog" max-width="640" @keydown.esc.prevent="closeNotesDialog" aria-labelledby="edit-notes-title">
      <v-card>
        <v-card-title id="edit-notes-title">Edit Notes</v-card-title>
        <v-card-text>
          <v-textarea
            v-model="newNote"
            label="Notes"
            variant="outlined"
            rows="8"
            auto-grow
            clearable
          />
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="closeNotesDialog" ref="notesCloseBtn">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="savingNotes" @click="saveNotes">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script setup>
import { ITEMS_PER_PAGE_OPTIONS } from '@/utils/pagination'
import { ref, onMounted, computed, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/services/api'
import { useAuthStore } from '@/store/auth'
import { useNotifyStore } from '@/store/notify'
import { buildDownloadPrepMessage } from '@/config/downloadJobs'
import { pollDownloadJobUntilReady } from '@/utils/downloadJobPoll'
import DataFileQuickActions from '@/components/datafiles/DataFileQuickActions.vue'
import { exposureTypeColor, formatDuration } from '@/constants/classification'
import { equatorialToGalactic } from '@/utils/coordinates'
import { formatDateOnly, parseApiDateTime } from '@/utils/datetime'
import TagChip from '@/components/ui/TagChip.vue'
import FilterChip from '@/components/ui/FilterChip.vue'
import FilterSummaryTable from '@/components/ui/FilterSummaryTable.vue'
import NotesTagsRow from '@/components/ui/NotesTagsRow.vue'
import SpectraSummaryTable from '@/components/ui/SpectraSummaryTable.vue'
import { confirmAction } from '@/composables/useConfirm'

const route = useRoute()
const authStore = useAuthStore()
const notify = useNotifyStore()
const canEditBasic = computed(() => authStore.hasPerm('acl_object_detail_edit_basic'))
const canEditNotes = computed(() => authStore.hasPerm('acl_object_detail_edit_notes'))
const canEditTags = computed(() => authStore.hasPerm('acl_object_detail_edit_tags'))
const canSimbadReanalyze = computed(() => authStore.hasPerm('acl_object_simbad_reanalyze'))
const canObjectAdminEdit = computed(() => authStore.hasPerm('acl_object_admin_edit'))
const canSimbadIdentifiers = computed(() => authStore.hasPerm('acl_object_simbad_identifiers'))
const canDeleteAliases = computed(() => authStore.hasPerm('acl_object_delete_aliases'))
const clearingOverrides = ref(false)
const clearingSingleOverride = ref({})

// Reactive data
const object = ref(null)
const aliases = ref([])
const observationRuns = ref([])
const dataFiles = ref([])
// Data overview in the summary row: light frames per filter and spectra per instrument (tabs if both)
const hasFilterSummary = computed(() => !!object.value?.filter_summary?.some(f => f.filter))
const hasSpectraSummary = computed(() => !!object.value?.spectra_summary?.length)
const hasDataSummary = computed(() => hasFilterSummary.value || hasSpectraSummary.value)
const summaryTab = ref('filters')
const showFilterSummary = computed(() => hasFilterSummary.value
  && (!hasSpectraSummary.value || summaryTab.value === 'filters'))
const availableTags = ref([])
const selectedTags = ref([])
const tagDialog = ref(false)
const tagCloseBtn = ref(null)
const notesDialog = ref(false)
const newNote = ref('')
const notesCloseBtn = ref(null)
const showObservationRuns = ref(false)
const showDataFiles = ref(false)
const loadingObservationRuns = ref(false)
const loadingDataFiles = ref(false)
const aladinLoading = ref(true)
const solarImageFailed = ref(false)

const isSolarSystemObject = computed(() => object.value?.object_type === 'SO')
const shouldShowSolarImage = computed(() =>
  isSolarSystemObject.value &&
  !!object.value?.has_solar_system_image &&
  !solarImageFailed.value,
)
const solarImageSrc = computed(() => {
  if (!shouldShowSolarImage.value) return ''
  const id = object.value?.pk ?? object.value?.id
  if (object.value?.solar_system_image_url) return object.value.solar_system_image_url
  if (id != null) return api.getObjectSolarImageUrl(id)
  return ''
})

const onSolarImageError = () => {
  solarImageFailed.value = true
  nextTick(() => initializeAladinLite())
}

const initSkyMapOrSolarImage = () => {
  solarImageFailed.value = false
  if (shouldShowSolarImage.value) {
    aladinLoading.value = false
    return
  }
  nextTick(() => initializeAladinLite())
}
const objDfPage = ref(1)
const objDfItemsPerPage = ref(10)
const objDfSortBy = ref([{ key: 'obs_date', order: 'desc' }])
// Client-side pagination for Observation Runs table
const runPage = ref(1)
const runItemsPerPage = ref(10)
const basicDialog = ref(false)
const savingBasic = ref(false)
const savingTags = ref(false)
const savingNotes = ref(false)
const basicCloseBtn = ref(null)
const editObjectType = ref(null)
const editSpectroscopy = ref(false)
const editPhotometry = ref(false)

// Admin object edit
const objectEditDialog = ref(false)
const objectEditSaving = ref(false)
const objectEditForm = ref({
  name: '',
  is_public: true,
  ra: 0,
  dec: 0,
  first_hjd: 0,
  raHms: '',
  decDms: '',
})

// Delete all aliases
const deleteAliasesDialog = ref(false)
const deletingAliases = ref(false)

// SIMBAD identifier update (separate dialog)
const simbadIdentifiersDialog = ref(false)
const simbadMatchMethod = ref('name')
const simbadDryRun = ref(true)
const simbadUpdating = ref(false)
const simbadResult = ref(null)

// Re-analyse object from SIMBAD (coordinates)
const reanalyseLoading = ref(false)

// Computed properties
const isAuthenticated = computed(() => authStore.isAuthenticated)
// Light frames by effective exposure type, summed on the server (the loaded file list may be partial)
const totalExposureTime = computed(() => formatDuration(object.value?.light_expo_time))

const hasCoordinates = (o) => o && o.ra != null && o.dec != null && o.ra !== -1 && o.dec !== -1

// Galactic coordinates (IAU 1958 / J2000 pole), not meaningful for solar system objects
const galacticCoords = computed(() => {
  const o = object.value
  if (!hasCoordinates(o) || isSolarSystemObject.value) return ''
  const { l, b } = equatorialToGalactic(o.ra, o.dec)
  return `${l.toFixed(2)}°, ${b >= 0 ? '+' : ''}${b.toFixed(2)}°`
})

// First start and last end of the runs this object appears in
const observedPeriod = computed(() => {
  const runs = Array.isArray(observationRuns.value) ? observationRuns.value : []
  const times = (field) => runs
    .map(r => parseApiDateTime(r?.[field]))
    .filter(d => d && !Number.isNaN(d.getTime()))
    .map(d => d.getTime())
  const starts = times('start_time')
  const ends = times('end_time')
  if (!starts.length) return '—'
  const first = formatDateOnly(new Date(Math.min(...starts)))
  const last = formatDateOnly(new Date(Math.max(...(ends.length ? ends : starts))))
  return first === last ? first : `${first} – ${last}`
})

const internalIdentifiers = computed(() => {
  if (!aliases.value.length) return 'None'
  return aliases.value
    .filter(alias => alias.info_from_header)
    .map(alias => alias.name)
    .join(', ')
})

// Extract SIMBAD common name from "NAME xyz" alias pattern
const simbadCommonName = computed(() => {
  const identifiers = object.value?.identifiers || object.value?.identifier_set || []
  const nameAlias = identifiers.find(id => id?.name?.startsWith('NAME '))
  if (nameAlias) {
    return nameAlias.name.replace(/^NAME\s+/, '')
  }
  return null
})

// Display title: "internal name (SIMBAD name)" or just "internal name"
// Only show SIMBAD name if it differs from the internal name
const displayTitle = computed(() => {
  const name = object.value?.name || 'Object'
  const simbadName = simbadCommonName.value
  if (simbadName && simbadName.toLowerCase() !== name.toLowerCase()) {
    return `${name} (${simbadName})`
  }
  return name
})

const objectTypeOptions = [
  { title: 'Galaxy', value: 'GA' },
  { title: 'Star Cluster', value: 'SC' },
  { title: 'Nebula', value: 'NE' },
  { title: 'Star', value: 'ST' },
  { title: 'Solar System', value: 'SO' },
  { title: 'Other', value: 'OT' },
  { title: 'Unknown', value: 'UK' },
]

// Convert HMS to degrees for RA
const hmsToDeg = (hms) => {
  if (!hms || typeof hms !== 'string') return null
  const m = hms.trim().match(/^(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/)
  if (!m) return null
  const h = Number(m[1])
  const mi = Number(m[2])
  const s = Number(m[3])
  if (!Number.isFinite(h) || !Number.isFinite(mi) || !Number.isFinite(s)) return null
  if (h >= 24 || mi >= 60 || s >= 60) return null
  return (h + mi / 60 + s / 3600) * 15
}

// Convert DMS to degrees for Dec
const dmsToDeg = (dms) => {
  if (!dms || typeof dms !== 'string') return null
  const m = dms.trim().match(/^([+\-]?)(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/)
  if (!m) return null
  const sign = m[1] === '-' ? -1 : 1
  const d = Number(m[2])
  const mi = Number(m[3])
  const s = Number(m[4])
  if (!Number.isFinite(d) || !Number.isFinite(mi) || !Number.isFinite(s)) return null
  if (d > 90 || mi >= 60 || s >= 60) return null
  return sign * (d + mi / 60 + s / 3600)
}

// Convert degrees to HMS for RA
const degToHms = (deg) => {
  if (deg === null || deg === undefined || deg === -1) return ''
  const hours = Math.floor(deg / 15)
  const minutes = Math.floor((deg % 15) * 4)
  const seconds = ((deg % 15) * 4 - minutes) * 60
  return `${hours.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds.toFixed(1)}`
}

// Convert degrees to DMS for Dec
const degToDms = (deg) => {
  if (deg === null || deg === undefined || deg === -1) return ''
  const sign = deg >= 0 ? '+' : '-'
  const absDec = Math.abs(deg)
  const degrees = Math.floor(absDec)
  const minutes = Math.floor((absDec - degrees) * 60)
  const seconds = ((absDec - degrees) * 60 - minutes) * 60
  return `${sign}${degrees.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds.toFixed(1)}`
}

const convertRaHmsToDeg = () => {
  if (objectEditForm.value.raHms) {
    const deg = hmsToDeg(objectEditForm.value.raHms)
    if (deg !== null) {
      objectEditForm.value.ra = deg
    }
  }
}

const convertDecDmsToDeg = () => {
  if (objectEditForm.value.decDms) {
    const deg = dmsToDeg(objectEditForm.value.decDms)
    if (deg !== null) {
      objectEditForm.value.dec = deg
    }
  }
}

const openObjectEdit = () => {
  if (!object.value) return
  const ra = object.value.ra ?? 0
  const dec = object.value.dec ?? 0
  objectEditForm.value = {
    name: object.value.name || '',
    is_public: object.value.is_public ?? true,
    ra: ra,
    dec: dec,
    first_hjd: object.value.first_hjd ?? 0,
    raHms: degToHms(ra),
    decDms: degToDms(dec),
  }
  objectEditDialog.value = true
}

const openSimbadIdentifiersDialog = () => {
  if (!object.value?.pk || !canSimbadIdentifiers.value) return
  simbadMatchMethod.value = 'name'
  simbadDryRun.value = true
  simbadResult.value = null
  simbadIdentifiersDialog.value = true
}

const updateIdentifiersFromSimbad = async () => {
  if (!object.value) return
  try {
    simbadUpdating.value = true
    simbadResult.value = null
    const result = await api.adminUpdateObjectIdentifiers(
      object.value.pk || object.value.id,
      simbadMatchMethod.value,
      simbadDryRun.value
    )
    simbadResult.value = result
    if (!simbadDryRun.value && result.success) {
      // Reload object to get updated identifiers
      await loadObject()
      try { notify.success('Identifiers updated from SIMBAD') } catch {}
    }
  } catch (e) {
    console.error('Error updating identifiers from SIMBAD', e)
    simbadResult.value = {
      error: e?.message || 'Failed to update identifiers from SIMBAD',
    }
    try { notify.error('Failed to update identifiers from SIMBAD') } catch {}
  } finally {
    simbadUpdating.value = false
  }
}

const saveObjectEdit = async () => {
  if (!object.value || !canObjectAdminEdit.value) return
  try {
    objectEditSaving.value = true
    const payload = {
      name: objectEditForm.value.name,
      is_public: !!objectEditForm.value.is_public,
      ra: objectEditForm.value.ra,
      dec: objectEditForm.value.dec,
      first_hjd: objectEditForm.value.first_hjd,
    }
    await api.updateObject(object.value.pk || object.value.id, payload)
    await loadObject() // Reload to get updated data
    objectEditDialog.value = false
    try { notify.success('Object updated') } catch {}
  } catch (e) {
    console.error('Error saving object edit', e)
    try { notify.error('Failed to update object') } catch {}
  } finally {
    objectEditSaving.value = false
  }
}

const openBasicDialog = () => {
  editObjectType.value = object.value?.object_type || null
  editSpectroscopy.value = !!object.value?.spectroscopy
  editPhotometry.value = !!object.value?.photometry
  basicDialog.value = true
}

const closeBasicDialog = () => {
  basicDialog.value = false
  try {
    const el = basicCloseBtn.value
    if (el && typeof el.focus === 'function') setTimeout(() => el.focus(), 0)
  } catch {}
}

const saveBasicData = async () => {
  if (!object.value || !canEditBasic.value) return
  try {
    savingBasic.value = true
    const payload = {
      object_type: editObjectType.value,
      spectroscopy: editSpectroscopy.value,
      photometry: editPhotometry.value,
    }
    await api.updateObject(object.value.pk || object.value.id, payload)
    const updated = await api.getObject(object.value.pk || object.value.id)
    object.value = updated
    basicDialog.value = false
    try { notify.success('Basic data updated') } catch {}
  } catch (e) {
    console.error('Error saving basic data', e)
  } finally {
    savingBasic.value = false
  }
}

const reanalyseObjectFromSimbad = async () => {
  if (!object.value?.pk || !canObjectAdminEdit.value) return
  reanalyseLoading.value = true
  try {
    const result = await api.adminReanalyseObject(object.value.pk)
    if (result?.success) {
      const parts = []
      if (result.new_name) parts.push(`name: ${result.new_name}`)
      if (result.object_type) parts.push(`type: ${result.object_type}`)
      if (result.identifiers_created) parts.push(`${result.identifiers_created} identifier(s)`)
      if (result.star_verification_updated) parts.push('star verification updated')
      notify.success(parts.length ? `Re-analysed: ${parts.join(', ')}` : 'Re-analysed')
      await loadObject()
    } else {
      notify.error(result?.error || 'Re-analysis failed')
    }
  } catch (e) {
    console.error('Reanalyse from SIMBAD failed', e)
    notify.error(e?.message || 'Re-analysis failed')
  } finally {
    reanalyseLoading.value = false
  }
}

// Table headers
const observationRunHeaders = [
  { title: 'Date', key: 'name', sortable: true },
  { title: 'Nobs', key: 'n_fits', sortable: true },
  { title: 'Exposure Time [s]', key: 'expo_time', sortable: true },
  { title: 'Tags', key: 'tags', sortable: false },
  { title: 'Status', key: 'reduction_status', sortable: true }
]

const dataFileHeaders = [
  // replaced by objectDataFileHeaders below
]

const objectDataFileHeaders = [
  { title: '', key: 'select', sortable: false, width: 48 },
  { title: 'File Name', key: 'file_name', sortable: true },
  { title: 'Date', key: 'obs_date', sortable: true },
  { title: 'Target', key: 'main_target', sortable: true },
  { title: 'Coordinates', key: 'coordinates', sortable: false },
  { title: 'File Type', key: 'file_type', sortable: true },
  { title: 'Binning', key: 'binning', sortable: true },
  { title: 'Instrument', key: 'instrument', sortable: true },
  { title: 'Filter', key: 'filter_normalized', sortable: true },
  { title: 'Exposure Type', key: 'effective_exposure_type_display', sortable: true },
  { title: 'Exp. Time', key: 'exptime', sortable: true },
  { title: 'Plate', key: 'plate_solved', sortable: true },
  { title: 'Tools', key: 'tools', sortable: false, align: 'end' },
]

// Methods
const loadObject = async () => {
  try {
    const objectId = route.params.id
    object.value = await api.getObject(objectId)
    await loadAliases(objectId)
    await loadObservationRuns(objectId)
    await loadDataFiles(objectId)
    await loadAvailableTags()
    initSkyMapOrSolarImage()
  } catch (error) {
    console.error('Error loading object:', error)
  }
}

const confirmDeleteAllAliases = () => {
  deleteAliasesDialog.value = true
}

const deleteAllAliases = async () => {
  const objectId = route.params.id
  if (!objectId) return
  try {
    deletingAliases.value = true
    await api.adminDeleteObjectAliases(objectId)
    notify.success('All aliases deleted.')
    deleteAliasesDialog.value = false
    await loadObject()
  } catch (e) {
    const msg = e?.data?.error || e?.data?.detail || e?.message || 'Failed to delete aliases'
    notify.error(msg)
  } finally {
    deletingAliases.value = false
  }
}

const loadAliases = async (objectId) => {
  try {
    // Try to derive aliases from object.identifiers if provided by API
    if (Array.isArray(object.value?.identifiers)) {
      aliases.value = object.value.identifiers
        .filter(id => id && id.info_from_header === false)
        .map(id => ({ pk: id.pk || id.id, name: id.name, href: id.href }))
    } else if (Array.isArray(object.value?.identifier_set)) {
      aliases.value = object.value.identifier_set
        .filter(id => id && id.info_from_header === false)
        .map(id => ({ pk: id.pk || id.id, name: id.name, href: id.href }))
    } else {
    aliases.value = []
    }
  } catch (error) {
    console.error('Error loading aliases:', error)
    aliases.value = []
  }
}

const loadObservationRuns = async (objectId) => {
  try {
    loadingObservationRuns.value = true
    const response = await api.getObjectObservationRuns(objectId)
    observationRuns.value = response
  } catch (error) {
    console.error('Error loading observation runs:', error)
  } finally {
    loadingObservationRuns.value = false
  }
}

const loadDataFiles = async (objectId) => {
  try {
    loadingDataFiles.value = true
    const response = await api.getObjectDataFiles(objectId)
    dataFiles.value = response
  } catch (error) {
    console.error('Error loading data files:', error)
  } finally {
    loadingDataFiles.value = false
  }
}

const loadAvailableTags = async () => {
  try {
    const data = await api.getTags()
    availableTags.value = Array.isArray(data?.results) ? data.results : (Array.isArray(data) ? data : [])
    if (Array.isArray(object.value?.tags)) {
      selectedTags.value = object.value.tags
        .map(t => (t && typeof t === 'object' ? t.pk : null))
        .filter(v => v != null)
    }
  } catch (error) {
    console.error('Error loading tags:', error)
  }
}

const initializeAladinLite = () => {
  // Check if coordinates are available
  if (!object.value?.ra || !object.value?.dec) {
    const aladinDiv = document.getElementById('aladin-lite-div')
    if (aladinDiv) {
      aladinDiv.innerHTML = `
        <div style="padding: 20px; text-align: center; color: rgba(var(--v-theme-on-surface), 0.7);">
          <p>No coordinates available for sky map</p>
        </div>
      `
    }
    aladinLoading.value = false
    return
  }

  // The script comes from the CDS server: when that is down the request neither loads nor fails for
  // minutes, so give up after a fixed time instead of spinning forever. A late load is ignored.
  const LOAD_TIMEOUT_MS = 15000
  let settled = false
  const loadTimer = setTimeout(() => handleLoadError('timeout'), LOAD_TIMEOUT_MS)

  // Helper function to initialize Aladin using A.init promise
  const initAladin = () => {
    if (settled) return
    if (window.A && window.A.init) {
      window.A.init
        .then(() => {
          if (settled) return
          settled = true
          clearTimeout(loadTimer)
          try {
            window.A.aladin('#aladin-lite-div', {
              survey: 'P/DSS2/color',
              fov: 0.5,
              target: `${object.value.ra} ${object.value.dec}`,
              showZoomControl: false,
              showLayersControl: false,
              showGotoControl: false,
              showFrame: false
            })
            aladinLoading.value = false
          } catch (error) {
            console.error('Error initializing Aladin Lite:', error)
            const aladinDiv = document.getElementById('aladin-lite-div')
            if (aladinDiv) {
              aladinDiv.innerHTML = `
                <div style="padding: 20px; text-align: center; color: rgba(var(--v-theme-on-surface), 0.7);">
                  <p>Sky Map not available</p>
                  <p>Coordinates: ${formatRA(object.value.ra)} ${formatDec(object.value.dec)}</p>
                </div>
              `
            }
            aladinLoading.value = false
          }
        })
        .catch((error) => {
          console.error('Error waiting for Aladin initialization:', error)
          handleLoadError()
        })
    } else {
      // A.init not available yet, wait and retry
      const maxRetries = 100 // 100 retries * 100ms = 10 seconds timeout
      let retryCount = 0
      const checkAndInit = () => {
        if (window.A && window.A.init) {
          initAladin()
        } else if (retryCount < maxRetries) {
          retryCount++
          setTimeout(checkAndInit, 100)
        } else {
          handleLoadError()
        }
      }
      checkAndInit()
    }
  }

  // Check if script is already loaded
  if (window.A && window.A.init) {
    // Script already loaded, initialize directly
    initAladin()
    return
  }

  // Check if script is already being loaded
  const existingScript = document.querySelector('script[src*="aladin.js"]')
  if (existingScript) {
    // Script is already being loaded, wait for it
    const maxRetries = 100
    let retryCount = 0
    const waitForScript = () => {
      if (window.A && window.A.init) {
        initAladin()
      } else if (retryCount < maxRetries) {
        retryCount++
        setTimeout(waitForScript, 100)
      } else {
        handleLoadError()
      }
    }
    waitForScript()
    return
  }

  // Load the script dynamically
  const script = document.createElement('script')
  script.type = 'text/javascript'
  script.src = 'https://aladin.cds.unistra.fr/AladinLite/api/v3/latest/aladin.js'
  script.charset = 'utf-8'
  script.onload = () => {
    // Wait for A.init to be available
    initAladin()
  }
  script.onerror = () => {
    handleLoadError()
  }
  document.head.appendChild(script)

  function handleLoadError(reason) {
    if (settled) return
    settled = true
    clearTimeout(loadTimer)
    console.warn('Aladin Lite script failed to load or initialize', reason || '')
    const aladinDiv = document.getElementById('aladin-lite-div')
    if (aladinDiv) {
      aladinDiv.innerHTML = `
        <div style="padding: 20px; text-align: center; color: rgba(var(--v-theme-on-surface), 0.7);">
          <p>Sky Map could not be loaded${reason === 'timeout' ? ' (sky map service not reachable)' : ''}</p>
          <p>Coordinates: ${formatRA(object.value.ra)} ${formatDec(object.value.dec)}</p>
        </div>
      `
    }
    aladinLoading.value = false
  }
}

const openTagDialog = () => {
  tagDialog.value = true
}

const closeTagDialog = () => {
  tagDialog.value = false
  try {
    const el = tagCloseBtn.value
    if (el && typeof el.focus === 'function') setTimeout(() => el.focus(), 0)
  } catch {}
}

const saveTags = async () => {
  if (!canEditTags.value || savingTags.value) return
  savingTags.value = true
  try {
    const objectId = route.params.id
    await api.updateObject(objectId, { tag_ids: selectedTags.value })
    await loadObject() // Reload to get updated tags
    tagDialog.value = false
    try { notify.success('Tags updated') } catch {}
  } catch (error) {
    console.error('Error saving tags:', error)
  } finally {
    savingTags.value = false
  }
}

// Override flags
const hasAnyOverride = computed(() => {
  if (!object.value) return false
  return !!(object.value.name_override || object.value.is_public_override || 
           object.value.ra_override || object.value.dec_override ||
           object.value.first_hjd_override || object.value.is_main_override ||
           object.value.photometry_override || object.value.spectroscopy_override ||
           object.value.simbad_resolved_override || object.value.object_type_override ||
           object.value.note_override)
})

// Collapsible Override Flags
const showOverrideFlags = ref(false)
const toggleOverrideFlags = () => {
  showOverrideFlags.value = !showOverrideFlags.value
}
const expandOverrideFlagsIfCollapsed = () => {
  if (!showOverrideFlags.value) {
    showOverrideFlags.value = true
  }
}

const clearSingleOverride = async (fieldName) => {
  if (!canObjectAdminEdit.value || !object.value?.pk) return
  const key = fieldName
  clearingSingleOverride.value[key] = true
  try {
    await api.adminClearOverrideFlag('object', object.value.pk, fieldName)
    notify.success(`Override flag for ${fieldName} cleared`)
    await loadObject()
  } catch (e) {
    notify.error(`Failed to clear override flag for ${fieldName}`)
  } finally {
    clearingSingleOverride.value[key] = false
  }
}

const clearAllOverrides = async () => {
  if (!canObjectAdminEdit.value || !object.value?.pk) return
  const ok = await confirmAction({
    title: 'Clear all override flags of this object?',
    text: 'The values stay as they are, but automatic updates (header analysis, SIMBAD, re-evaluation) may change them again.',
    confirmText: 'Clear overrides',
    color: 'warning',
  })
  if (!ok) return
  clearingOverrides.value = true
  try {
    await api.adminClearAllOverrides('object', object.value.pk)
    notify.success('All override flags cleared')
    await loadObject()
  } catch (e) {
    notify.error('Failed to clear override flags')
  } finally {
    clearingOverrides.value = false
  }
}

const toggleObservationRuns = () => {
  showObservationRuns.value = !showObservationRuns.value
}

const toggleDataFiles = () => {
  showDataFiles.value = !showDataFiles.value
}

const expandRunsIfCollapsed = () => {
  if (!showObservationRuns.value) showObservationRuns.value = true
}

const expandDataFilesIfCollapsed = () => {
  if (!showDataFiles.value) showDataFiles.value = true
}

const openNotesDialog = () => {
  newNote.value = object.value?.note || ''
  notesDialog.value = true
}

const closeNotesDialog = () => {
  notesDialog.value = false
  try {
    const el = notesCloseBtn.value
    if (el && typeof el.focus === 'function') setTimeout(() => el.focus(), 0)
  } catch {}
}

const saveNotes = async () => {
  if (!canEditNotes.value || savingNotes.value) return
  savingNotes.value = true
  try {
    const objectId = route.params.id
    await api.updateObject(objectId, { note: newNote.value })
    await loadObject()
    notesDialog.value = false
    try { notify.success('Notes updated') } catch {}
  } catch (error) {
    console.error('Error saving notes:', error)
  } finally {
    savingNotes.value = false
  }
}

// Utility functions
const formatRA = (ra) => {
  if (!ra || ra === -1) return 'N/A'
  const hours = Math.floor(ra / 15)
  const minutes = Math.floor((ra % 15) * 4)
  const seconds = ((ra % 15) * 4 - minutes) * 60
  return `${hours.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds.toFixed(1).padStart(4, '0')}`
}

const formatDec = (dec) => {
  if (!dec || dec === -1) return 'N/A'
  const sign = dec >= 0 ? '+' : '-'
  const absDec = Math.abs(dec)
  const degrees = Math.floor(absDec)
  const minutes = Math.floor((absDec - degrees) * 60)
  const seconds = ((absDec - degrees) * 60 - minutes) * 60
  return `${sign}${degrees.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds.toFixed(1).padStart(4, '0')}`
}

const formatDate = (date) => {
  if (!date) return 'N/A'
  return new Date(date).toLocaleDateString()
}

const getExposureTypeColor = exposureTypeColor

const formatExposureTime = (time, decimals = null) => {
  if (time == null || time === '' || Number(time) === 0) return '-'
  const n = Number(time)
  if (Number.isNaN(n)) return '-'
  if (decimals != null) return n.toFixed(decimals)
  if (n >= 1) return n.toString()
  return n.toFixed(2)
}

// Count helpers (robust to numeric strings)
const getCount = (item, keys) => {
  for (const k of keys) {
    const v = item?.[k]
    if (typeof v === 'number') return v
    if (typeof v === 'string') {
      const s = v.trim()
      if (s !== '' && !Number.isNaN(Number(s))) return Number(s)
    }
  }
  return 0
}
const getOtherCount = (item) => {
  const total = getCount(item, ['n_total', 'n_datafiles', 'n_files', 'files'])
  const li = getCount(item, ['n_light', 'lights'])
  const fl = getCount(item, ['n_flat', 'flats'])
  const da = getCount(item, ['n_dark', 'darks'])
  const other = total - (li + fl + da)
  return other >= 0 ? other : 0
}

const formatRunName = (run) => {
  if (!run?.start_time || !run?.end_time) return run?.name
  const norm = (s) => {
    if (!s) return ''
    let x = String(s).split('.')[0].replace('T', ' ').replace('Z', '')
    const [d, tRaw] = x.split(' ')
    const t = (tRaw || '')
    const hm = t.includes(':') ? t.slice(0, 5) : t
    return { d: d || '', t: hm }
  }
  const s = norm(run.start_time)
  const e = norm(run.end_time)
  const startStr = s.d ? `${s.d} ${s.t}` : s.t
  const endStr = e.t
  return `${startStr}-${endStr}`
}

const formatRunNameFromId = (name) => {
  if (!name) return name
  const digits = String(name).replace(/\D/g, '')
  if (digits.length >= 8) {
    return `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`
  }
  return name
}

const getStatusColor = (status) => {
  const colors = {
    'FR': 'success',
    'PR': 'warning',
    'ER': 'error',
    'NE': 'cat-gray'
  }
  return colors[status] || 'cat-gray'
}

const getStatusIcon = (status) => {
  const icons = {
    'FR': 'mdi-check-circle',
    'PR': 'mdi-clock',
    'ER': 'mdi-alert-circle',
    'NE': 'mdi-minus-circle'
  }
  return icons[status] || 'mdi-minus-circle'
}

const normalizedObjectTags = computed(() => {
  if (!Array.isArray(object.value?.tags)) return []
  return object.value.tags
    .map(t => (t && typeof t === 'object') ? t : null)
    .filter(Boolean)
})

// Lifecycle
onMounted(() => {
  loadObject()
})

// Filters state and helpers
const dfFilterRunIds = ref([])
const dfFilterFileName = ref('')
const dfFilterType = ref('')
const dfFilterInstrument = ref('')
const dfFilterImageFilter = ref(null)
const dfFilterBinning = ref(null)
const dfFilterExposureTypes = ref([])
const dfFilterSpectroscopy = ref(null)
const dfFilterExpMin = ref(null)
const dfFilterExpMax = ref(null)
const dfFilterTime = ref('')
const dfFilterPlateSolved = ref(null)
// removed pixel filters

const exposureTypeOptions = [
  { title: 'Light (LI)', value: 'LI' },
  { title: 'Arc Frame (WA)', value: 'WA' },
  { title: 'Flat (FL)', value: 'FL' },
  { title: 'Dark (DA)', value: 'DA' },
  { title: 'Bias (BI)', value: 'BI' },
  { title: 'Unknown (UK)', value: 'UK' },
]
const spectroscopyOptions = [
  { title: 'Yes', value: true },
  { title: 'No', value: false },
]
const plateSolvedOptions = [
  { title: 'Yes', value: true },
  { title: 'No', value: false },
]

// no pixel count parsing needed anymore

const dfObservationRunFilterItems = computed(() => {
  const runs = Array.isArray(observationRuns.value) ? observationRuns.value : []
  return runs
    .map((r) => ({
      title: formatRunName(r) || r.name || `Run ${r.pk || r.id}`,
      value: r.pk || r.id,
    }))
    .filter((x) => x.value != null)
})

// Choices of the filter select: filters of the object's files (also flats), in display order
const dfFilterNameItems = computed(() => {
  const counts = new Map()
  for (const f of (Array.isArray(dataFiles.value) ? dataFiles.value : [])) {
    if (f?.filter_normalized) counts.set(f.filter_normalized, (counts.get(f.filter_normalized) || 0) + 1)
  }
  const order = (object.value?.filter_summary || []).map(s => s.filter)
  const rank = (name) => (order.includes(name) ? order.indexOf(name) : order.length)
  return [...counts.entries()]
    .sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]))
    .map(([name, n]) => ({ title: `${name} (${n})`, value: name }))
})

const getDatafileRunId = (file) => {
  const run = file?.observation_run
  if (run == null || run === '') return null
  if (typeof run === 'object') return run.pk ?? run.id ?? null
  const n = Number(run)
  return Number.isNaN(n) ? null : n
}

const filteredDataFiles = computed(() => {
  let items = Array.isArray(dataFiles.value) ? dataFiles.value.slice() : []
  if (Array.isArray(dfFilterRunIds.value) && dfFilterRunIds.value.length) {
    const runSet = new Set(dfFilterRunIds.value.map((id) => Number(id)))
    items = items.filter((f) => {
      const rid = getDatafileRunId(f)
      return rid != null && runSet.has(rid)
    })
  }
  const name = (dfFilterFileName.value || '').toLowerCase()
  if (name) items = items.filter(f => (f.file_name || '').toLowerCase().includes(name))
  const ftype = (dfFilterType.value || '').toLowerCase()
  if (ftype) items = items.filter(f => (f.file_type || '').toLowerCase().includes(ftype))
  const instr = (dfFilterInstrument.value || '').toLowerCase()
  if (instr) items = items.filter(f => (f.instrument || '').toLowerCase().includes(instr))
  if (dfFilterImageFilter.value) items = items.filter(f => f.filter_normalized === dfFilterImageFilter.value)
  if (dfFilterBinning.value) {
    items = items.filter(f => (f.binning || '').toLowerCase() === String(dfFilterBinning.value).toLowerCase())
  }
  if (Array.isArray(dfFilterExposureTypes.value) && dfFilterExposureTypes.value.length) {
    const set = new Set(dfFilterExposureTypes.value)
    items = items.filter(f => set.has(f.effective_exposure_type || f.exposure_type))
  }
  if (dfFilterSpectroscopy.value !== null && dfFilterSpectroscopy.value !== undefined && dfFilterSpectroscopy.value !== '') {
    items = items.filter(f => Boolean(f.spectroscopy) === Boolean(dfFilterSpectroscopy.value))
  }
  if (dfFilterExpMin.value != null && dfFilterExpMin.value !== '') {
    items = items.filter(f => (f.exptime || 0) >= Number(dfFilterExpMin.value))
  }
  if (dfFilterExpMax.value != null && dfFilterExpMax.value !== '') {
    items = items.filter(f => (f.exptime || 0) <= Number(dfFilterExpMax.value))
  }
  const timeStr = (dfFilterTime.value || '').toLowerCase().trim()
  if (timeStr) {
    items = items.filter(f => (f.obs_date || '').toLowerCase().includes(timeStr))
  }
  if (dfFilterPlateSolved.value !== null && dfFilterPlateSolved.value !== undefined && dfFilterPlateSolved.value !== '') {
    items = items.filter(f => Boolean(f.plate_solved) === Boolean(dfFilterPlateSolved.value))
  }
  return items
})

/** Parse DataFile obs_date (often "YYYY-MM-DD HH:mm:ss") to ms for sorting. */
const parseDatafileObsDateMs = (value) => {
  if (value == null || value === '') return 0
  if (value instanceof Date) {
    const t = value.getTime()
    return Number.isFinite(t) ? t : 0
  }
  let s = String(value).trim()
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) {
    s = s.replace(' ', 'T')
    if (!/[zZ]|[+-]\d{2}:\d{2}$/.test(s)) s += 'Z'
  }
  const t = Date.parse(s)
  return Number.isFinite(t) ? t : 0
}

const objDfCustomKeySort = {
  obs_date: (a, b) => parseDatafileObsDateMs(a) - parseDatafileObsDateMs(b),
  exptime: (a, b) => (Number(a) || 0) - (Number(b) || 0),
  plate_solved: (a, b) => (a ? 1 : 0) - (b ? 1 : 0),
}

// Sort function for data files (pagination / select-all; mirrors custom-key-sort)
const sortDataFiles = (items, sortBy) => {
  if (!sortBy || sortBy.length === 0) return items
  
  const sorted = [...items]
  const sort = sortBy[0]
  const key = sort.key
  const order = sort.order === 'desc' ? -1 : 1
  
  sorted.sort((a, b) => {
    let cmp = 0
    if (key === 'obs_date') {
      cmp = parseDatafileObsDateMs(a.obs_date) - parseDatafileObsDateMs(b.obs_date)
    } else if (key === 'exptime') {
      cmp = (Number(a.exptime) || 0) - (Number(b.exptime) || 0)
    } else if (key === 'binning') {
      const parseBinning = (bin) => {
        if (!bin) return 0
        const match = String(bin).match(/(\d+)x(\d+)/)
        return match ? parseInt(match[1], 10) * parseInt(match[2], 10) : 0
      }
      cmp = parseBinning(a.binning) - parseBinning(b.binning)
    } else if (key === 'effective_exposure_type_display') {
      const aVal = a.effective_exposure_type_display || a.exposure_type || ''
      const bVal = b.effective_exposure_type_display || b.exposure_type || ''
      cmp = String(aVal).localeCompare(String(bVal))
    } else if (key === 'plate_solved') {
      cmp = (a.plate_solved ? 1 : 0) - (b.plate_solved ? 1 : 0)
    } else {
      let aVal = a[key]
      let bVal = b[key]
      if (aVal == null) aVal = ''
      if (bVal == null) bVal = ''
      if (typeof aVal === 'string' && typeof bVal === 'string') {
        cmp = String(aVal).localeCompare(String(bVal))
      } else {
        if (aVal < bVal) cmp = -1
        else if (aVal > bVal) cmp = 1
      }
    }
    return cmp * order
  })
  
  return sorted
}

const sortedDataFiles = computed(() => {
  return sortDataFiles(filteredDataFiles.value, objDfSortBy.value)
})

const objDfPagedItems = computed(() => {
  if (objDfItemsPerPage.value === -1) return sortedDataFiles.value
  const start = (objDfPage.value - 1) * objDfItemsPerPage.value
  return sortedDataFiles.value.slice(start, start + objDfItemsPerPage.value)
})

// Checkbox select-all and selection helpers for paged items
const areAllPageItemsSelected = computed(() => {
  const pageItems = objDfPagedItems.value || []
  if (pageItems.length === 0) return false
  return pageItems.every(item => selectedIds.value.includes(item.pk || item.id))
})

const areSomePageItemsSelected = computed(() => {
  const pageItems = objDfPagedItems.value || []
  return pageItems.some(item => selectedIds.value.includes(item.pk || item.id))
})

const toggleSelectAllPageItems = () => {
  const pageItems = objDfPagedItems.value || []
  const pageIds = pageItems.map(item => item.pk || item.id)
  
  if (areAllPageItemsSelected.value) {
    // Deselect all page items
    selectedIds.value = selectedIds.value.filter(id => !pageIds.includes(id))
  } else {
    // Select all page items (add to existing selection)
    const newIds = pageIds.filter(id => !selectedIds.value.includes(id))
    selectedIds.value = [...selectedIds.value, ...newIds]
  }
}

// For Object Detail, link target always resolves to the current object id
const getObjectIdByTargetName = (name) => {
  return object.value?.pk || object.value?.id || route.params.id
}

// Get spectrograph display label
const getSpectrographLabel = (spectrograph) => {
  const labels = {
    'D': 'DADOS',
    'B': 'BACHES',
    'E': 'EINSTEIN_TOWER',
    'U': 'UVEX',
    'N': 'NONE',
  }
  return labels[spectrograph] || spectrograph
}

const objDfTotalPages = computed(() => {
  if (objDfItemsPerPage.value === -1) return 1
  return Math.max(1, Math.ceil((sortedDataFiles.value.length || 0) / (objDfItemsPerPage.value || 10)))
})

const objDfPaginationInfo = computed(() => {
  if (objDfItemsPerPage.value === -1) return `Showing all ${sortedDataFiles.value.length}`
  const start = (objDfPage.value - 1) * objDfItemsPerPage.value + 1
  const end = Math.min(objDfPage.value * objDfItemsPerPage.value, sortedDataFiles.value.length)
  return `${start}-${end} of ${sortedDataFiles.value.length}`
})


const handleObjDfPageChange = (newPage) => {
  if (newPage >= 1 && newPage <= objDfTotalPages.value) {
    objDfPage.value = newPage
  }
}

const handleObjDfSort = (newSortBy) => {
  const prev = objDfSortBy.value[0] || { key: 'obs_date', order: 'desc' }
  // Vuetify may emit [] when toggling; cycle asc <-> desc instead of resetting to desc
  if (!newSortBy?.length) {
    objDfSortBy.value = [{ key: prev.key, order: prev.order === 'desc' ? 'asc' : 'desc' }]
  } else {
    const next = newSortBy[0]
    if (next.key === prev.key && next.order === prev.order) {
      objDfSortBy.value = [{ key: next.key, order: prev.order === 'desc' ? 'asc' : 'desc' }]
    } else {
      objDfSortBy.value = newSortBy
    }
  }
  objDfPage.value = 1
}

const handleObjDfItemsPerPageChange = () => {
  objDfPage.value = 1
}

// A changed filter starts at the first page (a later page may not exist any more)
watch(
  [dfFilterRunIds, dfFilterFileName, dfFilterType, dfFilterInstrument, dfFilterImageFilter, dfFilterBinning,
    dfFilterExposureTypes, dfFilterSpectroscopy, dfFilterExpMin, dfFilterExpMax, dfFilterTime, dfFilterPlateSolved],
  () => { objDfPage.value = 1 },
)

// Observation runs pagination helpers
const obsRunPagedItems = computed(() => {
  const items = Array.isArray(observationRuns.value) ? observationRuns.value : []
  if (runItemsPerPage.value === -1) return items
  const start = (runPage.value - 1) * runItemsPerPage.value
  return items.slice(start, start + runItemsPerPage.value)
})
const obsRunTotalPages = computed(() => {
  const total = Array.isArray(observationRuns.value) ? observationRuns.value.length : 0
  if (runItemsPerPage.value === -1) return 1
  return Math.max(1, Math.ceil(total / (runItemsPerPage.value || 10)))
})
const obsRunPaginationInfo = computed(() => {
  const total = Array.isArray(observationRuns.value) ? observationRuns.value.length : 0
  if (runItemsPerPage.value === -1) return `Showing all ${total}`
  const start = (runPage.value - 1) * runItemsPerPage.value + 1
  const end = Math.min(runPage.value * runItemsPerPage.value, total)
  return `${start}-${end} of ${total}`
})
const handleRunPageChange = (newPage) => {
  if (newPage >= 1 && newPage <= obsRunTotalPages.value) {
    runPage.value = newPage
  }
}
const handleRunItemsPerPageChange = () => {
  runPage.value = 1
}

const resetDfFilters = () => {
  dfFilterRunIds.value = []
  dfFilterFileName.value = ''
  dfFilterType.value = ''
  dfFilterInstrument.value = ''
  dfFilterImageFilter.value = null
  dfFilterBinning.value = null
  dfFilterExposureTypes.value = []
  dfFilterSpectroscopy.value = null
  dfFilterExpMin.value = null
  dfFilterExpMax.value = null
  dfFilterTime.value = ''
  dfFilterPlateSolved.value = null
}

// Downloads & Preview
const selectedIds = ref([])
const downloadingAll = ref(false)
const downloadAllObjectFiles = async () => {
  const ids = (Array.isArray(dataFiles.value) ? dataFiles.value : []).map(f => f.pk || f.id)
  await triggerAsyncBulkDownload(ids, {}, { items: dataFiles.value || [] })
}
const downloadSelectedObjectFiles = async () => {
  if (!selectedIds.value.length) return
  await triggerAsyncBulkDownload(selectedIds.value, {})
}
const downloadFilteredObjectFiles = async () => {
  const ids = filteredDataFiles.value.map(f => f.pk || f.id)
  if (!ids.length) return
  await triggerAsyncBulkDownload(ids, {}, { items: filteredDataFiles.value || [] })
}

// Async job helpers (bulk, across runs)
const triggerAsyncBulkDownload = async (ids = [], filters = {}, { items = [] } = {}) => {
  try {
    downloadingAll.value = true
    try {
      notify.info(await buildDownloadPrepMessage({ fileCount: ids.length, items }), 18000)
    } catch {}
    const res = await api.createBulkDownloadJob(ids, filters)
    const jobId = res?.job_id
    const jobToken = res?.job_token || null
    if (!jobId) throw new Error('Job not created')
    try {
      await pollDownloadJobUntilReady(jobId, { jobToken })
      await api.downloadJobFile(jobId, jobToken)
      try { notify.success('Download started') } catch {}
    } catch (e) {
      try { notify.error(e?.message || 'Download job failed') } catch {}
      return
    }
  } finally {
    downloadingAll.value = false
  }
}

const handleDownloadAllObjectFiles = async () => {
  const count = Array.isArray(dataFiles.value) ? dataFiles.value.length : 0
  if (count > 5) {
    const ids = (Array.isArray(dataFiles.value) ? dataFiles.value : []).map(f => f.pk || f.id)
    await triggerAsyncBulkDownload(ids, {}, { items: dataFiles.value })
  } else {
    await downloadAllObjectFiles()
  }
}

const handleDownloadFilteredObjectFiles = async () => {
  const count = filteredDataFiles.value.length
  if (count > 5) {
    const ids = filteredDataFiles.value.map(f => f.pk || f.id)
    await triggerAsyncBulkDownload(ids, {}, { items: filteredDataFiles.value })
  } else {
    downloadFilteredObjectFiles()
  }
}

const previewDialog = ref(false)
const previewTitle = ref('')
const previewUrl = ref('')
const previewLoading = ref(false)
const openPreview = (df) => {
  previewTitle.value = df?.file_name || 'Preview'
  previewLoading.value = true
  previewUrl.value = ''
  previewDialog.value = true
  setTimeout(() => {
    previewUrl.value = api.getDataFileThumbnailUrl(df?.pk || df?.id, 800)
  }, 0)
}
const handlePreviewLoad = () => { previewLoading.value = false }
const handlePreviewError = () => { previewLoading.value = false }

// FITS header dialog
const headerDialog = ref(false)
const headerTitle = ref('')
const headerLoading = ref(false)
const headerError = ref('')
const headerEntries = ref([])
const openHeader = async (df) => {
  headerTitle.value = df?.file_name || 'FITS Header'
  headerError.value = ''
  headerEntries.value = []
  headerDialog.value = true
  try {
    headerLoading.value = true
    const payload = await api.getDataFileHeader(df?.pk || df?.id)
    const hdr = (payload && payload.header) ? payload.header : {}
    headerEntries.value = Object.entries(hdr).sort((a, b) => String(a[0]).localeCompare(String(b[0])))
  } catch (e) {
    console.error('Failed to fetch FITS header', e)
    headerError.value = 'Failed to fetch FITS header.'
  } finally {
    headerLoading.value = false
  }
}
const formatHeaderValue = (v) => {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'object') {
    try { return JSON.stringify(v) } catch { return String(v) }
  }
  return String(v)
}

// Binning options derived from data
const binningOptions = computed(() => {
  const set = new Set((dataFiles.value || []).map(f => f?.binning).filter(Boolean))
  return Array.from(set)
})

watch(object, (val) => {
  try {
    const base = 'OST Data Archive'
    const name = val?.name || 'Object'
    document.title = `${name} – ${base}`
    const desc = `Details for object ${name}: coordinates, runs, files and tags.`
    let tag = document.querySelector('meta[name="description"]')
    if (!tag) {
      tag = document.createElement('meta')
      tag.setAttribute('name', 'description')
      document.head.appendChild(tag)
    }
    tag.setAttribute('content', desc)
  } catch {}
})
// Preview dialog template is declared implicitly by state; ensure consumers handle open/close
</script>

<style scoped>
.preview-container {
  min-height: 320px;
}
.preview-placeholder {
  height: 300px;
}
.font-mono {
  font-family: 'Courier New', monospace;
}

.gap-1 {
  gap: 4px;
}

.gap-2 {
  gap: 8px;
}

/* Many aliases (e.g. bright stars) scroll instead of pushing the page down */
.aliases-list {
  max-height: 140px;
  overflow-y: auto;
}

/* Summary row. From md up the cards in a row have equal height (at least 330px for the sky map);
   from lg, where all three sit side by side, Basic Data sets the height and the data overview
   scrolls inside instead of stretching the row. At md the data overview has its own row and is as
   tall as its content; below md all cards are stacked and as tall as their content. */
.uniform-height {
  display: flex;
  flex-direction: column;
}

@media (min-width: 960px) {
  .uniform-height {
    flex: 1 1 auto;
    min-height: 330px;
  }

}

@media (min-width: 960px) and (max-width: 1279.98px) {
  .uniform-height.summary-card {
    min-height: 0;
  }
}

@media (min-width: 1280px) {
  .uniform-height.summary-card .v-card-text {
    contain: size;
  }
}

/* Stacked cards (below md): the sky map still needs a fixed height */
@media (max-width: 959.98px) {
  .uniform-height.sky-map-card {
    height: 330px;
  }
}

.uniform-height .v-card-text {
  flex: 1;
  overflow-y: auto;
}

.uniform-height .v-card-text.map-panel-body {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 12px;
  overflow: hidden;
}

.solar-object-image-wrap,
.sky-map-panel {
  flex: 1;
  min-height: 0;
  width: 100%;
  position: relative;
  overflow: hidden;
  border-radius: 4px;
}

.solar-object-image-wrap :deep(.v-img) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100% !important;
  max-height: none;
}

.solar-object-image-wrap :deep(.v-img__img) {
  object-fit: cover;
  object-position: center;
}

.expand-clickable {
  cursor: pointer;
}

.expand-clickable:hover {
  background-color: rgba(var(--v-theme-primary), 0.04);
}

/* Align observation runs table styling with other detail tables */
.v-data-table :deep(th) {
  position: sticky;
  top: 0;
  background: rgb(var(--v-theme-surface));
  z-index: 2;
}
.v-data-table :deep(.v-data-table__wrapper) {
  overflow-x: auto;
  overflow-y: visible;
}
.v-data-table :deep(td) {
  padding: 8px 16px !important;
}

/* Single-line truncation with ellipsis for links */
.cell-truncate {
  display: inline-block;
  max-width: 320px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
}

.override-clear-btn {
  min-height: 30px;
  padding-top: 5px;
  padding-bottom: 5px;
}

/* Center checkbox in table header */
.custom-table :deep(th:first-child) {
  text-align: center;
}

.custom-table :deep(td:first-child) {
  text-align: center;
}
</style> 