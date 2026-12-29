<template>
  <v-container fluid>
    <div class="d-flex flex-wrap align-center justify-space-between ga-2 mb-4">
      <h1 class="text-headline-medium">Data Files</h1>
      <div class="d-flex flex-wrap align-center ga-4">
        <!-- Detail columns: file type and header / classifier / manual exposure type (on by default in the review presets) -->
        <v-switch
          v-model="showClassificationDetails"
          label="Detail columns"
          color="primary"
          density="compact"
          hide-details
          inset
          class="flex-grow-0"
        />
        <v-btn color="primary" variant="outlined" prepend-icon="mdi-refresh" :loading="loading" @click="fetchFiles">
          Refresh
        </v-btn>
      </div>
    </div>

    <!-- Presets: predefined filter sets for classification review (filters can be refined afterwards) -->
    <v-chip-group v-model="activePreset" selected-class="text-primary" class="mb-2" @update:model-value="applyPreset">
      <v-chip v-for="preset in visiblePresets" :key="preset.key" :value="preset.key" :prepend-icon="preset.icon" variant="outlined" filter>
        {{ preset.label }}
      </v-chip>
    </v-chip-group>

    <SpectrographSuggestionPanel v-if="activePreset === 'spectrograph_suggestions' && canSpectrograph" ref="suggestionPanel" />

    <!-- File name search + collapsible filters; active filters as removable chips -->
    <FilterBar v-model:expanded="filtersOpen" :chips="activeFilterChips" :search-keys="['file_name']" @remove="removeFilter" @reset="resetFilters">
      <template #search>
        <v-text-field
          v-model="filters.file_name"
          label="Search file name"
          prepend-inner-icon="mdi-magnify"
          single-line
          density="comfortable"
          variant="outlined"
          hide-details
          clearable
          @keyup.enter="applyFilters"
        />
      </template>
      <v-row density="compact">
        <v-col cols="12" md="4">
          <div class="filter-group-title">File &amp; Run</div>
          <v-autocomplete
            v-model="filters.observation_run_name"
            :items="observationRuns"
            item-title="name"
            item-value="name"
            :custom-filter="searchFilter"
            :loading="loadingRuns"
            :no-data-text="loadingRuns ? 'Loading observation runs …' : 'No matching observation run'"
            label="Observation Run"
            density="comfortable"
            variant="outlined"
            hide-details
            clearable
            class="mb-2"
          />
          <v-text-field v-model="filters.file_type" label="File Type" density="comfortable" variant="outlined" hide-details clearable />
        </v-col>
        <v-col cols="12" md="4">
          <div class="filter-group-title">Exposure &amp; Type</div>
          <v-select v-model="filters.effective_exposure_type" :items="exposureTypeItems" item-title="label" item-value="value" label="Effective Type" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.exposure_type" :items="exposureTypeItems" item-title="label" item-value="value" label="Exposure Type (Header)" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.exposure_type_ml" :items="exposureTypeItems" item-title="label" item-value="value" label="Exposure Type (Classifier)" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.exposure_type_user" :items="exposureTypeItems" item-title="label" item-value="value" label="Exposure Type (Manual)" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.has_user_type" :items="yesNoItems" item-title="title" item-value="value" label="Has Manual Exposure Type" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.exposure_disagreement" :items="yesNoItems" item-title="title" item-value="value" label="Header ≠ Classifier" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.ml_abstained" :items="yesNoItems" item-title="title" item-value="value" label="Classifier Abstained" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-text-field v-model.number="filters.exptime_min" label="Exp. Time Min" type="number" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-text-field v-model.number="filters.exptime_max" label="Exp. Time Max" type="number" density="comfortable" variant="outlined" hide-details clearable />
        </v-col>
        <v-col cols="12" md="4">
          <div class="filter-group-title">Instrument, Target &amp; More</div>
          <v-text-field v-model="filters.instrument" label="Instrument" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.image_filter" :items="filterNameItems" item-title="title" item-value="value" label="Filter" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-text-field v-model="filters.telescope" label="Telescope" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-text-field v-model="filters.main_target" label="Main Target" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.spectroscopy" :items="[{ title: 'Yes', value: true }, { title: 'No', value: false }]" item-title="title" item-value="value" label="Spectroscopy" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.spectrograph" :items="spectrographItems" item-title="label" item-value="value" label="Spectrograph" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.spectrograph_override" :items="yesNoItems" item-title="title" item-value="value" label="Spectrograph Set Manually" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.has_spectrograph_suggestion" :items="suggestionFilterItems" item-title="title" item-value="value" label="Open Spectrograph Suggestion" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.quality_flag" :items="qualityFlagItems" item-title="label" item-value="value" label="Image Quality" density="comfortable" variant="outlined" hide-details clearable multiple chips class="mb-2" />
          <v-select v-model="filters.invalid_combination" :items="yesNoItems" item-title="title" item-value="value" label="Invalid Type/Spectrograph Combination" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.plate_solved" :items="[{ title: 'Yes', value: true }, { title: 'No', value: false }]" item-title="title" item-value="value" label="Plate Solved" density="comfortable" variant="outlined" hide-details clearable class="mb-2" />
          <v-select v-model="filters.has_error" :items="[{ title: 'Yes', value: true }, { title: 'No', value: false }]" item-title="title" item-value="value" label="Has Plate Error" density="comfortable" variant="outlined" hide-details clearable />
        </v-col>
      </v-row>
      <div class="d-flex flex-wrap align-center mt-3" style="gap: 8px">
        <v-btn color="primary" variant="flat" prepend-icon="mdi-filter-check" @click="applyFilters">Apply filters</v-btn>
        <v-btn color="secondary" variant="text" prepend-icon="mdi-filter-remove" @click="resetFilters">Reset filters</v-btn>
      </div>
    </FilterBar>

    <!-- Bulk actions, only while files are selected -->
    <BulkActionBar :count="selectedCount" @clear="selected = []">
      <v-btn v-if="canPlateSolve" color="primary" variant="outlined" prepend-icon="mdi-star-four-points" :loading="busy.plateSolve" @click="bulkPlateSolve">Trigger plate solve</v-btn>
      <v-btn v-if="canEditClassification" color="primary" variant="outlined" prepend-icon="mdi-pencil" @click="openClassificationDialog(null)">Edit classification</v-btn>
      <template v-if="showSuggestions && canSpectrograph">
        <v-btn color="success" variant="outlined" prepend-icon="mdi-check-all" :loading="busy.suggestions" @click="bulkAcceptSuggestions">Accept suggestions</v-btn>
        <v-btn color="secondary" variant="outlined" prepend-icon="mdi-close-circle-outline" :loading="busy.suggestions" @click="bulkKeepCurrent">Keep current values</v-btn>
      </template>
      <v-btn v-if="canReEvaluate" color="primary" variant="outlined" prepend-icon="mdi-refresh" :loading="busy.reEvaluate" @click="bulkReEvaluate">Re-evaluate</v-btn>
      <v-btn v-if="canClearOverrides" color="secondary" variant="outlined" prepend-icon="mdi-lock-open-variant-outline" :loading="busy.clearOverrides" @click="bulkClearOverrides">Clear overrides</v-btn>
      <v-btn v-if="canLinkObject" color="primary" variant="outlined" prepend-icon="mdi-link" :loading="busy.linkObject" @click="openLinkObjectDialog(null)">Link to object</v-btn>
      <v-btn v-if="canUnlinkObject" color="secondary" variant="outlined" prepend-icon="mdi-link-off" :loading="busy.unlinkObject" @click="openUnlinkConfirm(null)">Unlink from objects</v-btn>
      <v-btn color="primary" variant="outlined" prepend-icon="mdi-download" :loading="busy.download" @click="bulkDownloadSelected">Download</v-btn>
    </BulkActionBar>

    <!-- Data Table -->
    <v-card>
      <v-data-table
        :headers="headers"
        :items="items"
        item-value="pk"
        item-key="pk"
        return-object
        show-select
        select-strategy="page"
        v-model="selected"
        @update:modelValue="onUpdateSelected"
        @update:options="handleSortChange"
        :sort-by="[{ key: sortBy, order: sortOrder }]"
        :multi-sort="false"
        :loading="loading"
        class="custom-table datafiles-table"
        :items-length="totalItems"
        :items-per-page="itemsPerPage === -1 ? totalItems : itemsPerPage"
        hide-default-footer
      >
        <template #loading>
          <LoadingState type="table" />
        </template>
        <template #no-data>
          <EmptyState
            v-if="hasActiveFilters"
            icon="mdi-filter-off-outline"
            text="No data files match the current search and filters."
            subtext="Try a different search or remove some filters."
          >
            <template #actions>
              <v-btn variant="tonal" color="primary" prepend-icon="mdi-filter-remove" @click="resetFilters">Clear filters</v-btn>
            </template>
          </EmptyState>
          <EmptyState v-else text="No data files yet." />
        </template>

        <template #item.file_name="{ item }">
          <span class="cell-truncate" :title="item.file_name">{{ item.file_name }}</span>
          <v-chip
            v-if="BAD_QUALITY_FLAGS.includes(item.quality_flag)"
            size="x-small"
            color="error"
            variant="tonal"
            prepend-icon="mdi-image-broken-variant"
            class="ml-1"
            :title="item.saturated_fraction != null ? `${(item.saturated_fraction * 100).toFixed(1)} % saturated pixels` : ''"
          >{{ qualityFlagLabel(item.quality_flag) }}</v-chip>
        </template>

        <template #item.main_target="{ item }">
          <template v-if="isLight(item)">
            <template v-if="item.header_target_name && item.header_target_name.trim() && item.header_target_name !== '-'">
              {{ item.header_target_name }}
              <template v-if="item.main_target && item.main_target.trim() && item.main_target !== '-'">
                <span class="text-secondary"> (</span>
                <router-link
                  v-if="getMainObjectIdForLink(item)"
                  :to="`/objects/${getMainObjectIdForLink(item)}`"
                  class="text-decoration-none text-primary"
                >{{ getMainObjectDisplayName(item) || item.main_target }}</router-link>
                <span v-else>{{ item.main_target }}</span>
                <span class="text-secondary">)</span>
              </template>
            </template>
            <template v-else>
              <template v-if="item.main_target && item.main_target.trim() && item.main_target !== '-'">
                <router-link
                  v-if="getMainObjectIdForLink(item)"
                  :to="`/objects/${getMainObjectIdForLink(item)}`"
                  class="text-decoration-none text-primary"
                >{{ getMainObjectDisplayName(item) || item.main_target }}</router-link>
                <span v-else>{{ item.main_target }}</span>
              </template>
              <span v-else>—</span>
            </template>
            <v-chip
              v-if="item.main_target_override"
              size="x-small"
              color="info"
              variant="flat"
              class="ml-1"
              title="Target set manually; kept on header re-analysis and object re-evaluation"
            >Manual</v-chip>
          </template>
          <span v-else class="text-secondary">—</span>
        </template>

        <template #item.observation_run_name="{ item }">
          <div class="cell-scroll" :title="item.observation_run_name">
            <router-link :to="`/observation-runs/${item.observation_run}`" class="text-primary text-decoration-none">
              {{ item.observation_run_name }}
            </router-link>
          </div>
        </template>

        <template #item.exposure_type="{ item }">
          <v-chip size="small" :color="getExposureTypeColor(item.exposure_type)" variant="flat">
            {{ item.exposure_type_display || item.exposure_type || '—' }}
          </v-chip>
        </template>

        <template #item.exposure_type_ml="{ item }">
          <div v-if="item.exposure_type_ml" class="py-1">
            <v-chip size="small" :color="getExposureTypeColor(item.exposure_type_ml)" variant="flat">
              {{ item.exposure_type_ml_display || item.exposure_type_ml }}
            </v-chip>
            <div v-if="item.exposure_type_ml_confidence != null" class="text-body-small text-medium-emphasis">
              {{ (item.exposure_type_ml_confidence * 100).toFixed(1) }} %
              <v-chip v-if="item.exposure_type_ml_abstained" size="x-small" color="warning" variant="flat" class="ml-1">Abstained</v-chip>
            </div>
            <div v-if="item.exposure_type_ml_abstained && item.ml_top_class" class="text-body-small text-medium-emphasis" title="Best class of the classifier below its threshold">
              Top: {{ item.ml_top_class }}
            </div>
          </div>
          <span v-else class="text-medium-emphasis">—</span>
        </template>

        <template #item.exposure_type_user="{ item }">
          <div v-if="item.exposure_type_user" class="d-flex align-center flex-wrap" style="gap: 4px">
            <v-chip size="small" :color="getExposureTypeColor(item.exposure_type_user)" variant="flat">
              {{ item.exposure_type_user_display || item.exposure_type_user }}
            </v-chip>
            <v-chip v-if="item.exposure_type_user_override" size="x-small" color="info" variant="flat">Override</v-chip>
          </div>
          <span v-else class="text-medium-emphasis">—</span>
        </template>

        <template #item.effective_exposure_type="{ item }">
          <v-chip size="small" :color="getExposureTypeColor(item.effective_exposure_type)" variant="outlined">
            {{ item.effective_exposure_type_display || item.effective_exposure_type || '—' }}
          </v-chip>
          <v-tooltip v-if="item.exposure_type_rule && !item.exposure_type_user" text="Set by the name rule (arc lamp name in file name or OBJECT)" location="top">
            <template #activator="{ props }">
              <v-icon v-bind="props" size="x-small" class="ml-1" icon="mdi-tag-text-outline" />
            </template>
          </v-tooltip>
          <v-tooltip v-if="!showClassificationDetails && exposureSourcesDiffer(item)" location="top">
            <template #activator="{ props }">
              <v-icon v-bind="props" size="x-small" class="ml-1" color="warning" icon="mdi-call-split" :aria-label="exposureSourcesText(item)" />
            </template>
            {{ exposureSourcesText(item) }}
          </v-tooltip>
        </template>

        <template #item.plate_solved="{ item }">
          <v-chip size="x-small" :color="item.plate_solved ? 'success' : 'default'" variant="flat">
            {{ item.plate_solved ? 'Yes' : 'No' }}
          </v-chip>
        </template>

        <template #item.filter="{ item }">
          <FilterChip :name="item.filter_normalized" :raw="item.image_filter" />
        </template>
        <template #item.spectrograph="{ item }">
          <div class="d-flex align-center flex-wrap" style="gap: 4px">
            <v-chip v-if="item.spectrograph && item.spectrograph !== 'N'" size="small" :color="spectrographColor(item.spectrograph)" variant="flat">
              {{ getSpectrographLabel(item.spectrograph) }}
            </v-chip>
            <span v-else class="text-medium-emphasis">—</span>
            <v-chip v-if="item.spectrograph_override" size="x-small" color="info" variant="flat">Override</v-chip>
          </div>
        </template>

        <template #item.suggestion="{ item }">
          <div v-if="openSuggestion(item)" class="suggestion-cell py-2">
            <div class="d-flex align-center flex-wrap" style="gap: 4px">
              <v-chip v-if="openSuggestion(item).byRun" size="x-small" :color="spectrographColor(openSuggestion(item).byRun)" variant="tonal" title="Majority of the observation run">
                Run: {{ suggestionLabel(openSuggestion(item).byRun) }}
              </v-chip>
              <v-chip v-if="openSuggestion(item).byToken" size="x-small" :color="spectrographColor(openSuggestion(item).byToken)" variant="tonal" title="Words in the file path">
                Path: {{ suggestionLabel(openSuggestion(item).byToken) }}
              </v-chip>
              <v-icon v-if="openSuggestion(item).agree" icon="mdi-check-decagram" color="success" size="small" title="Both heuristics agree" />
            </div>
            <div v-if="canSpectrograph" class="d-flex align-center flex-wrap mt-2" style="gap: 12px">
              <v-btn
                v-for="value in openSuggestion(item).values"
                :key="value"
                size="small"
                color="success"
                variant="flat"
                prepend-icon="mdi-check"
                :loading="suggestionBusy === item.pk"
                :title="`Set spectrograph to ${suggestionLabel(value)}`"
                @click="acceptSuggestion(item, value)"
              >{{ openSuggestion(item).values.length > 1 ? suggestionLabel(value) : 'Accept' }}</v-btn>
              <v-btn
                size="small"
                color="secondary"
                variant="outlined"
                prepend-icon="mdi-close"
                :loading="suggestionBusy === item.pk"
                title="Keep the current value (marks it as reviewed)"
                @click="keepCurrent(item)"
              >Keep</v-btn>
            </div>
          </div>
          <span v-else class="text-medium-emphasis">—</span>
        </template>

        <template #item.actions="{ item }">
          <DataFileQuickActions :item="item" @preview="openPreview" @header="openHeader">
            <v-menu>
              <template #activator="{ props }">
                <v-btn v-bind="props" icon="mdi-dots-vertical" size="small" density="comfortable" variant="text" :loading="isActionLoading(item)" :aria-label="`More actions for ${item.file_name}`" />
              </template>
              <v-list density="compact" min-width="200">
                <v-list-item prepend-icon="mdi-crosshairs-gps" title="WCS information" @click="openWcs(item)" />
                <template v-if="canExposureTypeUser || canSpectrograph || canLinkObject || canUnlinkObject || canReEvaluate || canPlateSolve || canClearOverrides">
                  <v-divider />
                </template>
                <v-list-item v-if="canEditClassification" prepend-icon="mdi-pencil" title="Edit classification" @click="openClassificationDialog(item)" />
                <template v-if="canLinkObject || canUnlinkObject || canReEvaluate">
                  <v-divider />
                </template>
                <v-list-item v-if="canLinkObject" prepend-icon="mdi-link" title="Link to object" @click="openLinkObjectDialog(item)" />
                <v-list-item v-if="canUnlinkObject" prepend-icon="mdi-link-off" title="Unlink from objects" @click="openUnlinkConfirm(item)" />
                <v-list-item v-if="canReEvaluate" prepend-icon="mdi-refresh" title="Re-evaluate object" @click="reEvaluateSingle(item)" />
                <template v-if="canPlateSolve || canClearOverrides">
                  <v-divider />
                </template>
                <v-list-item v-if="canPlateSolve" prepend-icon="mdi-star-four-points" title="Trigger plate solve" @click="triggerPlateSolveSingle(item)" />
                <v-list-item v-if="canClearOverrides" prepend-icon="mdi-lock-open-variant-outline" title="Clear override flags" @click="clearOverrideSingleItem(item)" />
              </v-list>
            </v-menu>
          </DataFileQuickActions>
        </template>
      </v-data-table>

      <v-card-actions class="d-flex align-center justify-space-between px-4 py-2">
        <div class="d-flex align-center">
          <span class="text-body-medium mr-4">Items per page:</span>
          <v-select v-model="itemsPerPage" :items="ITEMS_PER_PAGE_OPTIONS" item-title="title" item-value="value" density="compact" variant="outlined" hide-details style="width: 100px" @update:model-value="handleItemsPerPageChange" />
        </div>
        <div class="d-flex align-center">
          <span class="text-body-medium mr-4">{{ paginationInfo }}</span>
          <v-btn icon="mdi-page-first" variant="text" aria-label="First page" :disabled="currentPage === 1" @click="handlePageChange(1)" class="mx-1">
            <v-icon>mdi-page-first</v-icon>
            <v-tooltip activator="parent" location="top">First page</v-tooltip>
          </v-btn>
          <v-btn icon="mdi-chevron-left" variant="text" aria-label="Previous page" :disabled="currentPage === 1" @click="handlePageChange(currentPage - 1)" class="mx-1">
            <v-icon>mdi-chevron-left</v-icon>
            <v-tooltip activator="parent" location="top">Previous page</v-tooltip>
          </v-btn>
          <v-btn icon="mdi-chevron-right" variant="text" aria-label="Next page" :disabled="currentPage >= totalPages" @click="handlePageChange(currentPage + 1)" class="mx-1">
            <v-icon>mdi-chevron-right</v-icon>
            <v-tooltip activator="parent" location="top">Next page</v-tooltip>
          </v-btn>
          <v-btn icon="mdi-page-last" variant="text" aria-label="Last page" :disabled="currentPage >= totalPages" @click="handlePageChange(totalPages)" class="mx-1">
            <v-icon>mdi-page-last</v-icon>
            <v-tooltip activator="parent" location="top">Last page</v-tooltip>
          </v-btn>
        </div>
      </v-card-actions>
    </v-card>

    <!-- Preview dialog -->
    <v-dialog v-model="previewDialog" max-width="900">
      <v-card>
        <v-card-title>{{ previewTitle }}</v-card-title>
        <v-card-text class="preview-container">
          <div v-if="previewLoading" class="d-flex align-center justify-center preview-placeholder"><v-progress-circular indeterminate color="primary" /></div>
          <v-img v-if="previewUrl" :src="previewUrl" alt="Preview" max-height="600" contain @load="previewLoading = false" @error="previewError = 'Failed to load'" />
          <v-alert v-if="previewError" type="error" variant="tonal" class="mt-2">{{ previewError }}</v-alert>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" color="primary" @click="previewDialog = false">Close</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Header dialog -->
    <v-dialog v-model="headerDialog" max-width="800">
      <v-card>
        <v-card-title>{{ headerTitle }}</v-card-title>
        <v-card-text>
          <v-alert v-if="headerError" type="error" variant="tonal">{{ headerError }}</v-alert>
          <v-skeleton-loader v-else-if="headerLoading" type="table" />
          <template v-else>
            <v-table density="compact">
              <thead><tr><th class="text-primary" style="width:30%">Key</th><th class="text-primary">Value</th></tr></thead>
              <tbody>
                <tr v-for="([k, v], idx) in headerEntries" :key="k || idx"><td class="font-mono">{{ k }}</td><td class="font-mono">{{ formatHeaderValue(v) }}</td></tr>
              </tbody>
            </v-table>
          </template>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" color="primary" @click="headerDialog = false">Close</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <!-- WCS dialog -->
    <v-dialog v-model="wcsDialog" max-width="800">
      <v-card>
        <v-card-title>{{ wcsTitle }}</v-card-title>
        <v-card-text>
          <v-alert v-if="!wcsData?.plate_solved" type="info" variant="tonal">No WCS information (file not plate-solved).</v-alert>
          <template v-else>
            <v-table density="compact">
              <thead><tr><th class="text-primary" style="width:35%">Parameter</th><th class="text-primary">Value</th></tr></thead>
              <tbody>
                <tr v-for="([k, v], idx) in wcsEntries" :key="k || idx"><td class="font-mono">{{ k }}</td><td class="font-mono">{{ formatHeaderValue(v) }}</td></tr>
              </tbody>
            </v-table>
          </template>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" color="primary" @click="wcsDialog = false">Close</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Link to Object dialog -->
    <v-dialog v-model="linkObjectDialog" max-width="520" persistent>
      <v-card>
        <v-card-title>{{ linkObjectDialogBulk ? `Link to Object (${linkObjectDatafileIds.length} files)` : 'Link to Object' }}</v-card-title>
        <v-card-text>
          <v-autocomplete
            v-model="linkObjectForm.selectedObject"
            :items="linkObjectSearchResults"
            :loading="linkObjectSearchLoading"
            item-title="name"
            item-value="pk"
            return-object
            label="Object"
            placeholder="Search by name (e.g. M67, NGC 7000)"
            variant="outlined"
            clearable
            hide-no-data
            no-filter
            :no-data-text="linkObjectSearchLoading ? 'Searching…' : 'Type to search objects (min. 2 characters)'"
            @update:search="searchObjectsForLink"
          >
            <template #item="{ props, item }">
              <v-list-item v-bind="props" :subtitle="linkObjectItemSubtitle(item)">
                <template #title>{{ item?.name }}</template>
              </v-list-item>
            </template>
          </v-autocomplete>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" @click="linkObjectDialog = false">Cancel</v-btn><v-btn color="primary" variant="flat" :loading="linkObjectSaving" :disabled="!linkObjectForm.selectedObject" @click="saveLinkObject">Link</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Unlink from Objects confirmation dialog -->
    <v-dialog v-model="unlinkConfirmDialog" max-width="480" persistent>
      <v-card>
        <v-card-title>Unlink from objects</v-card-title>
        <v-card-text>
          {{ unlinkConfirmBulk
            ? `Remove object association for ${unlinkConfirmIds.length} selected file(s)?`
            : 'Remove object association for this file?' }}
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="unlinkConfirmDialog = false">Cancel</v-btn>
          <v-btn color="error" variant="flat" :loading="unlinkConfirmSaving" @click="confirmUnlinkFromObjects">Unlink</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <ClassificationEditDialog
      v-model="classificationDialog"
      :items="classificationItems"
      :can-exposure-type="canExposureTypeUser"
      :can-spectrograph="canSpectrograph"
      @saved="onClassificationSaved"
    />
  </v-container>
</template>

<script setup>
import { ITEMS_PER_PAGE_OPTIONS, loadPageSize, savePageSize, formatPaginationInfo } from '@/utils/pagination'
import { ref, computed, onMounted, watch } from 'vue'
import { debounce } from '@/utils/debounce'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@/services/api'
import { useAuthStore } from '@/store/auth'
import { useNotifyStore } from '@/store/notify'
import { buildDownloadPrepMessage } from '@/config/downloadJobs'
import { pollDownloadJobUntilReady } from '@/utils/downloadJobPoll'
import { usePlateSolveJobs } from '@/composables/usePlateSolveJobs'
import EmptyState from '@/components/ui/EmptyState.vue'
import LoadingState from '@/components/ui/LoadingState.vue'
import ClassificationEditDialog from '@/components/datafiles/ClassificationEditDialog.vue'
import SpectrographSuggestionPanel from '@/components/datafiles/SpectrographSuggestionPanel.vue'
import DataFileQuickActions from '@/components/datafiles/DataFileQuickActions.vue'
import FilterChip from '@/components/ui/FilterChip.vue'
import FilterBar from '@/components/ui/FilterBar.vue'
import BulkActionBar from '@/components/ui/BulkActionBar.vue'
import { searchFilter } from '@/utils/search'
import {
  BAD_QUALITY_FLAGS,
  EXPOSURE_TYPE_ITEMS,
  QUALITY_FLAG_ITEMS,
  SPECTROGRAPH_ITEMS,
  exposureTypeColor,
  openSpectrographSuggestion,
  qualityFlagLabel,
  spectrographColor,
  spectrographLabel,
} from '@/constants/classification'

const notify = useNotifyStore()
const auth = useAuthStore()
const canPlateSolve = computed(() => auth.hasPerm('acl_datafiles_plate_solve'))
const canReEvaluate = computed(() => auth.hasPerm('acl_datafiles_reevaluate'))
const canClearOverrides = computed(() => auth.hasPerm('acl_datafiles_clear_overrides'))
const canExposureTypeUser = computed(() => auth.hasPerm('acl_datafiles_exposure_type_user'))
const canSpectrograph = computed(() => auth.hasPerm('acl_datafiles_spectrograph'))
const canLinkObject = computed(() => auth.hasPerm('acl_datafiles_link_object'))
const canUnlinkObject = computed(() => auth.hasPerm('acl_datafiles_unlink_object'))
const canEditClassification = computed(() => canExposureTypeUser.value || canSpectrograph.value)
// Users with any data file admin ACL use the admin list (all files, not limited by run visibility)
const useAdminList = computed(() => canPlateSolve.value || canReEvaluate.value || canClearOverrides.value
  || canExposureTypeUser.value || canSpectrograph.value || canLinkObject.value || canUnlinkObject.value)
const route = useRoute()
const router = useRouter()
const loading = ref(false)
const items = ref([])
const PAGE_SIZE_KEY = 'datafiles'
const itemsPerPage = ref(loadPageSize(PAGE_SIZE_KEY))
const currentPage = ref(1)
const totalItems = ref(0)
const selected = ref([])
const sortBy = ref('pk')
const sortOrder = ref('desc')
const ordering = computed(() => (sortOrder.value === 'desc' ? '-' : '') + sortBy.value)

const observationRuns = ref([])
const objectNamesForTargets = ref([])
const emptyFilters = () => ({
  observation_run_name: null,
  file_name: null,
  file_type: null,
  instrument: null,
  image_filter: null,
  telescope: null,
  main_target: null,
  effective_exposure_type: [],
  exposure_type: [],
  exposure_type_ml: [],
  exposure_type_user: [],
  has_user_type: null,
  exposure_disagreement: null,
  ml_abstained: null,
  exptime_min: null,
  exptime_max: null,
  spectroscopy: null,
  spectrograph: [],
  spectrograph_override: null,
  has_spectrograph_suggestion: null,
  invalid_combination: null,
  quality_flag: [],
  plate_solved: null,
  has_error: null,
})
const filters = ref(emptyFilters())
const ARRAY_FILTERS = ['effective_exposure_type', 'exposure_type', 'exposure_type_ml', 'exposure_type_user', 'spectrograph',
  'quality_flag']
const BOOLEAN_FILTERS = ['has_user_type', 'exposure_disagreement', 'ml_abstained', 'spectroscopy', 'spectrograph_override',
  'invalid_combination', 'plate_solved', 'has_error']
const NUMBER_FILTERS = ['exptime_min', 'exptime_max']

const yesNoItems = [{ title: 'Yes', value: true }, { title: 'No', value: false }]
const suggestionFilterItems = [
  { title: 'Any heuristic', value: 'any' },
  { title: 'Run majority', value: 'run' },
  { title: 'Path token', value: 'token' },
  { title: 'Both agree', value: 'both' },
]

// Presets set a filter combination for a review task; filters can be refined afterwards
const PRESETS = [
  { key: 'all', label: 'All files', icon: 'mdi-file-multiple', filters: {} },
  { key: 'exposure_review', label: 'Exposure type review', icon: 'mdi-help-circle-outline', perm: 'exposure',
    filters: { effective_exposure_type: ['UK'], has_user_type: false } },
  { key: 'disagreement', label: 'Header ≠ classifier', icon: 'mdi-compare-horizontal', perm: 'exposure',
    filters: { exposure_disagreement: true } },
  { key: 'spectrograph_files', label: 'Spectrograph files', icon: 'mdi-telescope', perm: 'spectrograph',
    filters: { spectrograph: ['D', 'B', 'E', 'U'] } },
  { key: 'spectrograph_suggestions', label: 'Spectrograph suggestions', icon: 'mdi-lightbulb-on-outline', perm: 'spectrograph',
    filters: { has_spectrograph_suggestion: 'any' } },
  { key: 'invalid', label: 'Invalid combinations', icon: 'mdi-alert-outline', perm: 'classification',
    filters: { invalid_combination: true } },
  { key: 'quality', label: 'Image quality issues', icon: 'mdi-image-broken-variant',
    filters: { quality_flag: [...BAD_QUALITY_FLAGS] } },
]
const visiblePresets = computed(() => PRESETS.filter(p => !p.perm
  || (p.perm === 'exposure' && canExposureTypeUser.value)
  || (p.perm === 'spectrograph' && canSpectrograph.value)
  || (p.perm === 'classification' && canEditClassification.value)))
const activePreset = ref('all')
// Detail columns (file type, exposure type sources): default per preset, the switch overrides it until the next preset change
const DETAIL_PRESETS = ['exposure_review', 'disagreement', 'invalid']
const classificationDetailsChoice = ref(null)
const showClassificationDetails = computed({
  get: () => classificationDetailsChoice.value ?? DETAIL_PRESETS.includes(activePreset.value),
  set: (v) => { classificationDetailsChoice.value = v },
})
const suggestionPanel = ref(null)
const showSuggestions = computed(() => !!filters.value.has_spectrograph_suggestion)

const spectrographItems = SPECTROGRAPH_ITEMS
const qualityFlagItems = QUALITY_FLAG_ITEMS
const exposureTypeItems = EXPOSURE_TYPE_ITEMS

const headers = computed(() => [
  { title: 'File Name', key: 'file_name', sortable: true },
  { title: 'Run', key: 'observation_run_name', sortable: true, maxWidth: '140px' },
  ...(showClassificationDetails.value ? [{ title: 'File Type', key: 'file_type', sortable: true }] : []),
  { title: 'Target', key: 'main_target', sortable: true },
  { title: 'Instrument', key: 'instrument', sortable: true },
  { title: 'Filter', key: 'filter', sortable: true },
  showClassificationDetails.value
    ? {
        title: 'Exposure Type',
        align: 'center',
        children: [
          { title: 'Header', key: 'exposure_type', sortable: true },
          { title: 'Classifier', key: 'exposure_type_ml', sortable: true },
          { title: 'Manual', key: 'exposure_type_user', sortable: true },
          { title: 'Effective', key: 'effective_exposure_type', sortable: false },
        ],
      }
    : { title: 'Exposure Type', key: 'effective_exposure_type', sortable: false },
  { title: 'Exp. Time', key: 'exptime', sortable: true },
  { title: 'Plate', key: 'plate_solved', sortable: true },
  { title: 'Spectr.', key: 'spectrograph', sortable: true },
  ...(showSuggestions.value ? [{ title: 'Suggestion', key: 'suggestion', sortable: false, minWidth: '210px' }] : []),
  { title: 'Actions', key: 'actions', sortable: false, width: '150px' },
])

const busy = ref({ plateSolve: false, reEvaluate: false, clearOverrides: false, linkObject: false, unlinkObject: false, download: false, suggestions: false })
const suggestionBusy = ref(null)
// fetchFiles is a function declaration (hoisted): usable before its definition
const { solvingIds, startPlateSolve } = usePlateSolveJobs({ onDone: () => fetchFiles() })
const reEvalSingle = ref(null)
const clearOverrideSingle = ref(null)
const linkObjectSingle = ref(null)
const unlinkObjectSingle = ref(null)
const unlinkConfirmDialog = ref(false)
const unlinkConfirmIds = ref([])
const unlinkConfirmBulk = ref(false)
const unlinkConfirmSaving = ref(false)

const previewDialog = ref(false)
const previewTitle = ref('')
const previewUrl = ref(null)
const previewLoading = ref(false)
const previewError = ref(null)

const headerDialog = ref(false)
const headerTitle = ref('')
const headerData = ref(null)
const headerLoading = ref(false)
const headerError = ref(null)

const wcsDialog = ref(false)
const wcsTitle = ref('')
const wcsData = ref(null)

const classificationDialog = ref(false)
const classificationItems = ref([])

const linkObjectDialog = ref(false)
const linkObjectDialogBulk = ref(false)
const linkObjectDatafileIds = ref([])
const linkObjectForm = ref({ selectedObject: null })
const linkObjectSearchResults = ref([])
const linkObjectSearchLoading = ref(false)
const linkObjectSaving = ref(false)

const targetNameToObjectId = computed(() => {
  const map = new Map()
  for (const o of objectNamesForTargets.value || []) {
    if (o?.name) {
      const normalized = String(o.name).toLowerCase().replace(/\s+/g, '')
      map.set(normalized, o.pk || o.id)
      map.set(String(o.name).toLowerCase(), o.pk || o.id)
    }
  }
  return map
})

function getObjectIdByTargetName(name) {
  if (!name) return null
  const normalized = String(name).toLowerCase().replace(/\s+/g, '')
  return targetNameToObjectId.value.get(normalized) || targetNameToObjectId.value.get(String(name).toLowerCase()) || null
}

/** Object ID for target link: prefer API main_object_id, else lookup by name. */
function getMainObjectIdForLink(item) {
  if (item?.main_object_id != null) return item.main_object_id
  if (item?.main_target) return getObjectIdByTargetName(item.main_target)
  return null
}

/** Display name for link: prefer API main_object_name (object's DB name), else main_target. */
function getMainObjectDisplayName(item) {
  if (item?.main_object_name?.trim()) return item.main_object_name.trim()
  return item?.main_target?.trim() || ''
}

function isLight(df) {
  const code = (df?.effective_exposure_type || df?.exposure_type || '').toUpperCase()
  return code === 'LI' || df?.effective_exposure_type_display === 'Light'
}

function isActionLoading(item) {
  const pk = item?.pk
  return solvingIds.value.has(pk) || reEvalSingle.value === pk || linkObjectSingle.value === pk || unlinkObjectSingle.value === pk || clearOverrideSingle.value === pk
}

const selectedIds = computed(() => selected.value.map(v => (v && typeof v === 'object') ? v.pk : v).filter(Boolean))
const selectedCount = computed(() => selectedIds.value.length)
const totalPages = computed(() => itemsPerPage.value === -1 ? 1 : Math.max(1, Math.ceil(totalItems.value / itemsPerPage.value)))
const paginationInfo = computed(() => formatPaginationInfo(currentPage.value, itemsPerPage.value, totalItems.value))

const headerEntries = computed(() => {
  if (!headerData.value) return []
  const h = headerData.value.header || headerData.value
  return Object.entries(h)
})

const WCS_LABELS = {
  wcs_ra: 'RA (deg)',
  wcs_dec: 'Dec (deg)',
  wcs_ra_hms: 'RA (hms)',
  wcs_dec_dms: 'Dec (dms)',
  wcs_field_radius: 'Field radius (°)',
  wcs_orientation: 'Orientation (°)',
  wcs_pix_scale: 'Pixel scale ("/px)',
  wcs_parity: 'Parity',
  wcs_field_width: 'Field width (°)',
  wcs_field_height: 'Field height (°)',
  wcs_cd1_1: 'CD1_1',
  wcs_cd1_2: 'CD1_2',
  wcs_cd2_1: 'CD2_1',
  wcs_cd2_2: 'CD2_2',
  wcs_cdelt1: 'CDELT1',
  wcs_cdelt2: 'CDELT2',
  wcs_crota1: 'CROTA1',
  wcs_crota2: 'CROTA2',
  wcs_crpix1: 'CRPIX1',
  wcs_crpix2: 'CRPIX2',
  wcs_crval1: 'CRVAL1',
  wcs_crval2: 'CRVAL2',
  plate_solve_tool: 'Plate solve tool',
}
const wcsEntries = computed(() => {
  if (!wcsData.value) return []
  const d = wcsData.value
  const out = []
  for (const [key, label] of Object.entries(WCS_LABELS)) {
    const v = d[key]
    if (v !== null && v !== undefined && v !== '') out.push([label, v])
  }
  return out
})

function onUpdateSelected(val) { selected.value = Array.isArray(val) ? val : [] }

const getExposureTypeColor = exposureTypeColor
const getSpectrographLabel = spectrographLabel
const openSuggestion = openSpectrographSuggestion
// 'N' as a suggestion means "no spectrograph" (imaging), not "no suggestion"
const suggestionLabel = (value) => (value === 'N' ? 'no spectrograph' : spectrographLabel(value))

function formatHeaderValue(v) {
  if (v == null) return '—'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function buildParams() {
  const p = { page: currentPage.value, limit: itemsPerPage.value === -1 ? 10000 : itemsPerPage.value, ordering: ordering.value }
  for (const [key, value] of Object.entries(filters.value)) {
    if (Array.isArray(value) ? value.length : (value !== null && value !== undefined && value !== '')) p[key] = value
  }
  return p
}

// URL query <-> filters, so presets and filtered views can be linked and survive a reload
function filtersToQuery() {
  const q = {}
  if (activePreset.value && activePreset.value !== 'all') q.preset = activePreset.value
  for (const [key, value] of Object.entries(filters.value)) {
    if (Array.isArray(value) ? value.length : (value !== null && value !== undefined && value !== '')) q[key] = value
  }
  return q
}

function filtersFromQuery(query) {
  const f = emptyFilters()
  for (const key of Object.keys(f)) {
    const raw = query[key]
    if (raw === undefined || raw === null || raw === '') continue
    if (ARRAY_FILTERS.includes(key)) f[key] = Array.isArray(raw) ? raw : [raw]
    else if (BOOLEAN_FILTERS.includes(key)) f[key] = raw === true || raw === 'true'
    else if (NUMBER_FILTERS.includes(key)) f[key] = Number(raw)
    else f[key] = Array.isArray(raw) ? raw[0] : raw
  }
  return f
}

// Compact exposure type column: flag files whose header, classifier and manual label disagree
function exposureSourcesDiffer(item) {
  const values = [item.exposure_type, item.exposure_type_ml, item.exposure_type_user].filter(v => v && v !== 'UK')
  return new Set(values).size > 1
}

function exposureSourcesText(item) {
  const part = (label, code, display) => `${label}: ${display || code || '—'}`
  const conf = item.exposure_type_ml && item.exposure_type_ml_confidence != null
    ? ` (${(item.exposure_type_ml_confidence * 100).toFixed(1)} %)`
    : ''
  return [
    part('Header', item.exposure_type, item.exposure_type_display),
    part('Classifier', item.exposure_type_ml, item.exposure_type_ml_display) + conf,
    part('Manual', item.exposure_type_user, item.exposure_type_user_display),
  ].join(' · ')
}

function applyPreset(key) {
  const preset = PRESETS.find(p => p.key === key) || PRESETS[0]
  activePreset.value = preset.key
  classificationDetailsChoice.value = null
  filters.value = { ...emptyFilters(), ...preset.filters }
  selected.value = []
  currentPage.value = 1
  fetchFiles()
}

function resetFilters() {
  applyPreset('all')
}

// Filter bar: panel open state, active filters as chips (the file name search is always visible)
const filtersOpen = ref(false)
const FILTER_LABELS = {
  observation_run_name: 'Run',
  file_type: 'File type',
  instrument: 'Instrument',
  image_filter: 'Filter',
  telescope: 'Telescope',
  main_target: 'Main target',
  effective_exposure_type: 'Type',
  exposure_type: 'Header type',
  exposure_type_ml: 'Classifier type',
  exposure_type_user: 'Manual type',
  has_user_type: 'Manual type set',
  exposure_disagreement: 'Header ≠ classifier',
  ml_abstained: 'Classifier abstained',
  exptime_min: 'Exp. ≥',
  exptime_max: 'Exp. ≤',
  spectroscopy: 'Spectroscopy',
  spectrograph: 'Spectrograph',
  spectrograph_override: 'Spectrograph set manually',
  has_spectrograph_suggestion: 'Spectrograph suggestion',
  invalid_combination: 'Invalid combination',
  quality_flag: 'Quality',
  plate_solved: 'Plate solved',
  has_error: 'Plate error',
}
const CHIP_ITEM_LISTS = {
  effective_exposure_type: EXPOSURE_TYPE_ITEMS,
  exposure_type: EXPOSURE_TYPE_ITEMS,
  exposure_type_ml: EXPOSURE_TYPE_ITEMS,
  exposure_type_user: EXPOSURE_TYPE_ITEMS,
  spectrograph: SPECTROGRAPH_ITEMS,
  quality_flag: QUALITY_FLAG_ITEMS,
}
function filterValueText(key, value) {
  if (Array.isArray(value)) {
    const list = CHIP_ITEM_LISTS[key] || []
    return value.map(v => list.find(i => i.value === v)?.label || v).join(', ')
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (key === 'has_spectrograph_suggestion') return suggestionFilterItems.find(i => i.value === value)?.title || value
  if (key === 'exptime_min' || key === 'exptime_max') return `${value} s`
  return String(value)
}
// Chips show the filters of the last fetch, not unapplied edits in the panel
const appliedFilters = ref(emptyFilters())
const activeFilterChips = computed(() => Object.entries(appliedFilters.value)
  .filter(([key, value]) => key !== 'file_name' && (Array.isArray(value) ? value.length : (value !== null && value !== undefined && value !== '')))
  .map(([key, value]) => {
    const label = FILTER_LABELS[key] || key
    const text = filterValueText(key, value)
    // Yes/No filters read better without ": Yes"
    if (value === true) return { key, label }
    return { key, label: label.endsWith('≥') || label.endsWith('≤') ? `${label} ${text}` : `${label}: ${text}` }
  }))

const hasActiveFilters = computed(() => !!appliedFilters.value.file_name || activeFilterChips.value.length > 0)

function applyFilters() {
  currentPage.value = 1
  selected.value = []
  fetchFiles()
}

function removeFilter(key) {
  filters.value = { ...filters.value, [key]: emptyFilters()[key] }
  applyFilters()
}

// The file name search filters while typing (the other filters apply with "Apply filters")
let lastFileName = null
const debouncedFileNameSearch = debounce(() => {
  if ((filters.value.file_name || null) !== lastFileName) applyFilters()
}, 400)
watch(() => filters.value.file_name, debouncedFileNameSearch)

async function fetchFiles() {
  loading.value = true
  lastFileName = filters.value.file_name || null
  appliedFilters.value = { ...filters.value }
  try {
    router.replace({ query: filtersToQuery() })
    const res = await (useAdminList.value ? api.getAdminDataFiles : api.getAllDataFiles)(buildParams())
    items.value = res.results || []
    totalItems.value = res.count ?? res.total ?? items.value.length
  } catch (e) {
    notify.error('Failed to fetch data files')
    items.value = []
    totalItems.value = 0
  } finally {
    loading.value = false
  }
}

function handlePageChange(p) {
  if (p >= 1 && p <= totalPages.value) {
    currentPage.value = p
    fetchFiles()
  }
}

function handleItemsPerPageChange() {
  savePageSize(PAGE_SIZE_KEY, itemsPerPage.value)
  currentPage.value = 1
  fetchFiles()
}

const keyMap = {
  file_name: 'datafile',
  observation_run_name: 'observation_run',
  file_type: 'file_type',
  main_target: 'main_target',
  instrument: 'instrument',
  filter: 'filter_normalized',
  exposure_type: 'exposure_type',
  exposure_type_ml: 'exposure_type_ml',
  exposure_type_user: 'exposure_type_user',
  spectrograph: 'spectrograph',
  exptime: 'exptime',
  plate_solved: 'plate_solved',
}

function handleSortChange(opts) {
  if (opts?.sortBy?.length) {
    const s = opts.sortBy[0]
    sortBy.value = keyMap[s.key] || s.key || 'pk'
    sortOrder.value = s.order || 'asc'
    currentPage.value = 1
    fetchFiles()
  }
}

async function openPreview(item) {
  previewDialog.value = true
  previewTitle.value = item.file_name
  previewUrl.value = api.getDataFileThumbnailUrl(item.pk, 512)
  previewLoading.value = true
  previewError.value = null
}

async function openHeader(item) {
  headerDialog.value = true
  headerTitle.value = `FITS Header: ${item.file_name}`
  headerData.value = null
  headerLoading.value = true
  headerError.value = null
  try {
    headerData.value = await api.getDataFileHeader(item.pk)
  } catch (e) {
    headerError.value = 'Failed to load header'
  } finally {
    headerLoading.value = false
  }
}

function openWcs(item) {
  wcsDialog.value = true
  wcsTitle.value = `WCS: ${item.file_name}`
  wcsData.value = item
}

function triggerPlateSolveSingle(item) {
  startPlateSolve([item.pk], item.file_name)
}

async function reEvaluateSingle(item) {
  reEvalSingle.value = item.pk
  try {
    const res = await api.adminReEvaluateDataFiles([item.pk])
    notify.success(`Re-evaluated: ${res.evaluated} success, ${res.skipped} skipped, ${res.errors} errors`)
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to re-evaluate')
  } finally {
    reEvalSingle.value = null
  }
}

async function clearOverrideSingleItem(item) {
  clearOverrideSingle.value = item.pk
  try {
    await api.adminClearAllOverrides('datafile', item.pk)
    notify.success('Override flags cleared')
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to clear overrides')
  } finally {
    clearOverrideSingle.value = null
  }
}

async function bulkPlateSolve() {
  if (selectedIds.value.length === 0) return
  // The button is free again once the task is queued; the rows show the progress
  busy.value.plateSolve = true
  try {
    if (await startPlateSolve([...selectedIds.value])) selected.value = []
  } finally {
    busy.value.plateSolve = false
  }
}

async function bulkReEvaluate() {
  if (selectedIds.value.length === 0) return
  busy.value.reEvaluate = true
  try {
    const res = await api.adminReEvaluateDataFiles(selectedIds.value)
    notify.success(`Re-evaluated: ${res.evaluated} success, ${res.skipped} skipped${res.errors ? `, ${res.errors} errors` : ''}`)
    selected.value = []
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to re-evaluate')
  } finally {
    busy.value.reEvaluate = false
  }
}

async function bulkClearOverrides() {
  if (selectedIds.value.length === 0) return
  busy.value.clearOverrides = true
  try {
    for (const id of selectedIds.value) {
      await api.adminClearAllOverrides('datafile', id)
    }
    notify.success(`Cleared overrides for ${selectedIds.value.length} file(s)`)
    selected.value = []
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to clear overrides')
  } finally {
    busy.value.clearOverrides = false
  }
}

async function bulkDownloadSelected() {
  const ids = selectedIds.value
  if (!ids.length) return
  busy.value.download = true
  try {
    const selectedRows = (selected.value || []).filter(
      (row) => row && typeof row === 'object' && ids.includes(row.pk || row.id)
    )
    try {
      notify.info(await buildDownloadPrepMessage({ fileCount: ids.length, items: selectedRows }), 18000)
    } catch {}
    const res = await api.createBulkDownloadJob(ids, {})
    const jobId = res?.job_id
    const jobToken = res?.job_token || null
    if (!jobId) {
      notify.error('Failed to create download job')
      return
    }
    await pollDownloadJobUntilReady(jobId, { jobToken })
    await api.downloadJobFile(jobId, jobToken)
    notify.success('Download started')
  } catch (e) {
    notify.error(e?.message || 'Download failed')
  } finally {
    busy.value.download = false
  }
}

function openClassificationDialog(item) {
  classificationItems.value = item ? [item] : selected.value.filter(row => row && typeof row === 'object')
  if (!classificationItems.value.length) return
  classificationDialog.value = true
}

async function onClassificationSaved() {
  if (classificationItems.value.length > 1) selected.value = []
  await fetchFiles()
}

async function setSpectrographs(groups, message) {
  // groups: Map value -> [ids]; sets the spectrograph manually (override) per value
  for (const [value, ids] of groups) {
    await api.updateClassification(ids, { spectrograph: value, spectrograph_override: true })
  }
  const count = [...groups.values()].reduce((n, ids) => n + ids.length, 0)
  notify.success(`${message}: ${count} file(s)`)
  suggestionPanel.value?.load()
  await fetchFiles()
}

async function acceptSuggestion(item, value) {
  suggestionBusy.value = item.pk
  try {
    await setSpectrographs(new Map([[value, [item.pk]]]), 'Suggestion accepted')
  } catch (e) {
    notify.error('Failed to accept the suggestion')
  } finally {
    suggestionBusy.value = null
  }
}

async function keepCurrent(item) {
  suggestionBusy.value = item.pk
  try {
    await setSpectrographs(new Map([[item.spectrograph || 'N', [item.pk]]]), 'Current value kept')
  } catch (e) {
    notify.error('Failed to keep the current value')
  } finally {
    suggestionBusy.value = null
  }
}

function groupSelected(valueOf) {
  const groups = new Map()
  for (const row of selected.value) {
    const value = row && typeof row === 'object' ? valueOf(row) : null
    if (!value) continue
    if (!groups.has(value)) groups.set(value, [])
    groups.get(value).push(row.pk)
  }
  return groups
}

async function bulkAcceptSuggestions() {
  // Rows whose heuristics disagree are skipped
  const groups = groupSelected(row => {
    const s = openSuggestion(row)
    return s && s.values.length === 1 ? s.values[0] : null
  })
  if (!groups.size) {
    notify.warning('No selected file has a unique open suggestion')
    return
  }
  busy.value.suggestions = true
  try {
    await setSpectrographs(groups, 'Suggestions accepted')
    selected.value = []
  } catch (e) {
    notify.error('Failed to accept the suggestions')
  } finally {
    busy.value.suggestions = false
  }
}

async function bulkKeepCurrent() {
  const groups = groupSelected(row => (openSuggestion(row) ? (row.spectrograph || 'N') : null))
  if (!groups.size) {
    notify.warning('No selected file has an open suggestion')
    return
  }
  busy.value.suggestions = true
  try {
    await setSpectrographs(groups, 'Current values kept')
    selected.value = []
  } catch (e) {
    notify.error('Failed to keep the current values')
  } finally {
    busy.value.suggestions = false
  }
}

function openLinkObjectDialog(item) {
  if (item) {
    linkObjectDialogBulk.value = false
    linkObjectDatafileIds.value = [item.pk]
  } else {
    linkObjectDialogBulk.value = true
    linkObjectDatafileIds.value = selectedIds.value.length ? [...selectedIds.value] : []
  }
  linkObjectForm.value = { selectedObject: null }
  if (linkObjectSearchTimer) clearTimeout(linkObjectSearchTimer)
  linkObjectSearchSeq++
  linkObjectSearchLoading.value = false
  linkObjectSearchResults.value = []
  linkObjectSingle.value = item ? item.pk : null
  linkObjectDialog.value = true
}

function linkObjectItemSubtitle(obj) {
  if (!obj) return ''
  const parts = []
  if (obj.object_type_display) parts.push(obj.object_type_display)
  if (obj.search_match_via) parts.push(`via alias ${obj.search_match_via}`)
  return parts.join(' · ')
}

let linkObjectSearchTimer = null
let linkObjectSearchSeq = 0

function searchObjectsForLink(q) {
  const search = (q || '').trim()
  if (linkObjectSearchTimer) clearTimeout(linkObjectSearchTimer)
  const seq = ++linkObjectSearchSeq
  const selected = linkObjectForm.value.selectedObject
  // Vuetify resets/sets the search text on blur and on selection; do not
  // re-query (or wipe the list) in those cases, otherwise the selected item
  // disappears from the items and its raw id is shown.
  if (!search || (selected && search === selected.name)) {
    linkObjectSearchLoading.value = false
    return
  }
  if (search.length < 2) {
    linkObjectSearchResults.value = selected ? [selected] : []
    linkObjectSearchLoading.value = false
    return
  }
  linkObjectSearchLoading.value = true
  linkObjectSearchTimer = setTimeout(async () => {
    try {
      const res = await api.getObjectsVuetify({ page: 1, itemsPerPage: 50, search })
      // Ignore responses of outdated queries (typing fires several requests)
      if (seq !== linkObjectSearchSeq) return
      linkObjectSearchResults.value = res?.items || res?.results || []
    } catch (e) {
      if (seq === linkObjectSearchSeq) linkObjectSearchResults.value = []
    } finally {
      if (seq === linkObjectSearchSeq) linkObjectSearchLoading.value = false
    }
  }, 250)
}

async function saveLinkObject() {
  const objectId = linkObjectForm.value.selectedObject?.pk
  if (!objectId || linkObjectDatafileIds.value.length === 0) return
  linkObjectSaving.value = true
  if (linkObjectDialogBulk.value) busy.value.linkObject = true
  try {
    const res = await api.adminLinkDatafilesToObject(linkObjectDatafileIds.value, objectId)
    const msg = res?.linked > 0
      ? `Linked ${res.linked} file(s) to object${res.already_linked > 0 ? ` (${res.already_linked} already linked)` : ''}`
      : res?.already_linked > 0 ? `${res.already_linked} file(s) were already linked` : 'No files linked'
    notify.success(msg)
    linkObjectDialog.value = false
    selected.value = []
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to link to object')
  } finally {
    linkObjectSaving.value = false
    linkObjectSingle.value = null
    busy.value.linkObject = false
  }
}

function openUnlinkConfirm(item) {
  if (item) {
    unlinkConfirmIds.value = [item.pk]
    unlinkConfirmBulk.value = false
  } else {
    unlinkConfirmIds.value = [...selectedIds.value]
    unlinkConfirmBulk.value = true
    if (!unlinkConfirmIds.value.length) return
  }
  unlinkConfirmDialog.value = true
}

async function confirmUnlinkFromObjects() {
  const ids = unlinkConfirmIds.value
  if (!ids.length) {
    unlinkConfirmDialog.value = false
    return
  }
  unlinkConfirmSaving.value = true
  if (unlinkConfirmBulk.value) busy.value.unlinkObject = true
  else if (ids.length) unlinkObjectSingle.value = ids[0]
  try {
    const res = await api.adminUnlinkDatafilesFromObjects(ids)
    const msg = res?.unlinked > 0 ? `Unlinked ${res.unlinked} association(s) from ${res.objects_updated ?? 0} object(s)` : 'No object associations to remove'
    notify.success(msg)
    unlinkConfirmDialog.value = false
    if (unlinkConfirmBulk.value) selected.value = []
    await fetchFiles()
  } catch (e) {
    notify.error('Failed to unlink from objects')
  } finally {
    unlinkConfirmSaving.value = false
    unlinkObjectSingle.value = null
    busy.value.unlinkObject = false
  }
}

const loadingRuns = ref(false)
async function loadObservationRuns() {
  loadingRuns.value = true
  try {
    const res = await api.getObservationRunNames()
    observationRuns.value = res.results ?? res ?? []
  } catch {
    observationRuns.value = []
  } finally {
    loadingRuns.value = false
  }
}

async function loadObjectNamesForTargets() {
  try {
    const res = await api.getObjectsVuetify({ page: 1, itemsPerPage: 5000 })
    objectNamesForTargets.value = res?.items ?? res?.results ?? []
  } catch {
    objectNamesForTargets.value = []
  }
}

// Choices of the filter select: canonical filter names of the visible files with counts
const filterNameItems = ref([])
async function loadFilterNames() {
  try {
    const res = await api.getDataFileFilterNames()
    filterNameItems.value = (res?.results || []).map(f => ({ title: `${f.filter} (${f.n_files})`, value: f.filter }))
  } catch {
    filterNameItems.value = []
  }
}

onMounted(() => {
  loadObservationRuns()
  loadObjectNamesForTargets()
  loadFilterNames()
  const preset = PRESETS.find(p => p.key === route.query.preset)
  activePreset.value = preset ? preset.key : 'all'
  filters.value = filtersFromQuery(route.query)
  fetchFiles()
})
</script>

<style scoped>
.filter-group-title {
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  color: rgba(var(--v-theme-on-surface), 0.7);
  margin: 4px 0 8px;
}

.cell-truncate { max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: inline-block; vertical-align: middle; }
/* Long run names (e.g. 2018-02-08_einstein_tower) scroll inside the cell instead of widening the column */
.cell-scroll { max-width: 140px; overflow-x: auto; white-space: nowrap; scrollbar-width: thin; }
/* The global table style hides overflow; scroll horizontally when the columns do not fit */
.datafiles-table :deep(.v-table__wrapper) { overflow-x: auto; }
.datafiles-table :deep(th) { white-space: nowrap; }
/* Many columns: half the default cell padding so the table fits the regular content width */
.datafiles-table :deep(th),
.datafiles-table :deep(td) { padding-inline: 8px; }
.suggestion-cell { min-width: 200px; }
.preview-container { min-height: 200px; }
.preview-placeholder { min-height: 200px; }
</style>
