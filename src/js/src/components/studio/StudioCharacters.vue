<script setup lang="ts">
import InspectorSection from './InspectorSection.vue'
import type { Character } from '../../composables/charactersApi'
import CharacterPicker from '../characters/CharacterPicker.vue'

const props = withDefaults(
  defineProps<{
    characters?: readonly Character[] | undefined
    characterIds?: readonly number[] | undefined
    names?: string | undefined
    /** Whether the picked models can use characters, and if not why. */
    support?: { ok: boolean; reason: string | null } | undefined
  }>(),
  {
    characters: () => [],
    characterIds: () => [],
    names: '',
    support: () => ({ ok: true, reason: null }),
  },
)
defineEmits<{
  'update:characterIds': [ids: number[]]
  edit: [character: Character]
  create: []
}>()
</script>

<template>
  <InspectorSection title="Characters">
    <CharacterPicker
      :model-value="characterIds"
      :characters="characters"
      create-label="New character (this thread)"
      @update:model-value="$emit('update:characterIds', $event)"
      @edit="$emit('edit', $event)"
      @create="$emit('create')"
    />
    <div v-if="names" class="attached">{{ names }}</div>
    <p v-if="!props.support.ok" class="warn">{{ props.support.reason }}</p>
  </InspectorSection>
</template>

<style scoped>
.warn {
  margin-top: 0.5333rem;
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.5;
}
.attached {
  margin-top: 0.5333rem;
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.5;
}
</style>
