<template>
  <div class="layer-panel" :class="{ collapsed: !expanded, kiosk }">
    <button
      type="button"
      class="panel-header"
      :aria-expanded="expanded"
      aria-controls="layer-panel-body"
      @click="expanded = !expanded"
    >
      <span class="panel-title">
        <font-awesome-icon icon="layer-group" />
        Layers
        <span class="panel-count" aria-hidden="true">{{ shownCount }}/{{ items.length }}</span>
        <span class="visually-hidden">, {{ shownCount }} of {{ items.length }} shown</span>
      </span>
      <font-awesome-icon class="panel-chevron" :icon="expanded ? 'chevron-up' : 'chevron-down'" />
    </button>

    <transition-expand>
      <div v-show="expanded" id="layer-panel-body" class="panel-body">
        <div class="panel-tools">
          <div class="panel-actions" role="group" aria-label="Show or hide all images">
            <button type="button" class="panel-action" v-tip="'The starting set of images'" @click="$emit('preset', 'default')">Reset</button>
            <button type="button" class="panel-action" @click="$emit('preset', 'all')">All</button>
            <button type="button" class="panel-action" @click="$emit('preset', 'none')">None</button>
          </div>
        </div>

        <!-- Top of the stack first, like a layer list in an image editor:
             the smallest, sharpest images sit on top of the wide ones. -->
        <ol class="layer-list" aria-label="Image layers, top of the stack first" @wheel="onListWheel">
          <li
            v-for="item in items"
            :key="item.key"
            :class="['layer-row', { selected: selectedKey === item.key, off: opacityOf(item.key) === 0 }]"
          >
            <div class="layer-thumb-wrap">
            <!-- Mouse/touch convenience; the name button is the keyboard and
                 screen-reader target (thumbnails are hidden on phones). -->
            <div class="layer-thumb-btn" aria-hidden="true" @click="$emit('select', item.place)">
              <img
                :key="item.thumb"
                class="layer-thumb"
                :src="item.thumb"
                alt=""
                crossorigin="anonymous"
                loading="lazy"
                @load="onThumbLoad($event)"
                @error="onThumbError(item.place, $event)"
              />
              <span
                v-if="item.badge"
                class="type-badge"
                :style="{ color: item.badge.color, borderColor: item.badge.color }"
                aria-hidden="true"
              >
                <font-awesome-icon :icon="item.badge.icon" />
              </span>
            </div>
            <!-- Alternate rendering of this layer (src/variants.ts), swapped
                 in place. Sits on the thumbnail; on phones, where thumbnails
                 are hidden, the copy at the end of the slider row shows
                 instead (only one is ever displayed). -->
            <button
              v-if="item.variant"
              type="button"
              :class="['variant-toggle', 'on-thumb', { on: item.variant.on }]"
              :aria-pressed="item.variant.on"
              :aria-label="`${item.variant.label}: ${item.name}`"
              v-tip="item.variant.label"
              @click="$emit('variant', item.key)"
            >
              <font-awesome-icon icon="circle-half-stroke" />
            </button>
            </div>
            <div class="layer-main">
              <button
                type="button"
                class="layer-name"
                :title="item.name"
                :aria-label="item.badge ? `Go to ${item.name} (${item.badge.label})` : `Go to ${item.name}`"
                :aria-current="selectedKey === item.key ? 'true' : undefined"
                @click="$emit('select', item.place)"
              >{{ item.name }}</button>
              <div class="layer-controls">
                <button
                  type="button"
                  class="layer-icon-btn"
                  :aria-pressed="opacityOf(item.key) > 0"
                  :aria-label="`Show ${item.name}`"
                  @click="$emit('toggle', item.key)"
                >
                  <font-awesome-icon :icon="opacityOf(item.key) > 0 ? 'eye' : 'eye-slash'" />
                </button>
                <input
                  class="layer-range"
                  type="range"
                  min="0"
                  max="100"
                  step="1"
                  :value="opacityOf(item.key)"
                  :aria-label="`${item.name} opacity`"
                  :aria-valuetext="`${opacityOf(item.key)} percent`"
                  @input="onRange(item.key, $event)"
                />
                <span class="layer-pct" aria-hidden="true">{{ opacityOf(item.key) }}%</span>
                <button
                  v-if="item.variant"
                  type="button"
                  :class="['variant-toggle', 'in-row', { on: item.variant.on }]"
                  :aria-pressed="item.variant.on"
                  :aria-label="`${item.variant.label}: ${item.name}`"
                  @click="$emit('variant', item.key)"
                >
                  <font-awesome-icon icon="circle-half-stroke" />
                </button>
                <button
                  type="button"
                  class="layer-icon-btn layer-solo"
                  :aria-label="`Show only ${item.name}`"
                  v-tip="'Show only this image'"
                  @click="$emit('solo', item.key)"
                >
                  <font-awesome-icon icon="bullseye" />
                </button>
              </div>
            </div>
          </li>
        </ol>
      </div>
    </transition-expand>
  </div>
</template>

<script lang="ts">
import { defineComponent, markRaw, PropType } from "vue";
import { Place } from "@wwtelescope/engine";
import { TYPE_META, typeForName, LayerTypeMeta } from "./layerTypes";
import { croppedTileUrl } from "./thumb-crop";
import { placeKey } from "./placeKey";

interface LayerVariantState {
  label: string;
  on: boolean;
  place: Place;
}

interface LayerItem {
  place: Place;
  key: string;
  name: string;
  badge: LayerTypeMeta | null;
  thumb: string;
  variant: LayerVariantState | null;
}

// The imageset's level-0 base tile is a sharp full-frame image; its
// ThumbnailUrl is a blurry 96×45. Fall back to the thumbnail on error.
function thumbUrlFor(place: Place): string {
  const iset = place.get_studyImageset() ?? place.get_backgroundImageset();
  const tpl = iset?.get_url() ?? "";
  if (tpl.includes("{1}")) {
    return tpl.replace(/\{1\}|\{2\}|\{3\}/g, "0");
  }
  return iset?.get_thumbnailUrl() || place.get_thumbnailUrl() || "";
}

export default defineComponent({
  name: "LayerPanel",

  props: {
    // Top of the stack first.
    places: { type: Array as PropType<Place[]>, default: () => [] as Place[] },
    // Percent, 0–100, keyed by placeKey.
    opacities: { type: Object as PropType<Record<string, number>>, required: true },
    selectedKey: { type: String, default: "" },
    // Alternate renderings by layer key; the thumbnail shows whichever is on.
    variants: { type: Object as PropType<Record<string, LayerVariantState>>, default: () => ({}) },
    kiosk: { type: Boolean, default: false },
    startOpen: { type: Boolean, default: true },
  },

  emits: ["select", "opacity", "toggle", "solo", "preset", "variant"],

  data() {
    return { expanded: this.startOpen };
  },

  computed: {
    items(): LayerItem[] {
      return markRaw(this.places.map((place) => {
        const name = place.get_name();
        const t = typeForName(name);
        const key = placeKey(place);
        const variant = this.variants[key] ?? null;
        return {
          place,
          key,
          name,
          badge: t ? TYPE_META[t] : null,
          thumb: thumbUrlFor(variant?.on ? variant.place : place),
          variant,
        };
      }));
    },
    shownCount(): number {
      return this.items.filter((it) => this.opacityOf(it.key) > 0).length;
    },
  },

  methods: {
    opacityOf(key: string): number {
      return this.opacities[key] ?? 0;
    },
    onRange(key: string, ev: Event): void {
      this.$emit("opacity", key, Number((ev.target as HTMLInputElement).value));
    },
    // Kiosk strip: let a mouse wheel scroll it sideways.
    onListWheel(ev: WheelEvent): void {
      if (!this.kiosk) { return; }
      if (Math.abs(ev.deltaY) <= Math.abs(ev.deltaX)) { return; }
      (ev.currentTarget as HTMLElement).scrollLeft += ev.deltaY;
      ev.preventDefault();
    },
    onThumbError(place: Place, ev: Event): void {
      const img = ev.target as HTMLImageElement;
      if (img.dataset.fallback) { return; }
      img.dataset.fallback = "1";
      img.removeAttribute("crossorigin");
      const iset = place.get_studyImageset() ?? place.get_backgroundImageset();
      img.src = iset?.get_thumbnailUrl() || place.get_thumbnailUrl() || "";
    },
    // Swap in a content-cropped copy so letterboxed tiles fill the square.
    onThumbLoad(ev: Event): void {
      const img = ev.target as HTMLImageElement;
      if (img.dataset.cropped || img.dataset.fallback) { return; }
      croppedTileUrl(img.src).then((dataUrl) => {
        if (img.dataset.fallback) { return; }
        img.dataset.cropped = "1";
        if (dataUrl) { img.src = dataUrl; }
      });
    },
  },
});
</script>

<style scoped lang="less">
/* No backdrop-filter: it is recomputed every frame over the live canvas. */
.layer-panel {
  pointer-events: auto;
  width: 17rem;
  max-width: 46vw;
  background-color: rgba(4, 6, 24, 0.9);
  border: 1px solid var(--accent-color);
  border-radius: 10px;
  box-shadow: 0 0 12px rgba(0, 0, 0, 0.6);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 2rem);
  max-height: calc(100dvh - 2rem);
}

.panel-header {
  background: none;
  border: none;
  font: inherit;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.5rem 0.75rem;
  cursor: pointer;
  color: var(--accent-color);
  font-weight: bold;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);

  &:focus-visible {
    outline: 2px solid var(--accent-color2);
    outline-offset: -2px;
  }
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.95rem;
}

.panel-count {
  color: var(--accent-color2);
  background: rgba(255, 158, 189, 0.12);
  border-radius: 999px;
  padding: 0 0.45rem;
  font-size: 0.75rem;
  line-height: 1.4;
  font-variant-numeric: tabular-nums;
}

.panel-chevron {
  color: var(--accent-color2);
}

.panel-body {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-height: 0;
  overflow: hidden;
}

.panel-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.35rem;
  padding: 0.4rem;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}

.panel-actions {
  display: flex;
  gap: 0.25rem;
}

.panel-action {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.2rem 0.45rem;
  font: inherit;
  font-size: 0.72rem;
  line-height: 1;
  color: #cdd3e0;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 999px;
  cursor: pointer;

  &:hover {
    color: #fff;
    border-color: var(--accent-color2);
  }

  &:focus-visible {
    outline: 2px solid var(--accent-color2);
    outline-offset: 1px;
  }
}

.layer-list {
  list-style: none;
  margin: 0;
  padding: 0.4rem;
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 0.35rem;

  &::-webkit-scrollbar {
    width: 6px;
  }
  &::-webkit-scrollbar-thumb {
    background-color: rgba(255, 255, 255, 0.25);
    border-radius: 3px;
  }
}

.layer-row {
  flex: 0 0 auto;
  display: flex;
  gap: 0.45rem;
  align-items: stretch;
  padding: 0.25rem;
  border: 1px solid rgba(133, 133, 134, 0.35);
  border-radius: 6px;
  transition: border-color 150ms ease;

  &.selected {
    border-color: var(--accent-color);
    box-shadow: 0 0 6px var(--accent-color);
  }

  &.off .layer-thumb {
    opacity: 0.4;
  }
  &.off .layer-name {
    color: rgba(255, 255, 255, 0.7);
  }
}

.layer-thumb-btn {
  position: relative;
  flex: 0 0 3.4rem;
  width: 3.4rem;
  height: 3.4rem;
  padding: 0;
  border: none;
  border-radius: 4px;
  overflow: hidden;
  background: #000;
  cursor: pointer;

  &:hover {
    box-shadow: 0 0 0 2px var(--accent-color2);
  }
}

.layer-thumb {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: opacity 150ms ease;
}

.layer-thumb-wrap {
  position: relative;
  flex: 0 0 auto;
  display: flex;
}

// On the thumbnail's lower-right corner, opposite the type badge.
.variant-toggle {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.35rem;
  height: 1.35rem;
  padding: 0;
  font-size: 0.75rem;
  color: #fff;
  background: rgba(4, 6, 24, 0.85);
  border: 1px solid rgba(255, 255, 255, 0.55);
  border-radius: 50%;
  cursor: pointer;

  &:hover {
    border-color: var(--accent-color2);
  }
  &:focus-visible {
    outline: 2px solid var(--accent-color);
    outline-offset: 1px;
  }
  &.on {
    color: #05070f;
    background: var(--accent-color2);
    border-color: var(--accent-color2);
  }
  &.on-thumb {
    position: absolute;
    right: 0.15rem;
    bottom: 0.15rem;
  }
  &.in-row {
    display: none;
  }
}

.type-badge {
  position: absolute;
  top: 0.15rem;
  left: 0.15rem;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.1rem;
  height: 1.1rem;
  font-size: 0.55rem;
  border: 1px solid currentColor;
  border-radius: 50%;
  background: rgba(4, 6, 24, 0.85);
  pointer-events: none;
}

.layer-main {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.15rem;
}

.layer-name {
  display: block;
  width: 100%;
  padding: 0.05rem 0.1rem;
  font: inherit;
  font-size: 0.76rem;
  line-height: 1.2;
  text-align: left;
  color: #fff;
  background: none;
  border: none;
  border-radius: 3px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: pointer;
  user-select: none;

  &:hover {
    color: var(--accent-color2);
  }

  &:focus-visible {
    outline: 2px solid var(--accent-color2);
    outline-offset: 0;
  }
}

.layer-controls {
  display: flex;
  align-items: center;
  gap: 0.3rem;
}

.layer-icon-btn {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.6rem;
  height: 1.6rem;
  padding: 0;
  font-size: 0.72rem;
  color: var(--accent-color2);
  background: none;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 50%;
  cursor: pointer;

  &:hover {
    color: #fff;
    border-color: var(--accent-color2);
  }

  &:focus-visible {
    outline: 2px solid var(--accent-color2);
    outline-offset: 1px;
  }

  &[aria-pressed="false"] {
    color: rgba(255, 255, 255, 0.6);
  }
}

.layer-range {
  flex: 1 1 auto;
  min-width: 3rem;
  margin: 0;
  accent-color: var(--accent-color);
  cursor: pointer;
}

.layer-pct {
  flex: 0 0 2.2rem;
  text-align: right;
  font-size: 0.7rem;
  color: rgba(255, 255, 255, 0.8);
  font-variant-numeric: tabular-nums;
}

/* ── Kiosk: a full-width strip of layer cards along the top ─────────────── */
.layer-panel.kiosk {
  width: 100%;
  max-width: none;
  max-height: none;
  border-top: none;
  border-left: none;
  border-right: none;
  border-radius: 0 0 12px 12px;

  .panel-header {
    min-height: 3rem;
  }

  .layer-list {
    flex-direction: row;
    align-items: stretch;
    overflow-x: auto;
    overflow-y: hidden;
    -webkit-overflow-scrolling: touch;

    &::-webkit-scrollbar {
      width: auto;
      height: 6px;
    }
  }

  .layer-row {
    flex: 0 0 12rem;
    flex-direction: column;
  }

  .layer-thumb-btn {
    flex: none;
    width: 100%;
    height: 5.5rem;
  }

  .layer-name {
    font-size: 0.85rem;
  }

  .layer-icon-btn {
    width: 2.2rem;
    height: 2.2rem;
    font-size: 0.9rem;
  }

  .panel-action {
    font-size: 0.85rem;
    padding: 0.35rem 0.65rem;
  }
}

/* Phones and short landscape screens: a compact rail without thumbnails,
   percentages or the solo button (Solo is one tap away via None + eye). */
.compact() {
  .layer-panel:not(.kiosk) {
    .layer-thumb-btn,
    .layer-pct,
    .layer-solo {
      display: none;
    }
    // No thumbnail to sit on: the toggle moves to the end of the slider row
    // (where % and Solo sit on desktop), so every row's name lines up.
    .layer-thumb-wrap {
      display: none;
    }
    .variant-toggle.in-row {
      display: flex;
    }
    .layer-name {
      font-size: 0.74rem;
    }
    .panel-tools {
      padding: 0.3rem;
      gap: 0.25rem;
    }
    .panel-actions {
      flex-wrap: wrap;
    }
    .layer-row {
      padding: 0.2rem 0.3rem;
    }
  }
}

@media (max-width: 600px) {
  .layer-panel {
    width: 11rem;
    max-height: 46vh;
    // Set by the viewer from what the bottom panels leave free.
    max-height: var(--panel-max-h, 46dvh);
  }
  .panel-header {
    padding: 0.45rem 0.55rem;
  }
  .panel-title {
    font-size: 0.9rem;
  }
  .compact();
}

@media (max-height: 500px) and (orientation: landscape) {
  .layer-panel {
    width: 12rem;
    max-height: calc(100dvh - 1rem);
  }
  .compact();
}
</style>
