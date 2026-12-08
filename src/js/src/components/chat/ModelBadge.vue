<script setup lang="ts">
import { vTip } from '../../directives/tip'
import type { Badge } from '../../utils/modelBadges'

withDefaults(
  defineProps<{
    badge: Badge
    dot?: boolean | undefined
    /** Beside the picked model in the closed picker. */
    picked?: boolean | undefined
  }>(),
  { dot: false, picked: false },
)
</script>

<template>
  <span
    v-tip="dot ? undefined : badge.title"
    :class="[dot ? 'dot' : 'item-badge', badge.cls, { picked }]"
    :style="badge.color ? { '--b': badge.color } : undefined"
    :aria-hidden="dot ? 'true' : undefined"
    >{{ dot ? '' : badge.t }}</span
  >
</template>

<style scoped>
.item-badge {
  --b: var(--smuted);
  font-size: 0.7333rem;
  font-weight: 600;
  line-height: 1.5;
  padding: 1px 0.4667rem;
  border-radius: 0.4rem;
  white-space: nowrap;
  color: var(--b);
  background: color-mix(in srgb, var(--b) 16%, transparent);
}
.dot {
  display: inline-block;
  flex-shrink: 0;
  width: 0.5333rem;
  height: 0.5333rem;
  border-radius: 50%;
  background: var(--b, var(--smuted));
}
:is(.item-badge, .dot).uncensored {
  --b: var(--badge-uncensored);
}
:is(.item-badge, .dot).e2ee {
  --b: var(--badge-e2ee);
}
:is(.item-badge, .dot).tee {
  --b: var(--badge-tee);
}
:is(.item-badge, .dot).private {
  --b: var(--badge-private);
}
:is(.item-badge, .dot).anonymized {
  --b: var(--smuted);
}
:is(.item-badge, .dot).characters {
  --b: var(--badge-characters);
}
:is(.item-badge, .dot).context {
  --b: var(--badge-context);
}
:is(.item-badge, .dot).duration {
  --b: var(--badge-duration);
}
:is(.item-badge, .dot).price {
  --b: var(--badge-price);
}
:is(.item-badge, .dot).hidden {
  --b: var(--badge-hidden);
}
.item-badge.picked {
  margin-left: 0.4rem;
  vertical-align: middle;
}
</style>
