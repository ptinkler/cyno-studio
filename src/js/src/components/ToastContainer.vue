<script setup lang="ts">
import type { Toast, ToastType } from '../composables/useToast'

defineProps<{ toasts: readonly Toast[] }>()

defineEmits<{ remove: [id: number] }>()

// Each kind of toast's icon (a sprite id)
function getIcon(type: ToastType): string {
  return type === 'success' ? '#s-check' : type === 'error' ? '#s-warn' : '#s-info'
}
</script>

<template>
  <div class="toaster" role="status" aria-live="polite">
    <TransitionGroup name="toast">
      <div
        v-for="toast in toasts"
        :key="toast.id"
        :class="['toast', toast.type]"
        :role="toast.type === 'error' ? 'alert' : undefined"
        @click="$emit('remove', toast.id)"
      >
        <svg class="ic toast-icon"><use :href="getIcon(toast.type)" /></svg>
        <span class="toast-message">{{ toast.message }}</span>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toaster {
  position: fixed;
  top: 0.9333rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: var(--z-toast);
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
  pointer-events: none;
}

.toast {
  background: var(--spanel2);
  border: 1px solid var(--sborder);
  border-left: 3px solid var(--sfaint);
  border-radius: var(--r);
  padding: 0.5333rem 0.9333rem;
  box-shadow: var(--shadow-pop);
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  pointer-events: auto;
  cursor: pointer;
  max-width: min(34.6667rem, calc(100vw - 2.1333rem));
}

.toast.success {
  border-left-color: var(--ssuccess);
}

.toast.error {
  border-left-color: var(--sdanger);
}

.toast-icon {
  font-size: 0.8667rem;
  font-weight: 700;
  color: var(--smuted);
}

.toast.success .toast-icon {
  color: var(--ssuccess);
}

.toast.error .toast-icon {
  color: var(--sdanger);
}

.toast-message {
  font-size: 0.8667rem;
  color: var(--sfg);
}

.toast-enter-active {
  animation: toastIn 0.2s ease;
}

.toast-leave-active {
  animation: toastOut 0.2s ease forwards;
}

@keyframes toastIn {
  from {
    opacity: 0;
    transform: translateY(-8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes toastOut {
  from {
    opacity: 1;
  }
  to {
    opacity: 0;
    transform: translateY(-8px);
  }
}
</style>
