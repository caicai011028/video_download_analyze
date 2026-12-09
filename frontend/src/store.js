import { reactive } from 'vue'

export const store = reactive({
  config: {},
  auth: { passwordRequired: false, authenticated: false },
  vip: false,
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
  store.modals.vipFeatureHint = featureHint || '输入下方演示激活码即可体验全部 Pro 权益'
  store.modals.vipError = ''
  store.modals.vip = true
}
