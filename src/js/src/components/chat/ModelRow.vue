<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed } from 'vue'
import ModelBadge from './ModelBadge.vue'
import type { Model, ModelKind } from '../../composables/chatModelsApi'
import { ALL_PROVIDERS, providerOf } from '../../composables/modelTags'
import { badgeKey, dotBadges, modelBadges } from '../../utils/modelBadges'

const props = withDefaults(
  defineProps<{
    /** null with `none`. */
    model?: Model | null | undefined
    none?: boolean | undefined
    kind?: ModelKind | undefined
    selected?: boolean | undefined
    favourite?: boolean | undefined
    showProvider?: boolean | undefined
    /** The list's dot columns (badgeKey order): a model leaves a gap where it lacks one, so columns line up. */
    columns?: readonly string[] | undefined
  }>(),
  { model: null, none: false, kind: 'text', selected: false, favourite: false, showProvider: false, columns: () => [] },
)
const emit = defineEmits<{ pick: []; 'toggle-favourite': [] }>()

// Price on the first line. On the second: what the model is and can do (uncensored, privacy, capabilities) as
// coloured dots in a fixed order, named on hover, so rows compare at a glance; values (length, hidden) as text.
const badges = computed(() => (props.model ? modelBadges(props.model, props.kind) : []))
const price = computed(() => badges.value.find(b => b.cls === 'price') ?? null)
const dots = computed(() => dotBadges(badges.value))
const texts = computed(() => badges.value.filter(b => b.cls === 'duration' || b.cls === 'hidden'))
// One cell per column of the list: this model's dot there, or an empty gap
const cells = computed(() => {
  const byKey = new Map(dots.value.map(b => [badgeKey(b), b]))
  return props.columns.map(key => ({ key, badge: byKey.get(key) ?? null }))
})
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
      <!-- The provider at the left, faint in its colour; what the model can do from the right, under the price -->
      <span v-if="showProvider" v-tip="ALL_PROVIDERS[provider].title" class="row-provider" :class="provider">{{
        ALL_PROVIDERS[provider].label
      }}</span>
      <span class="item-caps">
        <ModelBadge v-for="b in texts" :key="b.t" :badge="b" />
        <span class="item-dots">
          <template v-for="c in cells" :key="c.key">
            <ModelBadge v-if="c.badge" :badge="c.badge" dot />
            <span v-else class="dot-gap" aria-hidden="true"></span>
          </template>
        </span>
      </span>
    </span>
  </div>
</template>

<style scoped>
.picker-item {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 0;
  width: 100%;
  background: none;
  border: none;
  border-radius: 0.5333rem;
  padding: 0.3333rem 0.6667rem;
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
  line-height: 1.35;
}
.item-price {
  flex-shrink: 0;
  color: var(--smuted);
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
}
.item-sub {
  display: flex;
  align-items: baseline;
  gap: 0.6667rem;
  min-width: 0;
  color: var(--sfaint);
  font-size: 0.8rem;
  line-height: 1.3;
}
.item-caps {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 0 0.5333rem;
  min-width: 0;
}
/* Values as short plain words; the dots after them */
.item-dots {
  display: inline-flex;
  align-items: center;
  gap: 0.3333rem;
}
.dot-gap {
  width: 0.5333rem;
  height: 0.5333rem;
}
.item-caps :deep(.item-badge) {
  padding: 0;
  background: none;
  font-size: 0.7667rem;
  font-weight: 500;
  white-space: nowrap;
}

.row-provider {
  --p: var(--smuted);
  flex-shrink: 0;
  color: color-mix(in srgb, var(--p) 80%, transparent);
  font-size: 0.7333rem;
}
.row-provider.pollo {
  --p: var(--p-pollo);
}
.row-provider.venice {
  --p: var(--p-venice);
}
.row-provider.openrouter {
  --p: var(--p-openrouter);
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
