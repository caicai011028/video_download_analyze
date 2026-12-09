import { store } from '../store'

export async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: 'same-origin',
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  })
  let data = null
  try { data = await response.json() } catch (_) { data = null }
  if (response.status === 401) {
    store.modals.login = true
    const error = new Error('请先登录后再使用')
    error.status = 401
    throw error
  }
  if (!response.ok) {
    const detail = data?.detail || data?.message || `请求失败（${response.status}）`
    const error = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
    error.status = response.status
    throw error
  }
  return data
}

export const api = {
  config: () => request('/api/config'),
  authStatus: () => request('/api/auth/status'),
  login: (password) => request('/api/auth/login', { method: 'POST', body: JSON.stringify({ password }) }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  probe: (url, cookieContent) => request('/api/probe', {
    method: 'POST',
    body: JSON.stringify({ url, cookie_content: cookieContent || null }),
  }),
  download: (payload) => request('/api/download', { method: 'POST', body: JSON.stringify(payload) }),
  task: (taskId) => request(`/api/tasks/${encodeURIComponent(taskId)}`),
  cancelTask: (taskId) => request(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, { method: 'POST' }),
  analyze: (payload) => request('/api/learning/analyze', { method: 'POST', body: JSON.stringify(payload) }),
}
