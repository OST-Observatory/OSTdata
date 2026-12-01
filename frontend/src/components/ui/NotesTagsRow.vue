<template>
  <!-- Both empty: one slim line with the edit actions; nothing at all for users who cannot edit -->
  <v-row v-if="isEmpty && (canEditNotes || canEditTags)">
    <v-col cols="12" class="py-0">
      <v-card>
        <v-card-text class="d-flex align-center flex-wrap empty-line">
          <span class="text-medium-emphasis">No notes or tags</span>
          <v-spacer />
          <v-btn v-if="canEditNotes" size="small" variant="text" color="primary" prepend-icon="mdi-pencil" @click="emit('edit-notes')">
            Add note
          </v-btn>
          <v-btn v-if="canEditTags" size="small" variant="text" color="primary" prepend-icon="mdi-tag-plus" @click="emit('edit-tags')">
            Add tags
          </v-btn>
        </v-card-text>
      </v-card>
    </v-col>
  </v-row>

  <!-- Notes and tags side by side, only as high as their content -->
  <v-row v-else-if="!isEmpty">
    <v-col cols="12" md="8" class="py-0">
      <v-card class="notes-tags-card">
        <v-card-title class="d-flex align-center">
          Notes
          <v-spacer />
          <v-btn v-if="canEditNotes" icon size="small" variant="text" aria-label="Edit notes" @click="emit('edit-notes')">
            <v-icon>mdi-pencil</v-icon>
            <v-tooltip activator="parent" location="bottom">Edit notes</v-tooltip>
          </v-btn>
        </v-card-title>
        <v-card-text>
          <div v-if="note" class="notes-text">{{ note }}</div>
          <div v-else class="text-medium-emphasis">No notes available</div>
        </v-card-text>
      </v-card>
    </v-col>
    <v-col cols="12" md="4" class="py-0">
      <v-card class="notes-tags-card">
        <v-card-title class="d-flex align-center">
          Tags
          <v-spacer />
          <v-btn v-if="canEditTags" icon size="small" variant="text" aria-label="Edit tags" @click="emit('edit-tags')">
            <v-icon>mdi-pencil</v-icon>
            <v-tooltip activator="parent" location="bottom">Edit tags</v-tooltip>
          </v-btn>
        </v-card-title>
        <v-card-text>
          <div v-if="tags.length" class="d-flex flex-wrap tag-list">
            <TagChip v-for="(tag, idx) in tags" :key="tag.pk || tag.name || idx" :tag="tag" />
          </div>
          <div v-else class="text-medium-emphasis">No tags assigned</div>
        </v-card-text>
      </v-card>
    </v-col>
  </v-row>
</template>

<script setup>
import { computed } from 'vue'
import TagChip from '@/components/ui/TagChip.vue'

/**
 * Row with the notes and tags cards of an object or run (side by side, as high as their content).
 * Both empty: a slim line with the edit actions, or nothing for users who cannot edit.
 */
const props = defineProps({
  note: { type: String, default: '' },
  tags: { type: Array, default: () => [] },
  canEditNotes: { type: Boolean, default: false },
  canEditTags: { type: Boolean, default: false },
})
const emit = defineEmits(['edit-notes', 'edit-tags'])

const isEmpty = computed(() => !(props.note || '').trim() && !props.tags.length)
</script>

<style scoped>
/* Both cards of the row as high as the taller one */
.notes-tags-card {
  height: calc(100% - 16px);
}

.notes-text {
  white-space: pre-wrap;
  word-break: break-word;
  /* Long notes scroll instead of making the cards tall */
  max-height: 160px;
  overflow-y: auto;
}

.tag-list {
  gap: 8px;
}

.empty-line {
  gap: 8px;
  padding-top: 8px;
  padding-bottom: 8px;
}
</style>
