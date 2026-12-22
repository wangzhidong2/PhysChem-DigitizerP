import { createApp } from 'vue'
import WinUIOnWeb from 'winuionweb'
import 'winuionweb/style.css'
import './styles.css'
import App from './App.vue'
import { initFontCache, initTheme } from './store.js'

initFontCache()
initTheme()

const app = createApp(App)
app.use(WinUIOnWeb, { locale: 'zh-CN' })
app.mount('#app')
