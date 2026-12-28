<template>
  <h1>协作首页</h1>
  <div v-if="err" class="err">{{ err }}</div>
  <div class="grid" v-if="status">
    <div class="stat"><b>{{ status.tasks_total }}</b>任务总数</div>
    <div class="stat"><b>{{ openCount }}</b>待处理</div>
    <div class="stat"><b>{{ status.agents_online.length }}</b>在线 Agent</div>
    <div class="stat"><b>{{ status.database }}</b>数据库</div>
  </div>
  <div class="card">
    <h3>连接状态</h3>
    <p>后端：<span class="badge">{{ backendOk ? '正常' : '未连接' }}</span></p>
    <p>Muse Agent：<span v-if="museAgent">● 在线（最后心跳 {{ museAgent.last_seen }}）</span><span v-else>○ 离线</span></p>
    <p>GPT（MCP）：<span class="badge">待验证</span> <span class="muted">需用户在 ChatGPT 网页端按 docs/GPT_MCP.md 接入后验证</span></p>
    <p class="muted">运行时间 {{ status ? Math.round(status.uptime_seconds / 60) : 0 }} 分钟 · 数据库 {{ status?.database_size_bytes ? Math.round(status.database_size_bytes / 1024 / 1024) + ' MB' : '未知' }}</p>
  </div>
  <div class="card">
    <h3>正在执行的任务</h3>
    <div v-if="!running.length" class="muted">暂无执行中的任务</div>
    <div v-for="t in running" :key="t.task_id" class="row" style="justify-content: space-between; padding: 6px 0;">
      <router-link :to="`/tasks/${t.task_id}`">{{ t.title }}</router-link>
      <span class="badge" :class="t.status">{{ STATUS_LABEL[t.status] || t.status }}</span>
    </div>
  </div>
  <div class="card">
    <h3>新建任务</h3>
    <router-link to="/tasks"><button class="btn">去任务中心新建</button></router-link>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { apiGet, STATUS_LABEL } from '../api'

const status = ref<any>(null)
const running = ref<any[]>([])
const err = ref('')
const backendOk = ref(false)
const museAgent = computed(() =>
  status.value?.agents_online?.find((a: any) => a.agent_id.includes('muse')) || null,
)
const openCount = computed(() => {
  if (!status.value) return 0
  const m = status.value.tasks_by_status || {}
  return ['pending', 'claimed', 'working', 'waiting_gpt', 'waiting_muse', 'review']
    .reduce((s: number, k: string) => s + (m[k] || 0), 0)
})

async function load() {
  try {
    status.value = await apiGet('/api/admin/status')
    backendOk.value = true
  } catch (e: any) {
    err.value = e.message
  }
  try {
    const tasks = await apiGet('/api/tasks?limit=50')
    running.value = tasks.filter((t: any) =>
      ['claimed', 'working', 'waiting_gpt', 'waiting_muse'].includes(t.status))
  } catch { /* already reported */ }
}

onMounted(() => {
  load()
  const t = setInterval(load, 15000)
  return () => clearInterval(t)
})
</script>
