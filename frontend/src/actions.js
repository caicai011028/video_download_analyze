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

export async function loadMembership() {
  if (store.auth.passwordRequired && !store.auth.authenticated) return
  try {
    const status = await api.membershipStatus()
    store.membership.authenticated = !!status.authenticated
    store.membership.user = status.user || null
    store.membership.isVip = !!status.is_vip
    store.membership.paymentMode = status.payment_mode
    store.membership.priceCents = status.price_cents
    store.membership.dailyLimit = status.daily_summary_limit
    store.membership.remaining = status.summary_remaining
  } catch (_) {
    // 未登录站点密码时状态接口会 401，checkAuth 会弹站点登录框
  }
}

export async function memberLogin() {
  store.modals.vipError = ''
  try {
    const result = store.modals.memberMode === 'register'
      ? await api.membershipRegister(store.modals.memberEmail || '', store.modals.memberPassword || '')
      : await api.membershipLogin(store.modals.memberEmail || '', store.modals.memberPassword || '')
    store.membership.authenticated = result.authenticated
    store.membership.user = result.user
    store.membership.isVip = !!(result.user && result.user.is_vip)
    store.modals.vip = false
    store.modals.memberPassword = ''
    showToast(store.modals.memberMode === 'register' ? '注册成功，欢迎回来' : '登录成功')
    await loadMembership()
  } catch (error) {
    store.modals.vipError = error.message
  }
}

export async function memberLogout() {
  try {
    await api.membershipLogout()
    store.membership.authenticated = false
    store.membership.user = null
    store.membership.isVip = false
    showToast('已退出会员账号')
    await loadMembership()
  } catch (error) {
    showToast(error.message, true)
  }
}

export async function startCheckout() {
  store.modals.vipError = ''
  if (!store.membership.authenticated) {
    store.modals.memberMode = 'login'
    store.modals.vipFeatureHint = '请先登录账号后再购买会员'
    return
  }
  store.checkout.busy = true
  try {
    const result = await api.checkout()
    store.checkout.orderId = result.order_id
    store.checkout.url = result.checkout_url
    if (result.mode === 'mock') {
      window.location.href = result.checkout_url
    } else {
      window.location.href = result.checkout_url
    }
  } catch (error) {
    store.modals.vipError = error.message
  } finally {
    store.checkout.busy = false
  }
}

export async function confirmMockPayment(orderId) {
  try {
    const status = await api.mockConfirm(orderId || store.checkout.orderId)
    store.membership.isVip = status.is_vip
    store.membership.user = status.user
    store.membership.remaining = status.summary_remaining
    showToast('支付成功，Pro 权益已解锁')
    return true
  } catch (error) {
    showToast(error.message, true)
    return false
  }
}

export async function requireVip(feature) {
  if (store.membership.isVip) return true
  await loadMembership()
  if (store.membership.isVip) return true
  openVipModal(`${feature}是 Pro 权益，请登录并升级会员`)
  return false
}

export function toggleCookieBox(visible) {
  store.cookieBoxVisible = visible
  if (!visible) store.cookie = ''
}

export function scrollTo(selector) {
  document.querySelector(selector)?.scrollIntoView({ behavior: 'smooth' })
}
