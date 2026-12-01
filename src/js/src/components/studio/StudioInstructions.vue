<script setup lang="ts">
import InspectorSection from './InspectorSection.vue'
import type { Instruction, InstructionGroup } from '../../composables/chatSettingsApi'
import type { InstructionEditEvent, InstructionTarget } from '../../composables/studioTypes'
import InstructionPicker from '../chat/InstructionPicker.vue'

withDefaults(
  defineProps<{
    instructions?: readonly Instruction[] | undefined
    groups?: readonly InstructionGroup[] | undefined
    snippetIds?: readonly number[] | undefined
    groupIds?: readonly number[] | undefined
    summary?: string | undefined
    pausedSnippets?: readonly number[] | undefined
    pausedGroups?: readonly number[] | undefined
  }>(),
  {
    instructions: () => [],
    groups: () => [],
    snippetIds: () => [],
    groupIds: () => [],
    summary: '',
    pausedSnippets: () => [],
    pausedGroups: () => [],
  },
)
defineEmits<{
  'update:snippetIds': [ids: number[]]
  'update:groupIds': [ids: number[]]
  manage: []
  edit: [target: InstructionEditEvent]
  pause: [target: InstructionTarget]
  resume: [target: InstructionTarget]
}>()
</script>

<template>
  <InspectorSection title="Instructions">
    <InstructionPicker
      :instructions="instructions"
      :groups="groups"
      :snippet-ids="snippetIds"
      :group-ids="groupIds"
      :paused-snippets="pausedSnippets"
      :paused-groups="pausedGroups"
      @update:snippet-ids="$emit('update:snippetIds', $event)"
      @update:group-ids="$emit('update:groupIds', $event)"
      @manage="$emit('manage')"
      @edit="$emit('edit', $event)"
      @pause="$emit('pause', $event)"
      @resume="$emit('resume', $event)"
    />
    <div v-if="summary" class="attached">{{ summary }}</div>
  </InspectorSection>
</template>

<style scoped>
.attached {
  margin-top: 0.5333rem;
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.5;
}
</style>
