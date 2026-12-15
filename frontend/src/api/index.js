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
    const isProbe = path === '/api/probe'
    if (isProbe) {
      store.modals.login = false
      store.modals.memberMode = 'login'
      store.modals.vipFeatureHint = '请先登录会员账号后再解析视频'
      store.modals.vipError = ''
      store.modals.vip = true
    } else {
      store.modals.login = true
    }
    const error = new Error(isProbe ? '请先登录会员账号后再解析视频' : '请先登录后再使用')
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
  membershipRegister: (email, password) => request('/api/membership/register', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }),
  membershipLogin: (email, password) => request('/api/membership/login', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }),
  membershipLogout: () => request('/api/membership/logout', { method: 'POST' }),
  membershipMe: () => request('/api/membership/me'),
  membershipStatus: () => request('/api/membership/status'),
  checkout: () => request('/api/membership/checkout', { method: 'POST' }),
  mockConfirm: (orderId) => request('/api/membership/mock/confirm', {
    method: 'POST', body: JSON.stringify({ order_id: orderId }),
  }),
  mockCancel: (orderId) => request('/api/membership/mock/cancel', {
    method: 'POST', body: JSON.stringify({ order_id: orderId }),
  }),
  probe: (url, cookieContent) => request('/api/probe', {
    method: 'POST',
    body: JSON.stringify({ url, cookie_content: cookieContent || null }),
  }),
  download: (payload) => request('/api/download', { method: 'POST', body: JSON.stringify(payload) }),
  task: (taskId) => request(`/api/tasks/${encodeURIComponent(taskId)}`),
  cancelTask: (taskId) => request(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, { method: 'POST' }),
  analyze: (payload) => request('/api/learning/analyze', { method: 'POST', body: JSON.stringify(payload) }),
}
