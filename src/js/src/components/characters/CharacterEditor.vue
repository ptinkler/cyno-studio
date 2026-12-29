<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, computed, watch, nextTick, inject } from 'vue'
import { composerSettingsKey, showToastKey, noToast } from '../../injection'
import BaseDialog from '../BaseDialog.vue'
import type { Character } from '../../composables/charactersApi'
import type { CharacterSeed } from '../../composables/useChatCharacters'
import { makeLook, promoteCharacter } from '../../composables/charactersApi'
import { editorLook, newKey, saveCharacter } from '../../composables/characterEditor'
import type { EditorImage, EditorLook } from '../../composables/characterEditor'
import { confirmDeleteCharacter } from '../../composables/useCharacters'
import { confirmDialog } from '../../composables/useDialog'
import LookList from './LookList.vue'
import LookPictures from './LookPictures.vue'
import NewLook from './NewLook.vue'
import { describeCharacter } from '../../composables/chatToolsApi'
import { useModelName } from '../../composables/useModelName'
import { shrinkPicture } from '../../utils/shrinkPicture'
import { messageOf } from '../../utils/errors'
import { creditsToUsd, fmtCost } from '../../utils/format'

const props = withDefaults(
  defineProps<{
    open?: boolean | undefined
    /** Edit this one; null = create. */
    character?: Character | null | undefined
    /** Create as ad hoc in this chat. */
    conversationId?: string | null | undefined
    /** Images to start a new character with. */
    seed?: readonly CharacterSeed[] | undefined
    /** The chat whose story Describe reads (none: it writes from the pictures alone). */
    story?: string | null | undefined
  }>(),
  { open: false, character: null, conversationId: null, seed: () => [], story: null },
)
const emit = defineEmits<{ close: []; saved: [character: Character]; deleted: [id: number] }>()

const showToast = inject(showToastKey, noToast)

const name = ref('')
const description = ref('')
const looks = ref<EditorLook[]>([])
const chosen = ref('') // the ticked look's key
const look = computed(() => looks.value.find(k => k.key === chosen.value))
const images = computed<EditorImage[]>({
  get: () => look.value?.images ?? [],
  set: list => {
    if (look.value) look.value.images = list
  },
})
// The character as last saved: null until a new one is
const stored = ref<Character | null>(null)
const saving = ref(false)
const newLookOpen = ref(false)
const making = ref(false)
const nameInput = ref<HTMLInputElement | null>(null)

// Describe: the chat model writes the description from the story and the pictures; the user changes or keeps it
const composer = inject(composerSettingsKey, null)
const describeModel = computed(() => composer?.selected.text ?? '')
const describing = ref(false)
const modelName = useModelName()
// It needs something to go on: the character's pictures, or the chat's story. With neither it would only invent.
const story = computed(() => props.story ?? props.conversationId ?? null)
const canDescribe = computed(() => images.value.length > 0 || !!story.value)
const describeTip = computed(() => {
  if (!canDescribe.value) return 'Add a picture first: there is nothing yet to describe them from'
  const from = images.value.length ? (story.value ? 'the pictures and the chat' : 'the pictures') : 'the chat'
  return `Writes their lasting looks from ${from}, with ${modelName(describeModel.value)}`
})
function pictureOf(img: EditorImage): Promise<string> {
  if (img.kind === 'file') return shrinkPicture(img.file)
  return shrinkPicture(img.preview)
}
async function describe(): Promise<void> {
  if (!describeModel.value || describing.value || !canDescribe.value) return
  describing.value = true
  try {
    const pictures = await Promise.all(images.value.map(pictureOf))
    const reply = await describeCharacter({
      model: describeModel.value,
      name: name.value.trim(),
      conversation_id: story.value,
      pictures,
    })
    description.value = reply.description
  } catch (e) {
    showToast(`Describe failed: ${messageOf(e)}`, 'error')
  } finally {
    describing.value = false
  }
}

const isNew = computed(() => !stored.value)
const suggestedLook = computed(() => `Look ${String(looks.value.length + 1)}`)

function showLooks(saved: Character): void {
  stored.value = saved
  looks.value = saved.looks.map(k => editorLook(saved, k))
  chosen.value = saved.look_id
}

// The form starts from the character being edited, or empty with any seed pictures for a new one
function loadForm(): void {
  name.value = props.character?.name ?? ''
  description.value = props.character?.description ?? ''
  if (props.character) {
    showLooks(props.character)
    return
  }
  stored.value = null
  const first: EditorLook = {
    key: newKey(),
    id: null,
    name: 'Look 1',
    images: props.seed.map(seed => ({ ...seed, key: newKey() })),
  }
  looks.value = [first]
  chosen.value = first.key
}

watch(
  () => props.open,
  open => {
    if (!open) return
    loadForm()
    void nextTick(() => nameInput.value?.focus())
  },
)

async function removeLook(key: string): Promise<void> {
  const gone = looks.value.find(k => k.key === key)
  if (!gone) return
  const confirmed =
    !gone.images.length ||
    (await confirmDialog({
      title: `Delete “${gone.name}”?`,
      message: 'Its pictures go when you save the character.',
      confirmLabel: 'Delete',
      danger: true,
    }))
  if (!confirmed) return
  looks.value = looks.value.filter(k => k.key !== key)
  if (chosen.value === key) chosen.value = looks.value[0]?.key ?? ''
}

// Filled with pictures like the first one
function addLook(): void {
  const added: EditorLook = { key: newKey(), id: null, name: suggestedLook.value, images: [] }
  looks.value.push(added)
  chosen.value = added.key
}

/** Save the form; null (after telling the user) when it can't be. */
async function persist(): Promise<Character | null> {
  if (!name.value.trim()) {
    showToast('Give the character a name', 'error')
    return null
  }
  saving.value = true
  try {
    const form = { name: name.value, description: description.value, looks: looks.value, chosen: chosen.value }
    const saved = await saveCharacter(stored.value, form, props.conversationId)
    showLooks(saved)
    emit('saved', saved)
    return saved
  } catch (e) {
    showToast(`Save failed: ${messageOf(e)}`, 'error')
    return null
  } finally {
    saving.value = false
  }
}

async function save(): Promise<void> {
  if (await persist()) emit('close')
}

// A look just made joins the form, ticked; anything edited meanwhile stays
function addMade(saved: Character): void {
  const had = new Set(looks.value.map(k => k.id))
  stored.value = saved
  looks.value.push(...saved.looks.filter(k => !had.has(k.id)).map(k => editorLook(saved, k)))
  chosen.value = saved.look_id
}

const costOf = (made: { cost: number | null; credits: number | null }): number | null =>
  made.cost ?? (made.credits == null ? null : creditsToUsd(made.credits))

// The image model works from the saved pictures, so what is in the form is saved first
async function make(wanted: { model: string; name: string; change: string; clothing: string | null }): Promise<void> {
  making.value = true
  try {
    const saved = await persist()
    if (!saved) return
    const made = await makeLook(saved.id, wanted)
    if (stored.value?.id === saved.id) addMade(made.character)
    emit('saved', made.character)
    newLookOpen.value = false
    const cost = costOf(made)
    showToast(`${wanted.name} made${cost == null ? '' : ` for ${fmtCost(cost)}`}`, 'success')
  } catch (e) {
    showToast(`Couldn't make the look: ${messageOf(e)}`, 'error')
  } finally {
    making.value = false
  }
}

async function promote(): Promise<void> {
  if (!stored.value) return
  try {
    const saved = await promoteCharacter(stored.value.id)
    stored.value = saved
    emit('saved', saved)
    showToast(`${saved.name} saved — attach it to any chat or generation`, 'success')
  } catch (e) {
    showToast(`Couldn't save: ${messageOf(e)}`, 'error')
  }
}

async function remove(): Promise<void> {
  const gone = stored.value
  if (!gone || !(await confirmDeleteCharacter(gone, showToast))) return
  emit('deleted', gone.id)
  emit('close')
}
</script>

<template>
  <BaseDialog
    :open="open"
    :title="stored ? stored.name : 'New character'"
    label="Character"
    width="62rem"
    @close="emit('close')"
  >
    <template #head>
      <span v-if="stored?.adhoc || (isNew && conversationId)" v-tip="'Only in this chat until saved'" class="tag"
        >this chat only</span
      >
    </template>
    <p class="sub">
      In Auto the chat model reads the description and picks from the ticked look's images. In Image mode, @ sends a
      look as one picture: the grid of its images, the first one leading.
    </p>

    <div class="cols">
      <div class="col">
        <label for="char-name">Name</label>
        <input id="char-name" ref="nameInput" v-model="name" maxlength="100" placeholder="e.g. Linh" />
        <div class="fhead">
          <label for="char-desc">Description</label>
          <button
            v-if="describeModel"
            v-tip="describeTip"
            class="btn btn-secondary btn-sm"
            type="button"
            :disabled="describing || !canDescribe"
            @click="describe"
          >
            <svg class="ic sm"><use href="#s-spark" /></svg>{{ describing ? 'Describing…' : 'Describe' }}
          </button>
        </div>
        <textarea
          id="char-desc"
          v-model="description"
          maxlength="4000"
          placeholder="Appearance and anything that should stay the same: age, hair, build, clothing, style…"
        ></textarea>

        <template v-if="look && looks.length > 1">
          <label for="char-look">Look</label>
          <input id="char-look" v-model="look.name" maxlength="100" />
        </template>
        <LookPictures v-model="images" :covered="newLookOpen" />
      </div>
      <div class="col">
        <label>Looks</label>
        <LookList :looks="looks" :chosen="chosen" @choose="chosen = $event" @add="addLook" @remove="removeLook" />
        <button v-if="images.length" type="button" class="btn btn-secondary btn-sm make" @click="newLookOpen = true">
          Make a look with a model…
        </button>
      </div>
    </div>

    <NewLook
      :open="newLookOpen"
      :suggested="suggestedLook"
      :has-pictures="images.length > 0"
      :making="making"
      @close="newLookOpen = false"
      @make="make"
    />

    <template #actions>
      <button v-if="stored" class="btn btn-danger" @click="remove">Delete</button>
      <button v-if="stored?.adhoc" v-tip="'Save for every chat'" class="btn btn-secondary" @click="promote">
        <svg class="ic"><use href="#s-bookmark" /></svg> Save to characters
      </button>
      <span class="spacer"></span>
      <button class="btn btn-secondary" @click="emit('close')">Cancel</button>
      <button class="btn btn-primary" :disabled="saving || making || !name.trim()" @click="save">
        {{ saving ? 'Saving…' : isNew ? 'Create' : 'Save' }}
      </button>
    </template>
  </BaseDialog>
</template>

<style scoped>
/* A field's name, with a small action for it on the right (Describe) */
.fhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.tag {
  font-size: 0.8rem;
  padding: 1px 0.4667rem;
  border-radius: var(--r-sm);
  background: var(--spanel2);
  color: var(--swarn);
}

.sub {
  font-size: 0.8rem;
  color: var(--smuted);
  margin-bottom: 0.5333rem;
  line-height: 1.45;
}

label {
  margin-top: 0.2667rem;
}

input,
textarea {
  width: 100%;
}

textarea {
  min-height: 7.3333rem;
}

/* What the character is on the left, the looks on the right */
.cols {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 1.3333rem;
}
.col {
  display: flex;
  flex-direction: column;
  gap: 0.6667rem;
  min-width: 0;
}
.make {
  align-self: flex-start;
}
@media (max-width: 900px) {
  .cols {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
