<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed } from 'vue'
import ModelBadge from './ModelBadge.vue'
import type { Model, ModelKind } from '../../composables/chatModelsApi'
import { ALL_PROVIDERS, providerOf } from '../../composables/modelTags'
import { PRIVACY, UNCENSORED, modelBadges } from '../../utils/modelBadges'

const props = withDefaults(
  defineProps<{
    /** null with `none`. */
    model?: Model | null | undefined
    none?: boolean | undefined
    kind?: ModelKind | undefined
    selected?: boolean | undefined
    favourite?: boolean | undefined
    showProvider?: boolean | undefined
  }>(),
  { model: null, none: false, kind: 'text', selected: false, favourite: false, showProvider: false },
)
const emit = defineEmits<{ pick: []; 'toggle-favourite': [] }>()

// Price on the first line; uncensored and privacy as icons (as on the closed box); the rest as pills
const badges = computed(() => (props.model ? modelBadges(props.model, props.kind) : []))
const price = computed(() => badges.value.find(b => b.cls === 'price') ?? null)
const pills = computed(() =>
  badges.value.filter(b => !['price', 'uncensored', 'private', 'anonymized'].includes(b.cls)),
)
const provider = computed(() => providerOf(props.model?.id))
// "Venice: GLM" under Venice reads "GLM"; a maker's name ("Google: Gemma" under OpenRouter) stays
const name = computed(() => {
  const full = props.model?.name ?? ''
  const label = ALL_PROVIDERS[provider.value].label
  return full.startsWith(`${label}: `) ? full.slice(label.length + 2) : full
})
</script>

<template>
  <div
    role="button"
    tabindex="0"
    class="picker-item"
    :class="{ selected }"
    @click="emit('pick')"
    @keydown.enter.prevent="emit('pick')"
  >
    <span class="item-row">
      <span v-tip="none ? undefined : model?.id" class="item-name">{{ none ? 'None' : name }}</span>
      <span v-if="price" v-tip="price.title" class="item-price">{{ price.t }}</span>
      <button
        v-if="!none"
        v-tip="favourite ? 'Remove from favourites' : 'Add to favourites'"
        type="button"
        class="star"
        :class="{ on: favourite }"
        :aria-pressed="favourite"
        @click.stop="emit('toggle-favourite')"
        @keydown.enter.stop
      >
        <svg class="ic sm"><use href="#s-star" /></svg>
      </button>
    </span>
    <span v-if="none" class="item-sub">Disable {{ kind }} generation</span>
    <span v-else class="item-sub">
      <span v-if="showProvider" v-tip="ALL_PROVIDERS[provider].title" class="row-provider" :class="provider">{{
        ALL_PROVIDERS[provider].label
      }}</span>
      <svg v-if="model?.uncensored" v-tip="UNCENSORED.title" class="ic sm mark uncensored">
        <use href="#s-unlock" />
      </svg>
      <svg v-if="model?.privacy" v-tip="PRIVACY[model.privacy].title" class="ic sm mark" :class="model.privacy">
        <use :href="model.privacy === 'private' ? '#s-shieldcheck' : '#s-shield'" />
      </svg>
      <ModelBadge v-for="b in pills" :key="b.t" :badge="b" />
    </span>
  </div>
</template>

<style scoped>
.picker-item {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  background: none;
  border: none;
  border-radius: 0.5333rem;
  padding: 0.4667rem 0.6667rem;
  color: var(--text);
  cursor: pointer;
  text-align: left;
}
.picker-item:hover {
  background: var(--shover);
}
.picker-item.selected {
  background: var(--saccent-soft);
}
.item-row {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
}
/* One line each: the name is cut with … (hover: the model's id), never wrapped */
.item-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.9rem;
}
.item-price {
  flex-shrink: 0;
  color: var(--smuted);
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
}
.item-sub {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.1333rem 0.5333rem;
  min-width: 0;
  color: var(--sfaint);
  font-size: 0.8rem;
}
/* Capabilities as plain words in their colours (pills were too wide to fit) */
.item-sub :deep(.item-badge) {
  padding: 0;
  background: none;
  font-size: 0.7667rem;
  font-weight: 500;
  white-space: nowrap;
}
.row-provider {
  flex-shrink: 0;
  font-weight: 600;
  color: var(--smuted);
}
.row-provider.pollo {
  color: var(--p-pollo);
}
.row-provider.venice {
  color: var(--p-venice);
}
.row-provider.openrouter {
  color: var(--p-openrouter);
}
.mark {
  flex-shrink: 0;
}
.mark.uncensored {
  color: #ff8a6e;
}
.mark.private {
  color: #4fd1a5;
}
.mark.anonymized {
  color: var(--smuted);
}
.star {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  background: none;
  border: none;
  color: var(--text2);
  padding: 2px 0.2667rem;
  border-radius: 0.4rem;
  cursor: pointer;
  opacity: 0.45;
  transition:
    opacity 0.15s,
    color 0.15s;
}
.picker-item:hover .star,
.star:focus-visible {
  opacity: 1;
}
.star:hover {
  color: var(--yellow);
}
.star.on {
  color: var(--yellow);
  opacity: 1;
}
.star.on .ic {
  fill: currentColor;
}
</style>
