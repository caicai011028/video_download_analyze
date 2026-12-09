import { onMounted } from 'vue'
import { store } from '../store'
import { loadConfig, checkAuth, loadMembership } from '../actions'

export function useApp() {
  onMounted(async () => {
    await loadConfig()
    await checkAuth()
    await loadMembership()
  })
}
