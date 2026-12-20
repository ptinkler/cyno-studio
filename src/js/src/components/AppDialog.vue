<script setup lang="ts">
import { ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import BaseDialog from './BaseDialog.vue'
import { dialog, settleDialog } from '../composables/useDialog'

const input = ref<HTMLInputElement | null>(null)
const okBtn = ref<HTMLButtonElement | null>(null)

const cancel = (): void => {
  settleDialog(null)
}
function ok(): void {
  const text = dialog.value.trim()
  settleDialog(dialog.kind === 'prompt' ? (text === '' ? null : text) : true)
}
function onKey(event: KeyboardEvent): void {
  if (dialog.open && event.key === 'Enter' && !(event.target instanceof HTMLTextAreaElement)) {
    event.preventDefault()
    ok()
  }
}
onMounted(() => {
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
})

watch(
  () => dialog.open,
  async open => {
    if (!open) return
    await nextTick()
    const target = dialog.kind === 'prompt' ? input.value : okBtn.value
    target?.focus()
  },
)
</script>

<template>
  <BaseDialog :open="dialog.open" :title="dialog.title" width="26.6667rem" layer="confirm" @close="cancel">
    <p v-if="dialog.message" class="ad-msg">{{ dialog.message }}</p>
    <label v-if="dialog.kind === 'prompt'" class="ad-field">
      <span v-if="dialog.label">{{ dialog.label }}</span>
      <input ref="input" v-model="dialog.value" type="text" />
    </label>
    <label v-if="dialog.checkbox" class="ad-check">
      <input v-model="dialog.checkbox.checked" type="checkbox" />
      <span>{{ dialog.checkbox.label }}</span>
    </label>
    <template #actions>
      <span class="spacer" />
      <button class="btn btn-secondary" @click="cancel">Cancel</button>
      <button ref="okBtn" class="btn" :class="dialog.danger ? 'btn-danger' : 'btn-primary'" @click="ok">
        {{ dialog.confirmLabel }}
      </button>
    </template>
  </BaseDialog>
</template>

<style scoped>
.ad-msg {
  margin: 0;
  font-size: 0.8667rem;
  line-height: 1.5;
  color: var(--smuted);
  white-space: pre-line;
}
.ad-field {
  display: block;
}
.ad-field span {
  display: block;
}
.ad-field input {
  width: 100%;
  margin-top: 0.4rem;
}
.ad-check {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  font-size: 0.8667rem;
  font-weight: 400;
  color: var(--sfg);
  text-transform: none;
  letter-spacing: normal;
  cursor: pointer;
}
</style>
