import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import TransferEnvView from '@/views/TransferEnvView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 移库环境核验是带交接工作台与核验单回执的专用页面，静态路由优先于 /:moduleKey。
    { path: '/transfer_env', name: 'transfer-env', component: TransferEnvView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
