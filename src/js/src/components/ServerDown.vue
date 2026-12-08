<script setup lang="ts">
import { serverDown } from '../api/serverReachable'
</script>

<template>
  <div v-if="serverDown" class="server-down" role="alert">
    <h3>Server is starting or unreachable</h3>
    <p>Retrying every few seconds. The studio loads as soon as it answers.</p>
  </div>
</template>

<style scoped>
.server-down {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  background: var(--sbg2);
  color: var(--sfg);
  text-align: center;
  padding: 1rem;
}

.server-down h3 {
  font-size: 1rem;
  font-weight: 600;
}

.server-down p {
  color: var(--smuted);
  font-size: 0.8333rem;
}
</style>
