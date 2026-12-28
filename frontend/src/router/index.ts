import { createRouter, createWebHashHistory } from 'vue-router'
import { isLoggedIn } from '../api'
import LoginView from '../views/LoginView.vue'
import HomeView from '../views/HomeView.vue'
import TasksView from '../views/TasksView.vue'
import TaskDetailView from '../views/TaskDetailView.vue'
import MessagesView from '../views/MessagesView.vue'
import ArtifactsView from '../views/ArtifactsView.vue'
import SettingsView from '../views/SettingsView.vue'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/login', component: LoginView },
    { path: '/', component: HomeView, meta: { auth: true } },
    { path: '/tasks', component: TasksView, meta: { auth: true } },
    { path: '/tasks/:id', component: TaskDetailView, meta: { auth: true } },
    { path: '/messages', component: MessagesView, meta: { auth: true } },
    { path: '/artifacts', component: ArtifactsView, meta: { auth: true } },
    { path: '/settings', component: SettingsView, meta: { auth: true } },
  ],
})

router.beforeEach((to) => {
  if (to.meta.auth && !isLoggedIn()) return '/login'
  if (to.path === '/login' && isLoggedIn()) return '/'
  return true
})

export default router
