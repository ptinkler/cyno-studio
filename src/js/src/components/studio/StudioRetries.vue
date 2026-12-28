<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchSettings, setAllowRetries } from '../../composables/chatSettingsApi'
import { useToast } from '../../composables/useToast'

// Whether the chat model may look at a picture it made and try once more (off unless switched on)
const allowed = ref<boolean | null>(null) // null: not read yet
const { showToast } = useToast()

onMounted(async () => {
  try {
    allowed.value = (await fetchSettings()).allow_retries
  } catch {
    showToast("Couldn't read the retry setting", 'error')
  }
})

async function set(value: boolean): Promise<void> {
  const before = allowed.value
  allowed.value = value
  try {
    await setAllowRetries(value)
  } catch {
    allowed.value = before
    showToast("Couldn't save the retry setting", 'error')
  }
}
</script>

<template>
  <section class="scard">
    <div class="ctitle">Pictures in Auto</div>
    <div class="crow">
      <div class="clabel">
        <div>Allow retries</div>
        <p class="hint">
          The chat model looks at each picture it makes and can try once more if something is wrong. You see both and
          keep one. A retry costs another picture.
        </p>
      </div>
      <div class="seg" role="group" aria-label="Allow retries">
        <button :class="{ on: allowed === false }" :disabled="allowed === null" @click="set(false)">Off</button>
        <button :class="{ on: allowed === true }" :disabled="allowed === null" @click="set(true)">On</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.clabel {
  flex: 1;
  min-width: 0;
}
.hint {
  margin-top: 2px;
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.45;
  max-width: 28rem;
}
</style>
