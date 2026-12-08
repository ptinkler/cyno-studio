<script setup lang="ts">
import { provide, ref } from 'vue'
import { showToastKey } from './injection'
import { serverReady } from './api/serverReachable'
import AppDialog from './components/AppDialog.vue'
import LoginModal from './components/LoginModal.vue'
import ServerDown from './components/ServerDown.vue'
import ToastContainer from './components/ToastContainer.vue'
import { useToast } from './composables/useToast'

// Studio is the whole app and owns the viewport (position: fixed). App.vue is
// just the shell: the routed Studio view plus the global login + toasts.
const { toasts, showToast, removeToast } = useToast()
provide(showToastKey, showToast)

// Nothing loads until the server answers: while it is down the page shows why instead of empty screens
const ready = ref(false)
void serverReady.then(() => (ready.value = true))
</script>

<template>
  <ServerDown />
  <router-view v-if="ready" />
  <LoginModal />
  <AppDialog />
  <ToastContainer :toasts="toasts" @remove="removeToast" />
</template>
