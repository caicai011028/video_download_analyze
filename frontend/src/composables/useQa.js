import { api } from '../api'
import { store, showToast } from '../store'

async function readSse(response, onEvent) {
  const reader = response.body?.getReader()
  if (!reader) throw new Error('浏览器不支持流式读取')
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    const parts = buffer.split('\n\n')
    buffer = parts.pop() || ''
    for (const part of parts) {
      const dataLine = part.split('\n').find((line) => line.startsWith('data:'))
      if (!dataLine) continue
      try {
        onEvent(JSON.parse(dataLine.slice(5).trim()))
      } catch (_) {
        // 忽略无法解析的事件
      }
    }
  }
}

export function useQa(onCookieError = () => {}) {
  async function ask() {
    const question = store.qa.question.trim()
    if (!question || !store.qa.contextId || store.qa.busy) return
    const history = store.qa.messages.map((item) => ({ role: item.role, content: item.content }))
    store.qa.messages.push({ role: 'user', content: question })
    store.qa.messages.push({ role: 'assistant', content: '', meta: '生成中…', references: [] })
    const answer = store.qa.messages[store.qa.messages.length - 1]
    store.qa.question = ''
    store.qa.busy = true
    let finished = false
    try {
      const response = await fetch('/api/learning/ask/stream', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ context_id: store.qa.contextId, question, history }),
      })
      if (!response.ok) {
        let detail = `请求失败（${response.status}）`
        try { detail = (await response.json()).detail || detail } catch (_) {}
        const error = new Error(detail)
        error.status = response.status
        throw error
      }
      await readSse(response, (event) => {
        if (event.type === 'meta') {
          answer.references = Array.isArray(event.references) ? event.references : []
        } else if (event.type === 'delta') {
          answer.content += String(event.content || '')
        } else if (event.type === 'done') {
          if (event.replace || event.source === 'local') answer.content = String(event.answer || answer.content)
          answer.meta = event.notice || (event.source === 'local' ? '本地字幕参考' : 'AI 回答')
          answer.source = event.source || 'ai'
          answer.notice = event.notice
          finished = true
        }
      })
      if (!finished) answer.meta = 'AI 回答'
    } catch (error) {
      if (/Cookie|cookie|粘贴|登录验证/i.test(error.message)) {
        onCookieError()
        store.cookieBoxVisible = true
      }
      if (error.status === 404) {
        store.qa.contextId = ''
        store.qa.status = '上下文已过期，请重新分析后提问。'
      }
      answer.content = `提问失败：${error.message}`
      answer.meta = error.message
      showToast(error.message, true)
    } finally {
      store.qa.busy = false
    }
  }

  function clear() {
    store.qa.messages = []
    store.qa.question = ''
  }

  return { ask, clear }
}
