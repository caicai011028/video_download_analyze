import { onMounted } from 'vue'
import { store } from '../store'
import { loadConfig, checkAuth } from '../actions'

export function useApp() {
  onMounted(async () => {
    store.vip = localStorage.getItem('whalesave_vip') === '1'
    await loadConfig()
    await checkAuth()
  })
}
