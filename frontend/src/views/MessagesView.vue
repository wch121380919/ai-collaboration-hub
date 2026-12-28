<template>
  <h1>协作消息</h1>
  <p class="muted">所有任务的消息汇总（最新 100 条）。点进任务可回复。</p>
  <div v-if="err" class="err">{{ err }}</div>
  <div v-for="m in messages" :key="m.id + m.task_id" class="card">
    <div class="row" style="justify-content: space-between;">
      <router-link :to="`/tasks/${m.task_id}`">{{ m.task_title }}</router-link>
      <span class="muted">{{ m.created_at }}</span>
    </div>
    <p><b>[{{ m.author }}]</b> <span v-if="m.kind === 'handoff'" class="badge">交接</span></p>
    <p style="white-space: pre-wrap;">{{ m.body }}</p>
  </div>
  <p v-if="!messages.length" class="muted">暂无消息</p>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiGet } from '../api'

const messages = ref<any[]>([])
const err = ref('')

async function load() {
  try {
    const tasks = await apiGet('/api/tasks?limit=50')
    const all: any[] = []
    for (const t of tasks) {
      const msgs = await apiGet(`/api/tasks/${t.task_id}/messages?limit=20`)
      for (const m of msgs) all.push({ ...m, task_title: t.title })
    }
    all.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    messages.value = all.slice(0, 100)
  } catch (e: any) {
    err.value = e.message
  }
}

onMounted(load)
</script>
