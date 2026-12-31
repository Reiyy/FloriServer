<template>
  <div
    class="asset-thumb"
    :class="{ 'is-round': round, 'is-fluid': fluid, 'is-dark': tone === 'dark', 'has-image': showImage }"
    :style="boxStyle"
  >
    <img
      v-if="showImage"
      :src="src!"
      :alt="alt"
      loading="lazy"
      decoding="async"
      :style="{ objectFit: fit }"
      @error="failed = true"
    />
    <span v-else class="asset-thumb-fallback">{{ fallbackLabel }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    src?: string | null
    alt?: string
    fallback?: string
    width?: number
    height?: number
    fit?: 'contain' | 'cover'
    round?: boolean
    fluid?: boolean
    aspectRatio?: string
    tone?: 'light' | 'dark'
  }>(),
  {
    src: null,
    alt: '',
    fallback: '?',
    width: 44,
    height: 44,
    fit: 'contain',
    round: false,
    fluid: false,
    aspectRatio: '16 / 10',
    tone: 'light',
  },
)

const failed = ref(false)
watch(
  () => props.src,
  () => {
    failed.value = false
  },
)

const showImage = computed(() => Boolean(props.src) && !failed.value)
const fallbackLabel = computed(() => {
  const clean = (props.fallback || props.alt || '?').trim()
  return clean ? clean.slice(0, 2).toUpperCase() : '?'
})
const boxStyle = computed(() =>
  props.fluid
    ? { width: '100%', aspectRatio: props.aspectRatio }
    : { width: `${props.width}px`, height: `${props.height}px` },
)
</script>

<style scoped>
.asset-thumb {
  box-sizing: border-box;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--rotaeno-border);
  background: #ffffff;
  user-select: none;
}

.asset-thumb.is-dark {
  border-color: #7da9cf;
  background: #2c4a66;
  padding: 3px;
}

.asset-thumb.is-dark .asset-thumb-fallback {
  color: #dbeeff;
}

.asset-thumb.is-fluid {
  border-radius: 0;
  border: none;
}

.asset-thumb.is-round {
  border-radius: 999px;
}

.asset-thumb img {
  width: 100%;
  height: 100%;
  display: block;
}

.asset-thumb-fallback {
  font-size: 12px;
  font-weight: 700;
  color: var(--rotaeno-primary);
  letter-spacing: 0.02em;
}
</style>
