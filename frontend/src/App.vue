<template>
  <div class="layout">
    <header class="topbar">
      <router-link to="/" class="brand">🤖 AI 协作中枢</router-link>
      <nav v-if="loggedIn">
        <router-link to="/">首页</router-link>
        <router-link to="/tasks">任务中心</router-link>
        <router-link to="/messages">协作消息</router-link>
        <router-link to="/artifacts">成果中心</router-link>
        <router-link to="/settings">系统设置</router-link>
        <button class="linklike" @click="logout">退出</button>
      </nav>
      <span class="live" :title="liveNote">{{ live ? '● 在线' : '○ 离线' }}</span>
    </header>
    <div v-if="toast" class="toast" @click="toast = ''">{{ toast }}</div>
    <main class="content"><router-view /></main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { connectNotifications, isLoggedIn, setToken } from './api'

const router = useRouter()
const loggedIn = computed(() => isLoggedIn())
const live = ref(false)
const liveNote = ref('实时通知未连接')
const toast = ref('')
let disconnect: (() => void) | null = null

onMounted(() => {
  disconnect = connectNotifications((ev) => {
    live.value = true
    liveNote.value = '实时通知已连接'
    if (ev.event) toast.value = `任务更新：${ev.event}`
    setTimeout(() => (toast.value = ''), 4000)
  })
  setTimeout(() => {
    if (!live.value) liveNote.value = '实时通知未连接（轮询模式）'
  }, 6000)
})
onUnmounted(() => disconnect?.())

function logout() {
  setToken(null)
  router.push('/login')
}
</script>

<style>
* { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif; background: #f3f4f6; color: #111827; }
.layout { min-height: 100vh; }
.topbar { display: flex; align-items: center; gap: 16px; background: #111827; color: #fff; padding: 10px 16px; position: sticky; top: 0; z-index: 10; flex-wrap: wrap; }
.brand { color: #fff; text-decoration: none; font-weight: 700; font-size: 17px; }
.topbar nav { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
.topbar nav a { color: #d1d5db; text-decoration: none; font-size: 14px; }
.topbar nav a.router-link-active { color: #fff; font-weight: 700; }
.linklike { background: none; border: none; color: #d1d5db; cursor: pointer; font-size: 14px; }
.live { margin-left: auto; font-size: 12px; color: #9ca3af; }
.content { max-width: 960px; margin: 0 auto; padding: 16px; }
.toast { position: fixed; top: 56px; right: 16px; background: #111827; color: #fff; padding: 8px 14px; border-radius: 8px; font-size: 13px; z-index: 50; cursor: pointer; }
.card { background: #fff; border-radius: 12px; padding: 16px; margin-bottom: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }
.btn { background: #111827; color: #fff; border: none; border-radius: 8px; padding: 8px 16px; cursor: pointer; font-size: 14px; }
.btn.secondary { background: #e5e7eb; color: #111827; }
.btn.danger { background: #b91c1c; }
.btn:disabled { opacity: .5; cursor: default; }
input, select, textarea { width: 100%; padding: 9px 10px; border: 1px solid #d1d5db; border-radius: 8px; font-size: 14px; margin: 4px 0 10px; }
label { font-size: 13px; color: #374151; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #e5e7eb; }
.badge.waiting_gpt, .badge.waiting_muse { background: #fef3c7; }
.badge.working, .badge.claimed { background: #dbeafe; }
.badge.completed { background: #d1fae5; }
.badge.failed { background: #fee2e2; }
.badge.review { background: #ede9fe; }
.row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.muted { color: #6b7280; font-size: 13px; }
.err { color: #b91c1c; font-size: 13px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; }
.stat { background: #fff; border-radius: 12px; padding: 16px; text-align: center; }
.stat b { font-size: 26px; display: block; }
@media (max-width: 640px) { .content { padding: 12px; } }
</style>
