import { computed } from 'vue'
import { api } from '../api'
import { store, showToast } from '../store'

let lastUrl = ''
let lastData = null

export function useLearning(onCookieError = () => {}) {
  function reset() {
    store.learning.data = null
    store.learning.status = 'idle'
    store.learning.url = ''
    store.qa.messages = []
    store.qa.contextId = ''
    store.qa.question = ''
    store.qa.status = ''
  }

  const result = computed(() => store.learning.data?.result || {})
  const chapters = computed(() => result.value.chapters || [])
  const highlights = computed(() => result.value.highlights || [])
  const transcript = computed(() => store.learning.data?.transcript || [])
  const sourceLabel = computed(() => ({
    bilibili_direct: 'B站创作者字幕',
    bilibili_ai: 'B站 AI 字幕',
    yt_dlp: '公开手动字幕',
    local_task: '本地字幕',
  }[result.value.subtitle_source] || result.value.subtitle_source || '未知来源'))

  function formatSeconds(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0))
    const h = Math.floor(total / 3600)
    const m = Math.floor((total % 3600) / 60)
    const s = total % 60
    const pad = (n) => String(n).padStart(2, '0')
    return h ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`
  }

  async function analyze(url) {
    if (!url || !/bilibili\.com|b23\.tv/i.test(url)) {
      reset()
      store.learning.status = 'unsupported'
      store.learning.url = url || ''
      return
    }
    const payload = { url, cookie_content: store.cookie || null }
    if (lastUrl === url && lastData) {
      store.learning.data = lastData
      store.learning.status = 'done'
      store.qa.contextId = lastData.context_id || ''
      store.qa.status = lastData.context_id ? '上下文已就绪，可开始提问。' : '未建立上下文。'
      showToast('已复用最近一次分析结果')
      return
    }
    reset()
    store.learning.status = 'busy'
    store.learning.url = url
    try {
      const data = await api.analyze(payload)
      lastUrl = url
      lastData = data
      store.learning.data = data
      store.learning.status = 'done'
      store.qa.contextId = data.context_id || ''
      store.qa.status = data.context_id ? '上下文已就绪，可开始提问。' : '未建立上下文。'
      showToast(data.message || '视频学习分析完成')
    } catch (error) {
      store.learning.status = 'error'
      store.learning.data = null
      if (/Cookie|cookie|暂不可用|粘贴|登录验证/i.test(error.message)) {
        onCookieError()
        store.cookieBoxVisible = true
      }
      showToast(error.message, true)
    }
  }

  function markdownSummary() {
    const lines = ['# 视频总结', '', result.value.summary || '暂无概述', '', `- 字幕来源：${sourceLabel.value}`, `- 源视频：${store.learning.data?.video_url || '未提供'}`, '', '## 核心要点']
    highlights.value.forEach((item) => lines.push(`- ${item.text || ''}`))
    if (!highlights.value.length) lines.push('- 暂无核心要点')
    lines.push('', '## 章节导航')
    chapters.value.forEach((item) => lines.push(`- ${item.timestamp || formatSeconds(item.seconds)} ${item.title || ''}`))
    if (!chapters.value.length) lines.push('- 暂无章节信息')
    return lines.join('\n')
  }

  function transcriptText() {
    return transcript.value.map((line) => `[${line.timestamp || formatSeconds(line.seconds)}] ${line.text || ''}`).join('\n')
  }

  function srtTime(seconds) {
    const value = Math.max(0, Number(seconds) || 0)
    const totalMs = Math.floor(value * 1000)
    const h = Math.floor(totalMs / 3600000)
    const m = Math.floor((totalMs % 3600000) / 60000)
    const s = Math.floor((totalMs % 60000) / 1000)
    const ms = totalMs % 1000
    const pad = (n) => String(n).padStart(2, '0')
    return `${pad(h)}:${pad(m)}:${pad(s)},${String(ms).padStart(3, '0')}`
  }

  function transcriptSrt() {
    return transcript.value.map((line, index) => `${index + 1}\n${srtTime(line.start ?? line.seconds)} --> ${srtTime(line.end ?? (Number(line.seconds) + 3))}\n${line.text || ''}\n`).join('\n')
  }

  function mindmapMarkdown() {
    const lines = ['# 思维导图大纲', '', result.value.summary || '', '']
    chapters.value.forEach((chapter, index) => {
      const start = Number(chapter.seconds) || 0
      const end = chapters.value[index + 1] ? Number(chapters.value[index + 1].seconds) : Infinity
      lines.push(`## ${chapter.timestamp || formatSeconds(start)} ${chapter.title || ''}`)
      highlights.value.filter((item) => {
        const sec = Number(item.seconds) || 0
        return sec >= start && sec < end
      }).forEach((item) => lines.push(`- ${item.text || ''}`))
    })
    const assigned = new Set()
    chapters.value.forEach((chapter, index) => {
      const start = Number(chapter.seconds) || 0
      const end = chapters.value[index + 1] ? Number(chapters.value[index + 1].seconds) : Infinity
      highlights.value.forEach((item) => {
        const sec = Number(item.seconds) || 0
        if (sec >= start && sec < end) assigned.add(item)
      })
    })
    const rest = highlights.value.filter((item) => !assigned.has(item))
    if (rest.length) {
      lines.push('', '## 核心要点')
      rest.forEach((item) => lines.push(`- ${item.text || ''}`))
    }
    return lines.join('\n')
  }

  function qaMarkdown() {
    const lines = ['# AI 问答记录', '', `- 视频：${store.learning.data?.video_url || '未提供'}`, '']
    store.qa.messages.forEach((message) => {
      lines.push(`## ${message.role === 'user' ? '问' : '答'}`, '', message.content || '', '')
    })
    return lines.join('\n')
  }

  function qaJson() {
    return JSON.stringify({ video_url: store.learning.data?.video_url || '', messages: store.qa.messages }, null, 2)
  }

  function downloadFile(filename, content, mime = 'text/plain;charset=utf-8') {
    const blob = new Blob([content], { type: mime })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text)
      showToast('已复制')
    } catch (_) {
      showToast('复制失败，请手动选择文字', true)
    }
  }

  return {
    result, chapters, highlights, transcript, sourceLabel, formatSeconds,
    analyze, reset, markdownSummary, transcriptText, transcriptSrt, mindmapMarkdown,
    qaMarkdown, qaJson, downloadFile, copyText,
  }
}
