<script setup>
import { store } from '../store'
import { useDownload, formatBytes, formatDuration, qualityLabel } from '../composables/useDownload'

const download = useDownload()
const statusMap = { queued: '排队中', running: '下载中', done: '已完成', failed: '失败', canceled: '已取消' }

function itemStatus(item) {
  return statusMap[item.status] || item.status
}
</script>

<template>
  <section class="section container" id="workbench" v-show="store.probe">
    <div class="section__head">
      <span class="eyebrow">WORKBENCH</span>
      <h2>解析结果</h2>
      <p>确认视频信息和清晰度，然后开始保存。</p>
    </div>

    <div class="workbench-grid">
      <article class="card preview-card">
        <div class="preview-card__cover">
          <div class="cover-fallback"><svg><use href="#i-download"/></svg></div>
          <img v-if="store.probe?.thumbnail" :src="`/api/cover?url=${encodeURIComponent(store.probe.thumbnail)}`" alt="视频封面" />
          <span class="cover-badge">{{ formatDuration(store.probe?.duration) }}</span>
        </div>
        <div class="preview-card__body">
          <h3>{{ store.probe?.title || '未命名视频' }}</h3>
          <p>{{ [store.probe?.uploader, store.probe?.id ? `ID ${store.probe.id}` : ''].filter(Boolean).join(' · ') || '来源信息暂不可用' }}</p>
          <div class="chip-row">
            <span class="chip" v-for="lang in download.previewSubtitles.value" :key="lang">{{ lang }}</span>
          </div>
        </div>
      </article>

      <article class="card format-card">
        <div class="format-card__head">
          <h3>选择清晰度</h3>
          <span class="hint">平台默认清晰度已高亮</span>
        </div>
        <div class="format-table">
          <div class="format-row" v-for="format in download.formats.value" :key="format.format_id"
               :class="{ 'is-selected': store.selectedFormat === format.format_id }"
               @click="download.selectFormat(format.format_id)">
            <input class="format-row__radio" type="radio" :checked="store.selectedFormat === format.format_id" readonly />
            <span class="format-row__main">
              <b>{{ qualityLabel(format, download.platform.value) }} · {{ (format.ext || 'mp4').toUpperCase() }}</b>
              <small>{{ format.vcodec || '-' }} / {{ format.acodec || '-' }}</small>
            </span>
            <span class="format-row__size">{{ formatBytes(format.filesize || format.filesize_approx) }}</span>
          </div>
          <p class="empty-hint" v-if="!download.formats.value.length">暂无可用格式</p>
        </div>
        <div class="format-card__foot">
          <label class="switch-line"><input type="checkbox" v-model="store.downloadWithSubtitle" /><span>同时下载字幕</span></label>
          <button class="btn btn--primary" type="button" :disabled="!store.selectedFormat || !store.url"
                  @click="download.startDownload([store.url.trim()])">
            <svg><use href="#i-download"/></svg> 开始下载
          </button>
        </div>
      </article>
    </div>

    <div class="card queue-card" v-show="store.tasks.length">
      <div class="queue-card__head">
        <h3>下载队列 <span>({{ store.tasks.length }})</span></h3>
        <button class="btn btn--text btn--small" type="button" @click="download.clearQueue">清空记录</button>
      </div>
      <div class="task-list">
        <div class="task-item" v-for="item in store.tasks" :key="item.id">
          <div class="task-item__top">
            <b>任务 {{ item.id.slice(0, 8) }} · {{ item.view?.items?.length || 1 }} 个视频</b>
            <span class="task-item__status" :class="{ 'is-done': item.view?.status === 'done', 'is-failed': item.view?.status === 'failed' }">
              {{ itemStatus(item.view || { status: 'queued' }) }}
            </span>
            <a v-if="item.view?.download_url" class="task-item__file" :href="item.view.download_url">下载文件</a>
            <button v-if="['queued', 'running'].includes(item.view?.status || 'queued')" class="btn btn--text btn--small" type="button" @click="download.cancelTask(item.id)">取消</button>
          </div>
          <div class="progress"><div class="progress__bar" :style="{ width: `${item.view?.progress || 0}%` }"></div></div>
          <div v-for="(sub, index) in item.view?.items || []" :key="index" class="task-item__status">
            {{ sub.title || sub.url }} · {{ itemStatus(sub) }}
            <div v-if="sub.status === 'failed' && sub.error" class="task-item__reason">{{ sub.error }}</div>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
