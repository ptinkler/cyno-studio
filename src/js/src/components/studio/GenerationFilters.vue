<script setup lang="ts">
import { computed } from 'vue'
import FilterPopover from './FilterPopover.vue'
import FilterRow from './FilterRow.vue'
import type { LengthFilter } from '../../composables/studioTypes'

const props = withDefaults(
  defineProps<{
    /** Names of the models the shown items were made with. */
    models?: readonly string[] | undefined
    /** Some video has a known length, so Length is offered. */
    lengths?: boolean | undefined
    /** The Favourites page is favourites-only already. */
    favFilter?: boolean | undefined
    /** Filters the page adds itself (in the slot) that are switched on. */
    extraActive?: number | undefined
    /** Offer Type (All / Images / Videos); off where the page has its own tabs for it. */
    typeFilter?: boolean | undefined
  }>(),
  { models: () => [], lengths: false, favFilter: true, extraActive: 0, typeFilter: true },
)
const emit = defineEmits<{ clear: [] }>()
const kind = defineModel<string>('kind', { default: 'all' })
const favOnly = defineModel<boolean>('favOnly', { default: false })
const model = defineModel<string>('model', { default: '' })
const length = defineModel<LengthFilter>('length', { default: 'any' })

const active = computed(
  () =>
    (kind.value !== 'all' ? 1 : 0) +
    (favOnly.value ? 1 : 0) +
    (model.value ? 1 : 0) +
    (length.value !== 'any' ? 1 : 0) +
    props.extraActive,
)

const KINDS = [
  { id: 'all', label: 'All' },
  { id: 'image', label: 'Images' },
  { id: 'video', label: 'Videos' },
]
const LENGTHS: readonly { id: LengthFilter; label: string }[] = [
  { id: 'any', label: 'Any' },
  { id: 'short', label: 'Up to 5 s' },
  { id: 'medium', label: '5 to 10 s' },
  { id: 'long', label: 'Over 10 s' },
]

function clear(): void {
  kind.value = 'all'
  favOnly.value = false
  model.value = ''
  length.value = 'any'
  emit('clear')
}
</script>

<template>
  <FilterPopover :active="active" @clear="clear">
    <FilterRow v-if="typeFilter" label="Type">
      <span class="seg" role="group" aria-label="Type">
        <button
          v-for="k in KINDS"
          :key="k.id"
          :class="{ on: kind === k.id }"
          :aria-label="k.label"
          :aria-pressed="kind === k.id"
          @click.prevent="kind = k.id"
        >
          {{ k.label }}
        </button>
      </span>
    </FilterRow>
    <FilterRow v-if="favFilter" label="Favourites only">
      <input v-model="favOnly" type="checkbox" class="gcheck" />
    </FilterRow>
    <FilterRow v-if="models.length > 1" label="Model">
      <select v-model="model">
        <option value="">Any</option>
        <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
      </select>
    </FilterRow>
    <FilterRow v-if="lengths" label="Length">
      <select v-model="length">
        <option v-for="l in LENGTHS" :key="l.id" :value="l.id">{{ l.label }}</option>
      </select>
    </FilterRow>
    <slot></slot>
  </FilterPopover>
</template>

<style scoped>
.gcheck {
  width: 1rem;
  height: 1rem;
  accent-color: var(--saccent);
}
</style>
