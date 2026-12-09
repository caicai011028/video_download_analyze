import { api } from './api'
import { store, showToast, openVipModal } from './store'

export async function loadConfig() {
  try {
    store.config = await api.config()
  } catch (error) {
    showToast(error.message, true)
  }
}

export async function checkAuth() {
  try {
    const status = await api.authStatus()
    store.auth.passwordRequired = !!status.password_required
    store.auth.authenticated = !!status.authenticated
    if (store.auth.passwordRequired && !store.auth.authenticated) store.modals.login = true
  } catch (error) {
    showToast(error.message, true)
  }
}

export async function toggleAuth() {
  if (!store.auth.passwordRequired) {
    showToast('当前为本地模式，未开启访问密码')
    return
  }
  if (store.auth.authenticated) {
    try {
      await api.logout()
      store.auth.authenticated = false
      showToast('已退出登录')
    } catch (error) {
      showToast(error.message, true)
    }
  } else {
    store.modals.login = true
  }
}

export async function login() {
  store.modals.loginError = ''
  try {
    await api.login(store.modals.loginPassword || '')
    store.auth.passwordRequired = true
    store.auth.authenticated = true
    store.modals.login = false
    showToast('验证成功，欢迎回来')
  } catch (error) {
    store.modals.loginError = error.message
  }
}

export function activateVip() {
  store.modals.vipError = ''
  const expected = store.config.vip_demo_code || 'WHALE-PRO-2026'
  if (String(store.modals.vipCode || '').trim().toUpperCase() !== expected.toUpperCase()) {
    store.modals.vipError = '激活码不正确，请查看弹窗中的演示激活码'
    return
  }
  store.vip = true
  localStorage.setItem('whalesave_vip', '1')
  store.modals.vip = false
  showToast('Pro 体验已解锁')
}

export function requireVip(feature) {
  if (store.vip) return true
  openVipModal(`${feature}是 Pro 权益，输入下方演示激活码即可体验`)
  return false
}

export function toggleCookieBox(visible) {
  store.cookieBoxVisible = visible
  if (!visible) store.cookie = ''
}

export function scrollTo(selector) {
  document.querySelector(selector)?.scrollIntoView({ behavior: 'smooth' })
}
