import { ref, computed } from 'vue'
import type { Ref } from 'vue'
import type { components } from '../api/schema'
import { patchConversation } from './chatConversationsApi'
import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'

type PausedInstructions = components['schemas']['PausedInstructions']

/** What the pickers call a kind: 'snippet' and 'group' are the instruction kinds. */
type PickedKind = 'snippet' | 'group'

const NO_PAUSED = (): PausedInstructions => ({ instruction: [], instruction_group: [] })

// The snippets and groups paused on a thread (attached but not sent), and the call that changes that.
export function useStudioPauses({ active, showToast }: { active: Ref<string | null>; showToast: ShowToast }) {
  const paused = ref(NO_PAUSED())
  const pausedInstructionIds = computed(() => ({
    snippets: paused.value.instruction,
    groups: paused.value.instruction_group,
  }))

  async function setPaused({ kind: picked, id }: { kind: PickedKind; id: number }, pause: boolean): Promise<void> {
    const kind = picked === 'snippet' ? 'instruction' : 'instruction_group'
    const ids = paused.value[kind].filter(x => x !== id)
    paused.value = { ...paused.value, [kind]: pause ? [...ids, id] : ids }
    if (!active.value) return
    try {
      await patchConversation(active.value, { paused_instructions: paused.value })
    } catch (e) {
      showToast(`Couldn't update the thread: ${messageOf(e)}`, 'error')
    }
  }

  return { paused, NO_PAUSED, pausedInstructionIds, setPaused }
}
