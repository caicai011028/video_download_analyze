<script setup>
import { ref, nextTick } from 'vue'
import { store, showToast } from '../store'
import { requireVip, toggleCookieBox, scrollTo } from '../actions'
import { useDownload } from '../composables/useDownload'
import { useLearning } from '../composables/useLearning'

const learning = useLearning(() => { store.cookieBoxVisible = true })
const download = useDownload(async (url) => {
  await learning.analyze(url)
  await nextTick()
  scrollTo('#workbench')
})

const urlInput = ref(null)
const batchInput = ref(null)

function setMode(mode) {
  store.mode = mode
}

function clearUrl() {
  store.url = ''
  urlInput.value?.focus()
}

function clearBatchUrls() {
  store.batchUrls = ''
  batchInput.value?.focus()
}

async function probe() {
  learning.reset()
  await download.probe()
}

async function batchDownload() {
  if (!await requireVip('批量下载')) return
  const urls = String(store.batchUrls || '').split(/\r?\n/).map((item) => item.trim()).filter(Boolean)
  if (!urls.length) return showToast('请至少输入一个链接', true)
  const limit = store.config.max_batch_urls || 20
  if (urls.length > limit) return showToast(`单次最多 ${limit} 个链接`, true)
  download.startDownload(urls)
}

function clearCookie() {
  toggleCookieBox(false)
  showToast('已清除 Cookie')
}
</script>

<template>
  <section class="hero container">
    <span class="eyebrow"><svg><use href="#i-spark"/></svg> 让每一份喜欢，都能离线拥有</span>
    <h1>视频下载，<span class="text-gradient">一键保存到本地</span></h1>
    <p class="hero__sub">4K 原画 · 批量秒下 · 手机可存 —— 把喜欢的视频，真正变成自己的。</p>

    <div class="hero__trust">
      <span><svg><use href="#i-check"/></svg> 支持 B站 / 抖音 / YouTube 站点</span>
      <span><svg><use href="#i-check"/></svg> 无需安装 App</span>
      <span><svg><use href="#i-check"/></svg> 最快 3 秒开始</span>
    </div>

    <div class="download-box">
      <div class="mode-switch" role="tablist">
        <button class="mode-switch__btn" :class="{ 'is-active': store.mode === 'single' }" type="button" @click="setMode('single')">单视频下载</button>
        <button class="mode-switch__btn" :class="{ 'is-active': store.mode === 'batch' }" type="button" @click="setMode('batch')">批量下载 <span class="mini-tag">PRO</span></button>
      </div>

      <div class="input-row" v-show="store.mode === 'single'">
        <label class="input-wrap">
          <svg><use href="#i-link"/></svg>
          <input ref="urlInput" v-model="store.url" type="url" inputmode="url" autocomplete="off" placeholder="粘贴视频链接，支持 B站 / YouTube / 抖音 平台" @keyup.enter="probe" />
          <button v-if="store.url" class="input-clear" type="button" aria-label="清除链接" title="清除链接" @click.stop="clearUrl"><svg><use href="#i-close"/></svg></button>
        </label>
        <button class="btn btn--primary btn--large" type="button" @click="probe"><svg><use href="#i-download"/></svg> 解析视频</button>
      </div>
      <div class="cookie-entry" v-show="!store.cookieBoxVisible">
        <button class="btn btn--text btn--small" type="button" @click="toggleCookieBox(true)">需要 Cookie？</button>
      </div>

      <div class="batch-row" v-show="store.mode === 'batch'">
        <div class="batch-input-wrap">
          <textarea ref="batchInput" v-model="store.batchUrls" rows="4" placeholder="每行一个链接，或直接粘贴播放列表链接…"></textarea>
          <button v-if="store.batchUrls" class="input-clear input-clear--batch" type="button" aria-label="清除链接" title="清除链接" @click="clearBatchUrls"><svg><use href="#i-close"/></svg></button>
        </div>
        <button class="btn btn--primary btn--large" type="button" @click="batchDownload"><svg><use href="#i-layers"/></svg> 开始批量下载</button>
      </div>

      <div class="cookie-box" v-show="store.cookieBoxVisible">
        <div class="cookie-box__head">
          <span><svg><use href="#i-shield"/></svg> 视频平台 Cookie</span>
          <button class="cookie-guide-btn" type="button" @click="store.modals.cookieGuide = true">怎么获取 Cookie？</button>
        </div>
        <p class="cookie-box__hint">公开视频无需 Cookie。B站登录字幕（含 AI 字幕）或抖音解析失败时，可粘贴自己的 Cookie 重试。</p>
        <textarea v-model="store.cookie" rows="2" placeholder="可选：粘贴从浏览器复制的 B站 / 抖音 Cookie"></textarea>
        <div class="cookie-box__foot">
          <span class="cookie-status" :class="{ 'is-ready': !!store.cookie.trim() }">{{ store.cookie.trim() ? '已粘贴 Cookie' : '未粘贴' }}</span>
          <button class="btn btn--text btn--small" type="button" @click="clearCookie">清除</button>
        </div>
      </div>

      <p class="compliance"><svg><use href="#i-shield"/></svg> {{ store.config.compliance_notice || '仅下载你有权保存的内容 · 不破解付费墙与版权保护机制' }}</p>
    </div>

    <div class="stats-pill">
      <span class="live-dot"></span>
      <span>已服务 <b>12,860</b> 次下载</span>
      <span class="stats-pill__sep">|</span>
      <span>支持 <b>B站 / 抖音 / YouTube</b> 站点</span>
      <span class="stats-pill__sep">|</span>
      <span>最高 <b>4K</b> 原画</span>
      <a href="#features">看看能做什么 <svg><use href="#i-arrow"/></svg></a>
    </div>
  </section>
</template>
