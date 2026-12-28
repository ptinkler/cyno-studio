<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchSettings, setCheckPictures } from '../../composables/chatSettingsApi'
import { useToast } from '../../composables/useToast'

// Whether the chat model looks at a picture it made and asks what to do if something is off (off unless switched on)
const allowed = ref<boolean | null>(null) // null: not read yet
const { showToast } = useToast()

onMounted(async () => {
  try {
    allowed.value = (await fetchSettings()).check_pictures
  } catch {
    showToast("Couldn't read the picture check setting", 'error')
  }
})

async function set(value: boolean): Promise<void> {
  const before = allowed.value
  allowed.value = value
  try {
    await setCheckPictures(value)
  } catch {
    allowed.value = before
    showToast("Couldn't save the picture check setting", 'error')
  }
}
</script>

<template>
  <section class="scard">
    <div class="ctitle">Pictures in Auto</div>
    <div class="crow">
      <div class="clabel">
        <div>Check pictures</div>
        <p class="hint">
          The chat model looks at each picture it makes. If something is off it says what, and asks whether to try
          again. Another picture is only made if you say so.
        </p>
      </div>
      <div class="seg" role="group" aria-label="Check pictures">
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
