<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = withDefaults(defineProps<{ as?: 'div' | 'article' | 'section'; eager?: boolean; ready?: boolean; estimatedHeight?: number }>(), {
  as: 'div', eager: false, ready: true, estimatedHeight: 330,
})
const element = ref<Element | null>(null)
const visible = ref(props.eager || typeof IntersectionObserver === 'undefined')
let observer: IntersectionObserver | undefined
function reveal() {
  if (visible.value) return
  visible.value = true
  observer?.disconnect()
}
watch(() => props.eager, eager => { if (eager) reveal() })
function observe() {
  if (visible.value || !element.value || !props.ready || observer) return
  observer = new IntersectionObserver(entries => {
    if (props.ready && entries.some(entry => entry.isIntersecting)) {
      reveal()
    }
  }, { rootMargin: '0px' })
  observer.observe(element.value)
}
onMounted(observe)
watch(() => props.ready, ready => {
  if (!ready && !visible.value) { observer?.disconnect(); observer = undefined }
  else observe()
}, { flush: 'post' })
onBeforeUnmount(() => observer?.disconnect())
</script>
<template>
  <component :is="as" ref="element" :aria-busy="!visible" :style="visible ? undefined : { minBlockSize: `${estimatedHeight}px` }" @focusin="reveal">
    <slot name="preview"/>
    <slot v-if="visible"/>
    <span v-else class="small-note" role="status">滚动到此处时准备完整内容。</span>
  </component>
</template>
