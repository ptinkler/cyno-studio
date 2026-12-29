import { ref, reactive, computed, onScopeDispose } from 'vue'
import type { ShownMessage } from './chatConversationsApi'
import type { Catalogues, ComposerSettings } from './useComposerSettings'
import type { Conversation, ConversationSummary } from './chatConversationsApi'
import type { ImagePick, InstructionEditEvent, Space, Spend, ThreadKind, UiMessage } from './studioTypes'
import { fetchChatModels } from './chatModelsApi'
import { fetchChatStatus } from './chatSettingsApi'
import { useChatBalances } from './useChatBalances'
import { useCharacterMentions } from './useCharacterMentions'
import { useChatCharacters } from './useChatCharacters'
import { useChatInstructions } from './useChatInstructions'
import { useMessagePolling } from './useMessagePolling'
import { useStudioAttachments } from './useStudioAttachments'
import { useStudioPauses } from './useStudioPauses'
import { useStudioMedia } from './useStudioMedia'
import { useStudioEnhance, useStudioEstimate } from './useStudioPrompt'
import { useStudioReuse } from './useStudioReuse'
import { useStudioSidebar } from './useStudioSidebar'
import { useStudioThreads } from './useStudioThreads'
import { useStudioTurns } from './useStudioTurns'
import type { ShowToast } from './useToast'

const BALANCE_REFRESH_MS = 2 * 60 * 1000

// All of Studio's state + behaviour, kept out of the view so the components
// stay presentational. `settings` is a useComposerSettings() instance (shared
// with the inspector's model pickers); `models` is its catalogue, filled here.
// This is the composition root: it owns the shared state and wires the focused composables together
// (attachments, threads, turns, prompt tools, media actions, sidebar).
export function useStudio({
  models,
  settings,
  showToast,
}: {
  models: Catalogues
  settings: ComposerSettings
  showToast: ShowToast
}) {
  const { selected, mode, turnSettings, applyDefaults } = settings

  const modelsLoading = ref(true)
  const providers = reactive({ openrouter: true, venice: false })
  const { balances, refresh: refreshBalances } = useChatBalances(providers)
  const threads = ref<ConversationSummary[]>([])
  const spaces = ref<Space[]>([])
  const active = ref<string | null>(null)
  const activeThread = ref<Conversation | null>(null)
  const messages = ref<UiMessage[]>([])
  const loading = ref(false)
  // Threads with a live turn: generation blocks only its own thread, not the app
  const sendingIds = ref(new Set<string | null>())
  // Which lane the composer feeds: 'gallery' sends are standalone exchanges that
  // never block (or join) the chat, so the gallery view is never "sending".
  const lane = ref<'gallery' | null>(null)
  const sending = computed(() => lane.value !== 'gallery' && sendingIds.value.has(active.value))
  const streamingId = ref<number | string | null>(null)
  const draft = ref('')
  const spend = ref<Spend | null>(null)
  // The thread being created from scratch opens on this view ('chat' | 'gallery')
  const newKind = ref<ThreadKind>('chat')

  // The composables below need each other's functions before they exist; these call through at use time.
  const ensureThread = (): Promise<string> => threadApi.ensureThread()
  const messageIndex = (id: number | string | null | undefined): number => messages.value.findIndex(m => m.id === id)
  function replaceMessage(fresh: ShownMessage): void {
    const i = messageIndex(fresh.id)
    if (i !== -1) messages.value.splice(i, 1, fresh)
  }

  const att = useStudioAttachments({ active, settings, draft, showToast, ensureConversation: ensureThread })
  const {
    attachments,
    addFiles,
    addFromLibrary,
    addChatImage,
    addChatMedia,
    remove: removeAttachment,
    clear: clearAttachments,
    bringTo,
    uploading,
    unusedAttachments,
    imageLimit,
    room,
  } = att

  const { paused, NO_PAUSED, pausedInstructionIds, setPaused } = useStudioPauses({ active, showToast })
  // Instructions + characters attached to the thread
  const instr = useChatInstructions({ convId: active, conversation: activeThread, showToast })
  const chars = useChatCharacters({ convId: active, settings, ensureConversation: ensureThread, showToast })
  const {
    instructions,
    groups: instructionGroups,
    instructionIds,
    groupIds: instructionGroupIds,
    attachedInstructions,
    attachedGroups,
    attachmentSummary: instructionSummary,
    loadInstructions,
    setInstructions,
    setGroups,
    onInstructionsChanged,
  } = instr
  const {
    characters,
    characterIds,
    charEditor,
    attachedCharacters,
    characterNames,
    characterSupport,
    loadCharacters,
    setCharacters,
    editCharacter,
    newCharacter,
    onCharacterSaved,
    onCharacterDeleted,
  } = chars
  const { mentionableImages, attachLook, written } = useCharacterMentions({
    settings,
    characters,
    attachments,
    room,
    addFromLibrary,
    showToast,
  })
  const editingInstruction = ref<InstructionEditEvent | null>(null)

  const noPrompt = computed(() => {
    const info = settings.activeInfo.value
    return !!info && 'no_prompt' in info && !!info.no_prompt
  })
  const canSend = computed(
    () =>
      (!!draft.value.trim() || attachments.value.some(a => a.file) || noPrompt.value) &&
      !uploading.value &&
      !sending.value,
  )
  const activeTitle = computed(() => {
    const title = threads.value.find(t => t.id === active.value)?.title
    return title === undefined || title === '' ? 'New thread' : title
  })
  // Which view the current thread opens on. A saved thread carries its own
  // kind; an unsaved new thread uses the kind picked in the sidebar.
  const activeKind = computed<ThreadKind>(() => (active.value ? (activeThread.value?.kind ?? 'chat') : newKind.value))

  // Something was billed (a reply or generation landed): refresh every figure
  // that depends on it instead of waiting for a reload
  function refreshAfterBilling(): void {
    void threadApi.loadLists()
    void threadApi.refreshSpend(active.value)
    void refreshBalances()
  }
  const polling = useMessagePolling({ messages, streamingId, replace: replaceMessage, onFinished: refreshAfterBilling })
  // Balances also drift outside this tab (other devices, other chats): re-check
  // when the tab is shown again and every couple of minutes while it is. Both
  // are torn down with the scope that created them — a listener and a timer
  // that outlive it would keep firing against a dead component.
  const onShown = (): void => {
    if (document.visibilityState === 'visible') void refreshBalances()
  }
  document.addEventListener('visibilitychange', onShown)
  const balanceTimer = setInterval(onShown, BALANCE_REFRESH_MS)
  onScopeDispose(() => {
    document.removeEventListener('visibilitychange', onShown)
    clearInterval(balanceTimer)
  })

  const state = { threads, spaces, active, activeThread, messages, loading, spend, newKind, sending }
  const threadApi = useStudioThreads({
    state,
    settings,
    link: { instructionIds, instructionGroupIds, characterIds, paused, NO_PAUSED },
    polling,
    showToast,
  })
  const { loadLists, openThread, newThread, setThreadKind, deleteExchange, switchBranch, forkFrom } = threadApi

  const { runTurn, send, retry, editMessage, resendMessage, answer, stop } = useStudioTurns({
    state: { ...state, streamingId, draft, lane, sendingIds, canSend },
    composer: { attachments, unusedAttachments, imageLimit, clearAttachments, bringTo, turnSettings, written },
    thread: { openThread, ensureThread, messageIndex },
    polling,
    refreshAfterBilling,
    showToast,
  })

  const estimate = useStudioEstimate({ mode, selected, turnSettings, attachments, draft })
  const { enhancing, enhanceDraft } = useStudioEnhance({ mode, selected, draft, showToast })
  const { applyGenerationSettings } = useStudioReuse({
    draft,
    settings,
    attachments: { clearAttachments, addChatMedia, addChatImage },
  })
  const {
    regenerateMedia,
    reword,
    showMediaVersion,
    hideMediaVersion,
    showTextVersion,
    showSetAsideMedia,
    favouriteMedia,
  } = useStudioMedia({
    messages,
    messageIndex,
    replaceMessage,
    polling,
    showToast,
    selected,
    sending,
    runTurn,
    turnSettings,
    active,
  })
  const { toggleFav, renameThread, removeThread, moveThread, addSpace, renameSpace, removeSpace } = useStudioSidebar({
    threads,
    spaces,
    active,
    activeThread,
    showToast,
    newThread,
    loadLists,
  })

  async function loadModels(): Promise<void> {
    modelsLoading.value = true
    try {
      const { text, image, video, audio } = await fetchChatModels()
      Object.assign(models, { text, image, video, audio })
      applyDefaults()
    } catch {
      /* leave empty */
    } finally {
      modelsLoading.value = false
    }
  }

  async function loadStatus(): Promise<void> {
    try {
      const status = await fetchChatStatus()
      providers.openrouter = status.openrouter
      providers.venice = status.venice
    } catch {
      /* ignore */
    }
    void refreshBalances()
  }

  const goTo = (target: ImagePick['mode']): void => {
    if (target && target !== 'character') mode.value = target
  }

  // A video's saved frame: attached like a dropped picture, or the first picture of a new character
  function useFrame(frame: File, target: ImagePick['mode']): void {
    if (target === 'character') {
      void newCharacter([{ kind: 'file', file: frame, preview: URL.createObjectURL(frame) }])
      return
    }
    addFiles([frame])
    goTo(target)
  }

  // "Edit this image" / "animate this image": attach it and switch to that mode
  function useImage({ file, frame, mode: target, conversation_id: fromConv }: ImagePick = {}): void {
    if (frame) {
      useFrame(frame, target)
      return
    }
    if (file && !addChatImage(file, fromConv ?? null)) return
    goTo(target)
  }

  return {
    modelsLoading,
    threads,
    spaces,
    active,
    activeThread,
    messages,
    loading,
    sending,
    estimate,
    unusedAttachments,
    lane,
    streamingId,
    draft,
    attachments,
    uploading,
    addFiles,
    addFromLibrary,
    enhancing,
    enhanceDraft,
    removeAttachment,
    canSend,
    activeTitle,
    activeKind,
    newKind,
    favouriteMedia,
    setThreadKind,
    // instructions
    instructions,
    instructionGroups,
    instructionIds,
    instructionGroupIds,
    attachedInstructions,
    attachedGroups,
    instructionSummary,
    loadInstructions,
    setInstructions,
    setGroups,
    onInstructionsChanged,
    editingInstruction,
    // paused instructions
    pausedInstructionIds,
    setPaused,
    // characters
    characters,
    characterIds,
    charEditor,
    attachedCharacters,
    characterNames,
    characterSupport,
    loadCharacters,
    setCharacters,
    editCharacter,
    newCharacter,
    onCharacterSaved,
    onCharacterDeleted,
    mentionableImages,
    attachLook,
    providers,
    balances,
    spend,
    loadStatus,
    loadModels,
    loadLists,
    openThread,
    newThread,
    send,
    retry,
    editMessage,
    resendMessage,
    answer,
    switchBranch,
    forkFrom,
    regenerateMedia,
    applyGenerationSettings,
    stop,
    deleteExchange,
    useImage,
    reword,
    showTextVersion,
    showSetAsideMedia,
    showMediaVersion,
    hideMediaVersion,
    toggleFav,
    renameThread,
    removeThread,
    moveThread,
    addSpace,
    renameSpace,
    removeSpace,
  }
}

/** The Studio's state and behaviour, as the view and its helpers use it. */
export type Studio = ReturnType<typeof useStudio>
