<script setup>
import { computed, ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { store, showToast } from '../store'
import { useLearning } from '../composables/useLearning'
import { useQa } from '../composables/useQa'

const learning = useLearning(() => { store.cookieBoxVisible = true })
const qa = useQa(() => { store.cookieBoxVisible = true })

const UNSUPPORTED_TEXT = '当前仅支持B站视频解析'

const search = ref('')
const chapterIndex = ref('')
const collapsed = ref(new Set())
const unsupported = computed(() => store.learning.status === 'unsupported')
const mapWrapper = ref(null)
const mapSvg = ref(null)
let observer = null
let frame = 0

const filteredLines = computed(() => {
  const query = search.value.trim().toLowerCase()
  const index = chapterIndex.value === '' ? -1 : Number(chapterIndex.value)
  const chapters = learning.chapters.value
  const chapter = index >= 0 ? chapters[index] : null
  const next = chapter && chapters[index + 1]
  const start = chapter ? (Number(chapter.seconds) || 0) : 0
  const end = chapter ? (next ? (Number(next.seconds) || 0) : Infinity) : Infinity
  return learning.transcript.value.filter((line) => {
    const sec = Number(line.seconds ?? line.start) || 0
    const inChapter = !chapter || (sec >= start && sec < end)
    const matches = !query || String(line.text || '').toLowerCase().includes(query)
    return inChapter && matches
  })
})

function parts(text, query) {
  const source = String(text || '')
  const needle = query.trim()
  if (!needle) return [{ text: source, hit: false }]
  const lower = source.toLowerCase()
  const target = needle.toLowerCase()
  const result = []
  let from = 0
  let index = lower.indexOf(target, from)
  while (index !== -1) {
    if (index > from) result.push({ text: source.slice(from, index), hit: false })
    result.push({ text: source.slice(index, index + target.length), hit: true })
    from = index + target.length
    index = lower.indexOf(target, from)
  }
  result.push({ text: source.slice(from), hit: false })
  return result
}

function isCollapsed(key) {
  return collapsed.value.has(key)
}

function toggleNode(key) {
  const set = new Set(collapsed.value)
  if (set.has(key)) set.delete(key)
  else set.add(key)
  collapsed.value = set
  scheduleDraw()
}

function highlightsIn(index) {
  const chapters = learning.chapters.value
  const start = Number(chapters[index]?.seconds) || 0
  const end = chapters[index + 1] ? (Number(chapters[index + 1].seconds) || 0) : Infinity
  return learning.highlights.value.filter((item) => {
    const sec = Number(item.seconds) || 0
    return sec >= start && sec < end
  })
}

const assignedHighlights = computed(() => {
  const set = new Set()
  learning.chapters.value.forEach((_, index) => highlightsIn(index).forEach((item) => set.add(item)))
  return set
})

const restHighlights = computed(() => learning.highlights.value.filter((item) => !assignedHighlights.value.has(item)))

function jumpTo(line) {
  const url = store.learning.data?.video_url
  if (!url) return
  const seconds = Math.max(0, Math.floor(Number(line.seconds ?? line.start) || 0))
  window.open(`${url.split('?')[0]}?t=${seconds}s`, '_blank', 'noopener')
}

function drawLinks() {
  const svg = mapSvg.value
  const wrapper = mapWrapper.value
  if (!svg || !wrapper) return
  while (svg.firstChild) svg.removeChild(svg.firstChild)
  const width = Math.max(1, wrapper.scrollWidth)
  const height = Math.max(1, wrapper.scrollHeight)
  svg.setAttribute('width', String(width))
  svg.setAttribute('height', String(height))
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`)
  svg.style.width = `${width}px`
  svg.style.height = `${height}px`
  const svgRect = svg.getBoundingClientRect()
  wrapper.querySelectorAll('.vlc-node__label').forEach((label) => {
    const li = label.parentElement
    if (!li) return
    const childUl = Array.from(li.children).find((node) => node.tagName === 'UL')
    if (!childUl || !label.offsetParent) return
    Array.from(childUl.children).forEach((childLi) => {
      const childLabel = Array.from(childLi.children).find((node) => node.classList?.contains('vlc-node__label'))
      if (!childLabel || !childLabel.offsetParent) return
      const from = label.getBoundingClientRect()
      const to = childLabel.getBoundingClientRect()
      const x1 = from.right - svgRect.left
      const y1 = from.top + from.height / 2 - svgRect.top
      const x2 = to.left - svgRect.left
      const y2 = to.top + from.height / 2 - svgRect.top
      const bend = Math.max(18, (x2 - x1) * 0.45)
      const colorIndex = Number(childLi.closest('[data-mind-color]')?.dataset.mindColor || 0)
      const rgb = ['37, 99, 235', '124, 58, 237', '14, 165, 233', '5, 150, 105', '217, 119, 6', '225, 29, 72'][colorIndex % 6]
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
      path.setAttribute('d', `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`)
      path.setAttribute('fill', 'none')
      path.setAttribute('stroke', `rgba(${rgb}, 0.55)`)
      path.setAttribute('stroke-width', '1.8')
      path.setAttribute('stroke-linecap', 'round')
      svg.appendChild(path)
    })
  })
}

function scheduleDraw() {
  cancelAnimationFrame(frame)
  frame = requestAnimationFrame(drawLinks)
}

watch(() => [learning.chapters.value, learning.highlights.value, collapsed.value], () => nextTick(scheduleDraw), { deep: true })

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined' && mapWrapper.value) {
    observer = new ResizeObserver(scheduleDraw)
    observer.observe(mapWrapper.value)
  }
})

onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(frame)
})

function downloadFile(filename, content, mime) {
  learning.downloadFile(filename, content, mime)
}

function copy(text) {
  learning.copyText(text)
}

function askPreset(question) {
  store.qa.question = question
  qa.ask()
}
</script>

<template>
  <section class="section container" id="smart">
    <div class="section__head">
      <span class="eyebrow">LEARNING TOOLS</span>
      <h2>视频学习工具</h2>
      <p>解析后自动基于在线字幕生成总结、字幕时间轴、思维导图与 AI 问答；失败时回退本地字幕。</p>
    </div>

    <div class="tool-grid vlc-grid">
      <article class="card tool-card vlc-card vlc-card--summary">
        <!-- <span class="vlc-tag">P0 核心</span> -->
        <span class="tool-card__icon"><svg><use href="#i-spark"/></svg></span>
        <h3>视频总结摘要</h3>
        <p>概述、核心要点与带时间戳章节，一眼看懂整个视频。</p>
        <div class="vlc-out">
          <template v-if="store.learning.status === 'busy'">正在生成分析结果…</template>
          <template v-else-if="store.learning.status === 'error'">分析失败，请检查链接或 Cookie 后重试。</template>
          <template v-else-if="unsupported">{{ UNSUPPORTED_TEXT }}</template>
          <template v-else-if="!store.learning.data">解析视频后自动生成总结。</template>
          <template v-else>
            <p v-if="learning.result.value.notice" class="vlc-notice">{{ learning.result.value.notice }}</p>
            <!-- <p v-if="learning.result.value.subtitle_source === 'bilibili_ai'" class="vlc-source">当前使用 B站 AI 字幕，内容可能不完全准确。</p> -->
            <div class="vlc-summary__lead">{{ learning.result.value.summary || '暂无概述' }}</div>
            <div class="vlc-summary__title">核心要点</div>
            <div class="vlc-point" v-for="(item, index) in learning.highlights.value" :key="index">
              <button type="button" class="vlc-time" @click="jumpTo(item)">{{ item.timestamp || learning.formatSeconds(item.seconds) }}</button>
              {{ item.text }}
            </div>
            <div v-if="!learning.highlights.value.length" class="vlc-point">暂无核心要点</div>
            <div class="vlc-summary__title">章节导航</div>
            <div class="vlc-point" v-for="(item, index) in learning.chapters.value" :key="index">
              <button type="button" class="vlc-time" @click="jumpTo(item)">{{ item.timestamp || learning.formatSeconds(item.seconds) }}</button>
              {{ item.title }}
            </div>
            <div v-if="!learning.chapters.value.length" class="vlc-point">暂无章节信息</div>
            <div class="vlc-actions">
              <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="copy(learning.markdownSummary())">复制 MD</button>
              <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('视频总结.md', learning.markdownSummary(), 'text/markdown;charset=utf-8')">下载 MD</button>
            </div>
          </template>
        </div>
      </article>

      <article class="card tool-card vlc-card">
        <span class="tool-card__icon"><svg><use href="#i-subs"/></svg></span>
        <h3>字幕 / 转录文本</h3>
        <p>带时间戳的字幕全文，支持搜索与跳转源视频对应位置。</p>
        <div class="vlc-out">
          <template v-if="unsupported">{{ UNSUPPORTED_TEXT }}</template>
          <template v-else-if="!learning.transcript.value.length">当前任务没有可展示的字幕。</template>
          <template v-else>
            <div class="vlc-transcript__bar">
              <input v-model="search" class="vlc-search" type="search" placeholder="搜索字幕…" />
              <select v-model="chapterIndex" class="vlc-filter" aria-label="按章节筛选字幕">
                <option value="">全部章节</option>
                <option v-for="(chapter, index) in learning.chapters.value" :key="index" :value="String(index)">{{ chapter.title || learning.formatSeconds(chapter.seconds) }}</option>
              </select>
              <span class="vlc-transcript__count">{{ filteredLines.length }}/{{ learning.transcript.value.length }} 条</span>
            </div>
            <div class="vlc-lines">
              <div class="vlc-line" v-for="(line, index) in filteredLines" :key="index">
                <button type="button" class="vlc-time" @click="jumpTo(line)">{{ line.timestamp || learning.formatSeconds(line.seconds ?? line.start) }}</button>
                <span class="vlc-line__text">
                  <template v-for="(part, i) in parts(line.text, search)" :key="i"><mark v-if="part.hit">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template>
                </span>
                <button type="button" class="vlc-copy-line" @click="copy(line.text || '')">复制</button>
              </div>
            </div>
            <div class="vlc-actions">
              <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('字幕文本.txt', learning.transcriptText())">下载 TXT</button>
              <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('字幕文本.srt', learning.transcriptSrt())">下载 SRT</button>
            </div>
          </template>
        </div>
      </article>

      <article class="card tool-card vlc-card">
        <span class="tool-card__icon"><svg><use href="#i-layers"/></svg></span>
        <h3>思维导图可视化</h3>
        <p>按章节与要点生成树状导图，点击节点可展开或收起。</p>
        <div class="vlc-out">
          <template v-if="unsupported">{{ UNSUPPORTED_TEXT }}</template>
          <template v-else-if="!learning.chapters.value.length && !learning.highlights.value.length">暂无可生成导图的章节或要点。</template>
          <div v-else class="vlc-mindmap" ref="mapWrapper">
            <svg class="vlc-mindmap__links" ref="mapSvg" aria-hidden="true"></svg>
            <ul class="vlc-tree">
              <li class="vlc-node vlc-node--root" :class="{ 'is-collapsed': isCollapsed('root') }">
                <div class="vlc-node__label" @click="toggleNode('root')"><span class="vlc-node__toggle">▾</span><span class="vlc-node__text">视频内容</span></div>
                <ul>
                  <li v-for="(chapter, index) in learning.chapters.value" :key="index" class="vlc-node vlc-node--branch" :data-mind-color="index % 6" :class="{ 'is-collapsed': isCollapsed(`ch-${index}`) }">
                    <div class="vlc-node__label" @click="toggleNode(`ch-${index}`)"><span class="vlc-node__toggle">▾</span><span class="vlc-node__text">{{ chapter.timestamp || learning.formatSeconds(chapter.seconds) }} {{ chapter.title }}</span></div>
                    <ul>
                      <li v-for="(item, i) in highlightsIn(index)" :key="i" class="vlc-node vlc-node--leaf">
                        <div class="vlc-node__label"><span class="vlc-node__text">{{ item.timestamp || learning.formatSeconds(item.seconds) }} {{ item.text }}</span></div>
                      </li>
                    </ul>
                  </li>
                  <li v-if="restHighlights.length" class="vlc-node vlc-node--branch" :class="{ 'is-collapsed': isCollapsed('rest') }">
                    <div class="vlc-node__label" @click="toggleNode('rest')"><span class="vlc-node__toggle">▾</span><span class="vlc-node__text">核心要点</span></div>
                    <ul>
                      <li v-for="(item, i) in restHighlights" :key="i" class="vlc-node vlc-node--leaf">
                        <div class="vlc-node__label"><span class="vlc-node__text">{{ item.timestamp || learning.formatSeconds(item.seconds) }} {{ item.text }}</span></div>
                      </li>
                    </ul>
                  </li>
                </ul>
              </li>
            </ul>
          </div>
          <div class="vlc-actions">
            <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('思维导图.md', learning.mindmapMarkdown(), 'text/markdown;charset=utf-8')">下载大纲</button>
          </div>
        </div>
      </article>

      <article class="card tool-card vlc-card">
        <span class="tool-card__icon"><svg><use href="#i-spark"/></svg></span>
        <h3>AI 问答</h3>
        <p>先分析视频建立上下文，再针对内容连续提问。</p>
        <div class="vlc-chat">
          <div class="vlc-chat__msgs">
            <div class="vlc-chat__empty" v-if="!store.qa.messages.length">{{ unsupported ? UNSUPPORTED_TEXT : '先分析视频，再开始提问。' }}</div>
            <div class="vlc-msg" v-for="(message, index) in store.qa.messages" :key="index" :class="message.role === 'user' ? 'vlc-msg--user' : 'vlc-msg--ai'">
              <span class="vlc-msg__meta">{{ message.role === 'user' ? '我' : (message.meta || 'AI 回答') }}</span>
              <div class="vlc-msg__bubble">{{ message.content }}</div>
              <div class="vlc-refs" v-if="message.references?.length">
                <button type="button" class="vlc-time" v-for="(ref, i) in message.references" :key="i" @click="jumpTo(ref)">{{ ref.timestamp || learning.formatSeconds(ref.seconds) }}</button>
              </div>
            </div>
          </div>
          <div class="vlc-chat__bar">
            <input v-model="store.qa.question" class="vlc-chat__q" type="text" placeholder="针对视频内容提问…" :disabled="unsupported || !store.qa.contextId || store.qa.busy" @keyup.enter="qa.ask" />
            <button class="btn btn--primary btn--small vlc-chat__send" type="button" :disabled="unsupported || !store.qa.contextId || store.qa.busy" @click="qa.ask">发送</button>
            <button class="btn btn--text btn--small vlc-chat__clear" type="button" @click="qa.clear">清空</button>
          </div>
        </div>
        <div class="vlc-out vlc-qa-status">{{ unsupported ? UNSUPPORTED_TEXT : (store.qa.status || '尚未分析视频，无法提问。') }}</div>
        <div class="vlc-presets">
          <button type="button" class="vlc-preset" v-for="question in ['这个视频主要讲了什么？', '有哪些关键结论？', '请按时间线梳理内容。']" :key="question" :disabled="unsupported || !store.qa.contextId || store.qa.busy" @click="askPreset(question)">{{ question }}</button>
        </div>
        <div class="vlc-actions">
          <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('AI问答.md', learning.qaMarkdown(), 'text/markdown;charset=utf-8')">导出 MD</button>
          <button class="btn btn--text btn--small" type="button" :disabled="unsupported" @click="downloadFile('AI问答.json', learning.qaJson(), 'application/json;charset=utf-8')">导出 JSON</button>
        </div>
      </article>
    </div>
  </section>
</template>
