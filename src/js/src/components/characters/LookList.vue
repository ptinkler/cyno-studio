<script setup lang="ts">
import { vTip } from '../../directives/tip'
import type { EditorLook } from '../../composables/characterEditor'

// A character's looks as tiles, each the grid of its pictures; the ticked one is shown beside them and is used
// unless another is picked in a prompt.
defineProps<{ looks: readonly EditorLook[]; chosen: string }>()
defineEmits<{ choose: [key: string]; add: []; remove: [key: string] }>()

const TWO_WIDE = 4 // up to this many pictures are two to a row, as in the grid that is sent
const columns = (look: EditorLook): number =>
  look.images.length <= 1 ? 1 : look.images.length <= TWO_WIDE ? 2 : TWO_WIDE - 1
</script>

<template>
  <div class="looks">
    <button type="button" class="tile add" @click="$emit('add')">
      <span class="pic"
        ><svg class="ic lg"><use href="#s-plus" /></svg>New look</span
      >
    </button>
    <div v-for="look in looks" :key="look.key" class="tile" :class="{ on: look.key === chosen }">
      <button
        type="button"
        class="choose"
        :aria-label="look.name"
        :aria-pressed="look.key === chosen"
        @click="$emit('choose', look.key)"
      >
        <span class="pic" :style="{ '--columns': columns(look) }">
          <img v-for="img in look.images" :key="img.key" :src="img.preview" alt="" />
          <svg v-if="!look.images.length" class="ic lg"><use href="#s-user" /></svg>
          <span v-if="look.key === chosen" class="tick"
            ><svg class="ic sm"><use href="#s-check" /></svg
          ></span>
        </span>
        <span class="name">{{ look.name }}</span>
      </button>
      <button
        v-if="looks.length > 1"
        v-tip="'Delete look'"
        type="button"
        class="xbtn onpic gone"
        :aria-label="`Delete ${look.name}`"
        @click="$emit('remove', look.key)"
      >
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
    </div>
  </div>
</template>

<style scoped>
.looks {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(8rem, 1fr));
  gap: 0.6667rem;
  align-content: start;
}
.tile {
  position: relative;
  min-width: 0;
  padding: 0;
  border: none;
  background: none;
  color: var(--smuted);
}
.choose {
  display: block;
  width: 100%;
  padding: 0;
  border: none;
  background: none;
  color: var(--sfg);
}
.pic {
  position: relative;
  display: grid;
  grid-template-columns: repeat(var(--columns, 1), minmax(0, 1fr));
  gap: 2px;
  aspect-ratio: 1;
  overflow: hidden;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
}
.pic > .ic {
  place-self: center;
  color: var(--sfaint);
}
.pic img {
  width: 100%;
  height: 100%;
  min-height: 0;
  object-fit: cover;
}
/* A stretched button centres what is in it: kept level with the other tiles */
.add {
  align-self: start;
}
.add .pic {
  align-content: center;
  justify-items: center;
  gap: 0.4rem;
}
.add:hover {
  color: var(--sfg);
}
.tile:hover .pic {
  border-color: var(--sfaint);
}
.tile.on .pic {
  border-color: var(--saccent);
}
.tick {
  position: absolute;
  right: 0.4rem;
  bottom: 0.4rem;
  display: grid;
  place-items: center;
  width: 1.4667rem;
  height: 1.4667rem;
  border-radius: 50%;
  background: var(--saccent-fill);
  color: #fff;
}
.name {
  display: block;
  margin-top: 0.2667rem;
  font-size: 0.8rem;
  text-align: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.gone {
  position: absolute;
  top: 0.4rem;
  right: 0.4rem;
}
</style>
