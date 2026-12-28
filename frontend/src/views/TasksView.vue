<template>
  <h1>任务中心</h1>
  <div class="card">
    <h3>新建任务</h3>
    <label>标题</label>
    <input v-model="form.title" placeholder="任务标题" />
    <label>说明</label>
    <textarea v-model="form.description" rows="3" placeholder="任务目标、要求、注意事项"></textarea>
    <div class="row">
      <div style="flex:1"><label>优先级</label>
        <select v-model="form.priority">
          <option value="low">低</option><option value="normal">普通</option>
          <option value="high">高</option><option value="urgent">紧急</option>
        </select>
      </div>
      <div style="flex:1"><label>分配给</label>
        <select v-model="form.assigned_to">
          <option value="unassigned">未分配</option><option value="muse">小七</option>
          <option value="gpt">GPT</option><option value="user">用户</option>
        </select>
      </div>
    </div>
    <p v-if="err" class="err">{{ err }}</p>
    <button class="btn" :disabled="busy" @click="create">创建任务</button>
  </div>
  <div class="card">
    <div class="row">
      <select v-model="filterStatus" style="max-width: 180px;">
        <option value="">全部状态</option>
        <option v-for="(label, k) in STATUS_LABEL" :key="k" :value="k">{{ label }}</option>
      </select>
      <input v-model="q" placeholder="搜索标题/说明" style="max-width: 240px;" @keyup.enter="load" />
      <button class="btn secondary" @click="load">刷新</button>
    </div>
  </div>
  <div v-for="t in tasks" :key="t.task_id" class="card">
    <div class="row" style="justify-content: space-between;">
      <router-link :to="`/tasks/${t.task_id}`"><b>{{ t.title }}</b></router-link>
      <span class="badge" :class="t.status">{{ STATUS_LABEL[t.status] || t.status }}</span>
    </div>
    <p class="muted">{{ t.description?.slice(0, 120) }}</p>
    <p class="muted">分配：{{ t.assigned_to }} · 优先级：{{ t.priority }} · 更新：{{ t.updated_at }} {{ t.paused ? '· 已暂停' : '' }}</p>
  </div>
  <p v-if="!tasks.length" class="muted">暂无任务</p>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { apiGet, apiPost, STATUS_LABEL } from '../api'

const tasks = ref<any[]>([])
const err = ref('')
const busy = ref(false)
const filterStatus = ref('')
const q = ref('')
const form = ref({ title: '', description: '', priority: 'normal', assigned_to: 'unassigned' })

async function load() {
  try {
    const params = new URLSearchParams()
    if (filterStatus.value) params.set('status', filterStatus.value)
    if (q.value.trim()) params.set('q', q.value.trim())
    tasks.value = await apiGet(`/api/tasks?${params}`)
  } catch (e: any) {
    err.value = e.message
  }
}

async function create() {
  if (!form.value.title.trim()) {
    err.value = '请填写标题'
    return
  }
  err.value = ''
  busy.value = true
  try {
    await apiPost('/api/tasks', form.value)
    form.value = { title: '', description: '', priority: 'normal', assigned_to: 'unassigned' }
    await load()
  } catch (e: any) {
    err.value = e.message
  } finally {
    busy.value = false
  }
}

watch(filterStatus, load)
onMounted(load)
</script>
