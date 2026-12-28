<script setup lang="ts">
import PageBar from './PageBar.vue'
import { vTip } from '../../directives/tip'
import { ref } from 'vue'
import type { ThemeChoice } from '../../composables/useStudioTheme'
import { TEXT_SIZES, useTextSize } from '../../composables/useTextSize'
import StudioAccount from './StudioAccount.vue'
import StudioTitleModel from './StudioTitleModel.vue'
import StudioPictureCheck from './StudioPictureCheck.vue'
import StudioKeys from './StudioKeys.vue'
import StudioUploads from './StudioUploads.vue'
import StudioSigninRequests from './StudioSigninRequests.vue'
import StudioVpnCard from './StudioVpnCard.vue'
import StudioStorageCard from './StudioStorageCard.vue'
import StudioUsersStorageCard from './StudioUsersStorageCard.vue'

withDefaults(defineProps<{ theme?: ThemeChoice | undefined }>(), { theme: 'system' })
defineEmits<{ 'set-theme': [theme: ThemeChoice]; close: []; 'sign-out': []; 'keys-saved': [] }>()

const { textSize, setTextSize } = useTextSize()

// VPN controls are admin-only; StudioAccount reports the signed-in user
const isAdmin = ref(false)
function onUser(user: { is_admin?: boolean } | null): void {
  isAdmin.value = !!user?.is_admin
}

const THEMES: readonly { id: ThemeChoice; label: string }[] = [
  { id: 'system', label: 'System' },
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' },
]
</script>

<template>
  <div class="page">
    <PageBar @back="$emit('close')">
      <template #title>Settings</template>
    </PageBar>
    <div class="pwrap narrow">
      <section class="scard">
        <div class="ctitle">Appearance</div>
        <div class="crow">
          <div class="clabel">Theme</div>
          <div class="seg" role="group" aria-label="Theme">
            <button v-for="t in THEMES" :key="t.id" :class="{ on: theme === t.id }" @click="$emit('set-theme', t.id)">
              {{ t.label }}
            </button>
          </div>
        </div>
        <div class="crow">
          <div class="clabel">Text size</div>
          <div class="seg" role="group" aria-label="Text size">
            <button
              v-for="size in TEXT_SIZES"
              :key="size.id"
              v-tip="`${size.label}: ${size.hint} base text`"
              :class="{ on: textSize === size.id }"
              @click="setTextSize(size.id)"
            >
              {{ size.label }}
            </button>
          </div>
        </div>
      </section>

      <StudioTitleModel />

      <StudioPictureCheck />

      <StudioAccount @user="onUser" @sign-out="$emit('sign-out')" />

      <StudioKeys @saved="$emit('keys-saved')" />

      <StudioUploads />

      <StudioSigninRequests v-if="isAdmin" />

      <StudioVpnCard v-if="isAdmin" />

      <StudioUsersStorageCard v-if="isAdmin" />

      <StudioStorageCard v-if="isAdmin" />
    </div>
  </div>
</template>
