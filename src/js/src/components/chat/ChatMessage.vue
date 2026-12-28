<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, ref, nextTick, watch } from 'vue'
import { marked } from 'marked'
import { vSafeHtml } from '../../directives/safeHtml'
import type { GenerationItem, ImagePick, RegenerateRequest, UiMessage } from '../../composables/studioTypes'
import { useCopy } from '../../composables/useClipboard'
import { replyCost } from '../../utils/format'
import { replyParts } from '../../utils/replyParts'
import { earlierWording } from '../../utils/mediaVersions'
import { fetchMessageRequest } from '../../composables/chatConversationsApi'
import { useModelName } from '../../composables/useModelName'
import ChatAttachments from './ChatAttachments.vue'
import ChatMediaCard from './ChatMediaCard.vue'
import CostChip from './CostChip.vue'
import ForkList from './ForkList.vue'
import PromptBox from './PromptBox.vue'
import PromptHistoryDialog from './PromptHistoryDialog.vue'
import RequestDialog from './RequestDialog.vue'
import ReplyControls from './ReplyControls.vue'
import ReplyQuestion from './ReplyQuestion.vue'
import VersionStepper from './VersionStepper.vue'

const props = withDefaults(
  defineProps<{
    message: UiMessage
    convId: string
    canRetry?: boolean | undefined
    canEdit?: boolean | undefined
    /** The ‹ › arrows are usable (not mid-reply). */
    canSwitch?: boolean | undefined
    /** ⑂ Branch on a reply (prompts go with canEdit). */
    canBranch?: boolean | undefined
    /** Edit / Redo a finished reply's text in place. */
    canReword?: boolean | undefined
    /** A prompt with no response yet: it can be sent again as it is. */
    canResend?: boolean | undefined
    /** The reply's question is waiting for its answer. */
    canAnswer?: boolean | undefined
    /** A response's prompt (for the "earlier prompt" marks). */
    prompt?: UiMessage | null | undefined
  }>(),
  {
    canRetry: false,
    canEdit: false,
    canSwitch: false,
    canBranch: false,
    canReword: false,
    canResend: false,
    canAnswer: false,
    prompt: null,
  },
)
const emit = defineEmits<{
  retry: []
  'open-media': [item: GenerationItem]
  stop: []
  edit: [text: string]
  resend: []
  /** To the question the reply stopped at. */
  answer: [text: string]
  regenerate: [request: RegenerateRequest]
  branch: [id: number]
  'use-image': [pick: ImagePick]
  reword: [instruction: string]
  'text-version': [index: number]
  /** Bring back the pictures a redo set aside. */
  'show-media': []
  'media-version': [pick: { mediaId: string; index: number }]
  'media-hide': [pick: { mediaId: string; index: number; hidden: boolean; then: number | null }]
  delete: []
  fork: []
  'open-chat': [id: string]
}>()

marked.setOptions({ gfm: true, breaks: true })

const isUser = computed(() => props.message.role === 'user')
const streaming = computed(() => props.message.status === 'streaming')
// Models sometimes echo a "[generated image: <prompt>]" line in their reply
// (older chat history recorded media that way). The image itself is shown
// below, so hide those lines — display only; the stored reply is untouched.
const MEDIA_NOTE_LINE =
  /^[ \t]*\[(?:generated (?:image|video)|(?:image|video) (?:rendering|failed))\b[^\n]*\][ \t]*$/gim
const cleaned = (words: string): string =>
  words
    .replace(MEDIA_NOTE_LINE, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
const displayText = computed(() => cleaned(props.message.content))
// The words, cut where the reply asked something: the answer shows there, and the rest carries on below it
const parts = computed(() =>
  replyParts(props.message.content, props.message.questions).map(({ words, question }) => {
    const text = cleaned(words)
    // cleaned by v-safe-html where it is shown
    return { markup: text ? marked.parse(text, { async: false }) : '', question }
  }),
)
const lastWords = computed(() => parts.value.at(-1)?.markup ?? '')
const waiting = computed(() => (lastWords.value ? undefined : parts.value.at(-2)?.question)) // asked, nothing after it
// Image/Video mode failures already show on the media card — don't repeat them
const errorShownOnMedia = computed(() =>
  props.message.media.some(m => m.status === 'error' && m.error === props.message.error),
)
const modelName = useModelName()
const modelShort = computed(() => modelName(props.message.model))
// Media-only replies (Image/Video mode) have no text model to name
const showTextModel = computed(() => !!props.message.content || !props.message.media.length)

// The reply's text on its own: Edit (say how to change it) or Redo (write it
// again) replaces just the words; the pictures stay. Each wording is kept and
// the ‹ › under the text switch between them, apart from the pictures' own.
const textVersions = computed(() => props.message.text_versions)
const words = computed(() => ({ versions: props.message.text_versions, shown: props.message.text_cost }))
const textShown = computed(() => props.message.text_shown)
const hasPendingMedia = computed(() => props.message.media.some(m => m.status === 'pending'))
const canRewordNow = computed(() => props.canReword && !hasPendingMedia.value)
const textBox = ref<{ text: string } | null>(null) // while the Edit text box is open
const hasMedia = computed(() => props.message.media.length > 0)
// A redo sets the pictures aside until it makes one of its own (its pending card shows); one that makes none leaves
// them aside, a click away (the server marks those words so). The arrows on a new picture step back to the old.
const mediaMarks = (): string =>
  JSON.stringify(props.message.media.map(m => [m.id, m.versions?.length ?? 0, m.file ?? null, m.status]))
const marksAtStart = ref<string | null>(null)
watch(
  streaming,
  now => {
    marksAtStart.value = now ? mediaMarks() : null
  },
  { immediate: true },
)
const setAside = computed(() =>
  marksAtStart.value !== null ? mediaMarks() === marksAtStart.value : !!props.message.media_set_aside,
)
const mediaAside = computed(() => hasMedia.value && setAside.value)
const showsMedia = computed(() => hasMedia.value && !mediaAside.value)

// The bar under the words: Copy, Redo text, the wordings' ‹ ›. A reply with no pictures also keeps its
// whole-reply controls and the models · cost here (one row); otherwise those go under the pictures.
const showCopy = computed(() => !streaming.value && !!displayText.value)
// Image and Video mode replies had no chat model, so they have no words to redo
const madeInMediaMode = computed(() => props.message.mode === 'image' || props.message.mode === 'video')
// ↻ on the words opens one box: say how they should change, or leave it empty to write them again. It sits
// under the words; a reply that is only pictures has none, so there it goes under the pictures.
const canRedoText = computed(
  () => !streaming.value && canRewordNow.value && !madeInMediaMode.value && (!!displayText.value || hasMedia.value),
)
const showRedoText = computed(() => canRedoText.value && !!displayText.value)
const showRedoFoot = computed(() => canRedoText.value && !displayText.value)
const REDO_TEXT_TITLE = 'Redo text'
const TEXT_BOX_HINT = 'How should it change? (optional) e.g. shorter, funnier, in French'
const showWordings = computed(() => textVersions.value > 1 && !streaming.value)
// The models that made the reply, named once each in its footer: the chat model, then each picture's or video's
const cost = computed(() => replyCost(props.message.cost, props.message.media))
const modelsLine = computed(() => {
  const names = showTextModel.value && modelShort.value ? [modelShort.value] : []
  for (const m of props.message.media) if (m.model) names.push(modelName(m.model))
  return [...new Set(names)].join(' · ')
})
// What the chat model was sent and answered, kept with the reply (older replies have none)
const showRequest = computed(
  () => !streaming.value && !isUser.value && props.message.has_request && typeof props.message.id === 'number',
)
const showTextBar = computed(
  () => !showsMedia.value || showCopy.value || showRequest.value || showRedoText.value || showWordings.value,
)
const modelRequest = ref<{ request: unknown; response: unknown; error: string } | null>(null)
async function viewRequest(): Promise<void> {
  const id = props.message.id
  if (typeof id !== 'number') return
  try {
    const { request, response } = await fetchMessageRequest(id)
    modelRequest.value = { request, response, error: '' }
  } catch (e) {
    modelRequest.value = { request: null, response: null, error: e instanceof Error ? e.message : String(e) }
  }
}

function submitTextEdit(): void {
  const text = textBox.value?.text.trim() ?? ''
  textBox.value = null
  emit('reword', text)
}
// Words made from an earlier wording of the prompt than the one it has now say so (hover: that wording)
const earlierText = computed(() =>
  earlierWording(props.message.prompt_version, props.prompt?.prompt_version, props.prompt?.prompt_history ?? []),
)
// A prompt's earlier wordings (🕓): picking one makes it the wording the next redo answers
const history = computed(() => (isUser.value ? (props.message.prompt_history ?? []) : []))
const historyOpen = ref(false)
function pickWording(index: number): void {
  historyOpen.value = false
  if (index !== props.message.text_shown) emit('text-version', index)
}

function stepText(by: number): void {
  const next = textShown.value + by
  if (next >= 0 && next < textVersions.value) emit('text-version', next)
}

// Branches: other versions of this turn (from edits/retries)
const siblings = computed(() => props.message.siblings)
const branchIndex = computed(() => siblings.value.indexOf(Number(props.message.id)))
function goBranch(step: number): void {
  const id = siblings.value[branchIndex.value + step]
  if (id !== undefined) emit('branch', id)
}

// The row under the pictures only appears when it has something in it
const hasReplyControls = computed(
  () =>
    showRedoFoot.value ||
    props.canRetry ||
    props.canBranch ||
    siblings.value.length > 1 ||
    !!props.message.forks?.length ||
    !!props.message.cost,
)
const showFoot = computed(() => showsMedia.value && (streaming.value || hasReplyControls.value || !!modelsLine.value))

const editing = ref(false)
const editText = ref('')
const editBox = ref<HTMLTextAreaElement | null>(null)
const EDIT_BOX_MAX_PX = 320

function fitEditBox(): void {
  const el = editBox.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${String(Math.min(el.scrollHeight, EDIT_BOX_MAX_PX))}px`
}

function startEdit(): void {
  editText.value = props.message.content
  editing.value = true
  void nextTick(() => {
    const el = editBox.value
    if (!el) return
    fitEditBox()
    el.focus({ preventScroll: true })
    el.setSelectionRange(el.value.length, el.value.length)
    el.closest('.msg')?.scrollIntoView({ block: 'nearest' })
  })
}

function submitEdit(): void {
  const text = editText.value.trim()
  if (!text && !props.message.media.length) return
  editing.value = false
  if (text !== props.message.content.trim()) emit('edit', text)
}

function onEditKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submitEdit()
  }
  if (event.key === 'Escape') editing.value = false
}

const { copiedKey, copy } = useCopy()
</script>

<template>
  <div class="msg" :class="isUser ? 'msg-user' : 'msg-assistant'">
    <div class="msg-body">
      <!-- User attachments sit above their text, like Gemini -->
      <ChatAttachments
        v-if="isUser && message.media?.length"
        :message="message"
        :conv-id="convId"
        @open-media="emit('open-media', $event)"
        @use-image="emit('use-image', $event)"
      />

      <div v-if="isUser && editing" class="edit-box">
        <textarea ref="editBox" v-model="editText" rows="1" @input="fitEditBox" @keydown="onEditKeydown"></textarea>
        <div class="edit-actions">
          <span class="edit-note"
            >Changes the prompt and redoes its response; the earlier wording is kept (see its history).</span
          >
          <button class="btn btn-sm" @click="editing = false">Cancel</button>
          <button
            class="btn btn-primary btn-sm"
            :disabled="!editText.trim() && !message.media?.length"
            @click="submitEdit"
          >
            Send
          </button>
        </div>
      </div>
      <div v-else-if="isUser && message.content" class="bubble">{{ message.content }}</div>
      <div
        v-if="isUser && !editing && (canEdit || message.content || siblings.length > 1 || message.forks?.length)"
        class="user-actions"
      >
        <ForkList
          v-if="message.forks?.length"
          :forks="message.forks"
          align="right"
          @open="id => emit('open-chat', id)"
        />
        <VersionStepper
          v-if="siblings.length > 1"
          class="branch-nav"
          :shown="branchIndex"
          :count="siblings.length"
          :enabled="canSwitch"
          prev-label="Previous version"
          next-label="Next version"
          @step="goBranch"
        />
        <button
          v-if="message.content"
          v-tip="'Copy prompt'"
          class="iconbtn"
          :class="{ on: copiedKey === 'prompt' }"
          aria-label="Copy prompt"
          @click="copy(message.content, 'prompt')"
        >
          <svg class="ic"><use :href="copiedKey === 'prompt' ? '#s-check' : '#s-copy'" /></svg>
        </button>
        <button
          v-if="history.length > 1"
          v-tip="'Earlier wordings of this prompt'"
          class="iconbtn"
          aria-label="Prompt history"
          @click="historyOpen = true"
        >
          <svg class="ic"><use href="#s-clock" /></svg>
        </button>
        <template v-if="canEdit">
          <button v-tip="'Edit prompt'" class="iconbtn" aria-label="Edit prompt" @click="startEdit">
            <svg class="ic"><use href="#s-pencil" /></svg>
          </button>
          <button v-if="canResend" v-tip="'Send it again'" class="iconbtn" aria-label="Resend" @click="emit('resend')">
            <svg class="ic"><use href="#s-repeat" /></svg>
          </button>
          <button v-tip="'Branch from here'" class="iconbtn" aria-label="Branch from here" @click="emit('fork')">
            <svg class="ic"><use href="#s-branch" /></svg>
          </button>
          <button v-tip="'Delete prompt'" class="iconbtn danger" aria-label="Delete prompt" @click="emit('delete')">
            <svg class="ic"><use href="#s-trash" /></svg>
          </button>
        </template>
      </div>

      <template v-if="!isUser">
        <template v-for="(part, i) in parts" :key="i">
          <div v-if="part.markup" v-safe-html="part.markup" class="markdown"></div>
          <ReplyQuestion
            v-if="part.question"
            :question="part.question"
            :conv-id="convId"
            :can-answer="canAnswer && part.question === waiting"
            @answer="text => emit('answer', text)"
          />
        </template>
        <div v-if="streaming && !lastWords && !showsMedia" class="thinking">
          <span></span><span></span><span></span>
        </div>
        <span v-if="streaming && lastWords" class="cursor"></span>

        <div v-if="message.status === 'error' && message.error && !errorShownOnMedia" class="msg-error">
          <svg class="ic sm"><use href="#s-warn" /></svg> {{ message.error }}
        </div>

        <!-- Controls for the words sit under the words, not under the pictures -->
        <div v-if="showTextBar" class="act-row text-bar" :class="{ fades: showsMedia }">
          <button
            v-if="showCopy"
            v-tip="'Copy reply'"
            class="iconbtn"
            :class="{ on: copiedKey === 'reply' }"
            aria-label="Copy reply"
            @click="copy(displayText, 'reply')"
          >
            <svg class="ic"><use :href="copiedKey === 'reply' ? '#s-check' : '#s-copy'" /></svg>
          </button>
          <button
            v-if="showRequest"
            v-tip="'View request'"
            class="iconbtn"
            aria-label="View request"
            @click="viewRequest"
          >
            <svg class="ic"><use href="#s-code" /></svg>
          </button>
          <button
            v-if="showRedoText"
            v-tip="REDO_TEXT_TITLE"
            class="iconbtn"
            :class="{ on: !!textBox }"
            :aria-label="REDO_TEXT_TITLE"
            @click="textBox = textBox ? null : { text: '' }"
          >
            <svg class="ic"><use href="#s-textredo" /></svg>
          </button>
          <span
            v-if="earlierText !== null"
            v-tip="`Written for an earlier wording: ${earlierText}`"
            class="earlier-tag"
            aria-label="Written for an earlier wording of the prompt"
            ><svg class="ic sm"><use href="#s-clock" /></svg
          ></span>
          <VersionStepper
            v-if="showWordings"
            class="text-ver"
            label="text"
            :shown="textShown"
            :count="textVersions"
            :enabled="canSwitch"
            prev-label="Previous text"
            next-label="Next text"
            title="Text versions"
            @step="stepText"
          />
          <button
            v-if="mediaAside && !streaming"
            v-tip="'Show the earlier pictures'"
            class="iconbtn"
            aria-label="Show the earlier pictures"
            :disabled="!canSwitch"
            @click="emit('show-media')"
          >
            <svg class="ic"><use href="#s-image" /></svg>
          </button>
          <ReplyControls
            v-if="!showsMedia"
            :message="message"
            :streaming="streaming"
            :can-retry="canRetry"
            :can-switch="canSwitch"
            :can-branch="canBranch"
            @stop="emit('stop')"
            @retry="emit('retry')"
            @fork="emit('fork')"
            @branch="id => emit('branch', id)"
            @open-chat="id => emit('open-chat', id)"
          />
          <span v-if="!showsMedia && (modelsLine || message.cost)" class="meta-info">
            <span v-if="modelsLine" class="model">{{ modelsLine }}</span>
            <template v-if="modelsLine && cost"> · </template>
            <CostChip v-if="cost" :total="cost" :media="message.media" :words="words" />
          </span>
        </div>
        <PromptBox
          v-if="textBox && displayText"
          v-model="textBox.text"
          class="text-box"
          :placeholder="TEXT_BOX_HINT"
          hint="Rewrites the words only: the pictures stay"
          submit-label="Change the text"
          empty-label="Write it again"
          @submit="submitTextEdit"
          @cancel="textBox = null"
        />

        <div v-if="showsMedia" class="media-grid" :class="{ single: message.media.length === 1 }">
          <ChatMediaCard
            v-for="item in message.media"
            :key="item.id"
            :item="item"
            :message="message"
            :conv-id="convId"
            :can-switch="canSwitch"
            :prompt-version="prompt?.prompt_version ?? null"
            :prompt-history="prompt?.prompt_history ?? []"
            @open-media="emit('open-media', $event)"
            @media-version="emit('media-version', $event)"
            @media-hide="emit('media-hide', $event)"
            @use-image="emit('use-image', $event)"
            @regenerate="emit('regenerate', $event)"
          />
        </div>

        <!-- Controls for the reply as a whole, under everything it made -->
        <div v-if="showFoot" class="act-row msg-meta">
          <button
            v-if="showRedoFoot"
            v-tip="REDO_TEXT_TITLE"
            class="iconbtn"
            :class="{ on: !!textBox }"
            :aria-label="REDO_TEXT_TITLE"
            @click="textBox = textBox ? null : { text: '' }"
          >
            <svg class="ic"><use href="#s-textredo" /></svg>
          </button>
          <ReplyControls
            :message="message"
            :streaming="streaming"
            :can-retry="canRetry"
            :can-switch="canSwitch"
            :can-branch="canBranch"
            @stop="emit('stop')"
            @retry="emit('retry')"
            @fork="emit('fork')"
            @branch="id => emit('branch', id)"
            @open-chat="id => emit('open-chat', id)"
          />
          <span v-if="modelsLine || message.cost" class="meta-info">
            <span v-if="modelsLine" class="model">{{ modelsLine }}</span>
            <template v-if="modelsLine && cost"> · </template>
            <CostChip v-if="cost" :total="cost" :media="message.media" :words="words" />
          </span>
        </div>
        <PromptBox
          v-if="textBox && !displayText"
          v-model="textBox.text"
          class="text-box"
          :placeholder="TEXT_BOX_HINT"
          hint="Writes words for the pictures: the pictures stay"
          submit-label="Change the text"
          empty-label="Write it again"
          @submit="submitTextEdit"
          @cancel="textBox = null"
        />
      </template>
    </div>
    <PromptHistoryDialog
      v-if="history.length > 1"
      :open="historyOpen"
      :wordings="history"
      :shown="message.text_shown"
      :can-switch="canSwitch"
      @pick="pickWording"
      @close="historyOpen = false"
    />
    <RequestDialog
      v-if="modelRequest"
      :request="modelRequest.request"
      :response="modelRequest.response"
      :error="modelRequest.error"
      @close="modelRequest = null"
    />
  </div>
</template>

<style scoped src="./ChatMessage.css"></style>
