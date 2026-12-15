import { reactive } from 'vue'

export const store = reactive({
  config: {},
  auth: { passwordRequired: false, authenticated: false },
  membership: {
    authenticated: false,
    user: null,
    isVip: false,
    paymentMode: 'mock',
    priceCents: 990,
    dailyLimit: 10,
    remaining: 10,
  },
  checkout: { orderId: '', url: '', busy: false },
  cookie: '',
  cookieBoxVisible: false,
  mode: 'single',
  url: '',
  batchUrls: '',
  probe: null,
  selectedFormat: '',
  defaultFormat: '',
  downloadWithSubtitle: false,
  tasks: [],
  toast: { text: '', visible: false, error: false },
  modals: {
    login: false,
    vip: false,
    cookieGuide: false,
    vipFeatureHint: '',
    loginError: '',
    vipError: '',
    memberEmail: '',
    memberPassword: '',
    memberMode: 'login',
  },
  learning: { status: 'idle', data: null, url: '', busy: false },
  qa: { contextId: '', messages: [], question: '', busy: false, status: '' },
})

let toastTimer = null
export function showToast(text, isError = false) {
  store.toast.text = text
  store.toast.error = isError
  store.toast.visible = true
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { store.toast.visible = false }, 3600)
}

export function openVipModal(featureHint = '') {
  store.modals.vipFeatureHint = featureHint || '登录并升级 Pro，解锁全部权益'
  store.modals.vipError = ''
  store.modals.vip = true
}

export function isVip() {
  return !!store.membership.isVip
}
