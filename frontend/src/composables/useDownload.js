import { computed } from 'vue'
import { api } from '../api'
import { store, showToast } from '../store'

const QUALITY_PROFILES = {
  bilibili: { name: 'B站', defaultHeight: 1080, labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '360P' } },
  douyin: { name: '抖音', defaultHeight: 1080, labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '流畅' } },
  kuaishou: { name: '快手', defaultHeight: 1080, labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '高清', 360: '流畅' } },
  tencent: { name: '腾讯视频', defaultHeight: 1080, labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' } },
  iqiyi: { name: '爱奇艺', defaultHeight: 1080, labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' } },
  youku: { name: '优酷', defaultHeight: 1080, labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' } },
  youtube: { name: 'YouTube', defaultHeight: 720, labels: { 2160: '4K', 1080: '1080p HD', 720: '720p HD', 480: '480p', 360: '360p' } },
  generic: { name: '通用', defaultHeight: 1080, labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '流畅' } },
}

export function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '未知大小'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)))
  return `${(bytes / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`
}

export function formatDuration(seconds) {
  if (!seconds || seconds < 0) return '--:--'
  const total = Math.round(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const rest = total % 60
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}` : `${minutes}:${String(rest).padStart(2, '0')}`
}

export function detectPlatform(url) {
  let host = ''
  try { host = new URL(url).hostname.toLowerCase() } catch { return 'generic' }
  if (/bilibili\.com|b23\.tv/.test(host)) return 'bilibili'
  if (/douyin\.com|iesdouyin\.com|snssdk\.com/.test(host)) return 'douyin'
  if (/kuaishou\.com|chenzhongtech\.com/.test(host)) return 'kuaishou'
  if (/v\.qq\.com|qq\.com/.test(host)) return 'tencent'
  if (/iqiyi\.com|qiyi\.com/.test(host)) return 'iqiyi'
  if (/youku\.com/.test(host)) return 'youku'
  if (/youtube\.com|youtu\.be/.test(host)) return 'youtube'
  return 'generic'
}

export function qualityLabel(format, platform) {
  if (!format.height) {
    if (format.acodec === 'none' && format.vcodec !== 'none') return '仅视频'
    if (format.vcodec === 'none' && format.acodec !== 'none') return '仅音频'
    return '最佳格式'
  }
  const labels = QUALITY_PROFILES[platform].labels
  if (format.height >= 2160) return labels[2160]
  if (format.height >= 1080) return labels[1080]
  if (format.height >= 720) return labels[720]
  if (format.height >= 480) return labels[480]
  return labels[360]
}

function selectPlatformDefaultFormat(formats, platform) {
  if (!formats.length) return null
  const target = QUALITY_PROFILES[platform].defaultHeight
  const withAudio = formats.filter((item) => item.height && item.acodec !== 'none')
  const candidates = withAudio.length ? withAudio : formats.filter((item) => item.height)
  if (!candidates.length) return formats[0]
  return [...candidates].sort((a, b) => {
    const gap = Math.abs(a.height - target) - Math.abs(b.height - target)
    if (gap) return gap
    if ((a.acodec !== 'none') !== (b.acodec !== 'none')) return a.acodec !== 'none' ? -1 : 1
    return b.height - a.height
  })[0]
}

export function friendlyError(message) {
  const text = String(message || '')
  if (/Cookie|cookie|暂不可用|YTDLP_COOKIES_FILE|粘贴|sign in to confirm|fresh cookies|登录验证/i.test(text)) {
    return '该视频暂不可用，请粘贴你的 Cookie 后重试'
  }
  return text || '请求失败，请稍后重试'
}

let pollTimer = null

export function useDownload(onAnalyzed = () => {}) {
  const platform = computed(() => detectPlatform(store.url))
  const formats = computed(() => store.probe?.formats || [])
  const previewSubtitles = computed(() => {
    const all = [...(store.probe?.subtitles || []), ...(store.probe?.automatic_captions || [])]
    return [...new Set(all)].slice(0, 8)
  })

  async function probe() {
    const url = store.url.trim()
    if (!url) {
      showToast('请先粘贴视频链接', true)
      return false
    }
    try {
      const result = await api.probe(url, store.cookie)
      store.probe = result
      const selected = selectPlatformDefaultFormat(result.formats || [], platform.value)
      store.selectedFormat = selected?.format_id || ''
      store.defaultFormat = store.selectedFormat
      showToast('解析完成，已选中平台默认清晰度')
      onAnalyzed(url)
      return true
    } catch (error) {
      if (/Cookie|cookie|暂不可用|粘贴|登录验证/i.test(error.message)) store.cookieBoxVisible = true
      showToast(friendlyError(error.message), true)
      return false
    }
  }

  async function startDownload(urls) {
    try {
      const created = await api.download({
        urls,
        format_id: store.selectedFormat,
        playlist_limit: store.config.max_batch_urls || 20,
        with_subtitles: store.downloadWithSubtitle,
        auto_subtitles: false,
        subtitle_langs: [],
        cookie_content: store.cookie || null,
      })
      store.cookieBoxVisible = false
      store.cookie = ''
      store.tasks.push({ id: created.task_id, view: null })
      startPolling()
      showToast('任务已创建，正在排队下载')
    } catch (error) {
      if (/Cookie|cookie|暂不可用|粘贴|登录验证/i.test(error.message)) store.cookieBoxVisible = true
      showToast(friendlyError(error.message), true)
    }
  }

  async function pollTasks() {
    let active = false
    for (const item of store.tasks) {
      try {
        const view = await api.task(item.id)
        item.view = view
        if (view.status === 'queued' || view.status === 'running') active = true
      } catch (error) {
        if (error.message.includes('不存在')) item.removed = true
      }
    }
    store.tasks = store.tasks.filter((item) => !item.removed)
    if (!active && pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function startPolling() {
    if (pollTimer) return
    pollTimer = setInterval(pollTasks, 800)
    pollTasks()
  }

  async function cancelTask(taskId) {
    try {
      await api.cancelTask(taskId)
      showToast('已取消任务')
      await pollTasks()
    } catch (error) {
      showToast(error.message, true)
    }
  }

  function clearQueue() {
    if (pollTimer) clearInterval(pollTimer)
    pollTimer = null
    store.tasks = []
  }

  return { platform, formats, previewSubtitles, probe, startDownload, pollTasks, cancelTask, clearQueue, qualityLabel, selectFormat: (id) => { store.selectedFormat = id } }
}
