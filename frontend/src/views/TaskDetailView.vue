<template>
  <div v-if="err" class="err">{{ err }}</div>
  <div v-if="task" class="card">
    <h2>{{ task.title }}</h2>
    <p>
      <span class="badge" :class="task.status">{{ STATUS_LABEL[task.status] || task.status }}</span>
      <span class="badge" v-if="task.paused">已暂停</span>
      <span class="muted"> · 分配：{{ task.assigned_to }} · 优先级：{{ task.priority }}</span>
    </p>
    <p>{{ task.description }}</p>
    <div class="row">
      <button class="btn secondary" @click="act('pause')" :disabled="task.paused">暂停</button>
      <button class="btn secondary" @click="act('resume')" :disabled="!task.paused">继续</button>
      <button class="btn secondary" @click="handoff('gpt')">交给 GPT</button>
      <button class="btn secondary" @click="handoff('muse')">交给小七</button>
      <button class="btn" @click="act('retry')" v-if="task.status === 'failed'">重试</button>
      <button class="btn danger" @click="act('cancel')">取消</button>
    </div>
  </div>

  <div class="card" v-if="task">
    <h3>消息</h3>
    <div v-for="m in messages" :key="m.id" style="padding: 6px 0; border-bottom: 1px solid #f3f4f6;">
      <b>[{{ m.author }}]</b> <span class="muted">{{ m.created_at }}</span>
      <span v-if="m.kind === 'handoff'" class="badge">交接</span>
      <div style="white-space: pre-wrap;">{{ m.body }}</div>
    </div>
    <div v-if="!messages.length" class="muted">暂无消息</div>
    <textarea v-model="newMsg" rows="2" placeholder="写一条消息…"></textarea>
    <button class="btn" @click="sendMsg">发送</button>
  </div>

  <div class="card" v-if="task">
    <h3>文件</h3>
    <div v-for="a in artifacts" :key="a.id" class="row" style="justify-content: space-between; padding: 4px 0;">
      <span>{{ a.filename }} <span class="muted">({{ a.kind }} · {{ (a.size / 1024).toFixed(1) }} KB · {{ a.uploaded_by }})</span></span>
      <a :href="downloadUrl(task.task_id, a.id)" target="_blank">下载</a>
    </div>
    <div v-if="!artifacts.length" class="muted">暂无文件</div>
    <div class="row" style="margin-top: 10px;">
      <input type="file" ref="fileInput" style="flex:1" />
      <select v-model="upKind" style="max-width: 130px;">
        <option value="reference">参考文件</option>
        <option value="result">成果文件</option>
      </select>
      <button class="btn" @click="upload">上传</button>
    </div>
    <p class="muted">单个文件 ≤ 10 MB，单个任务文件总和 ≤ 50 MB。文件存在数据库里（免费套餐没有持久磁盘）。</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, apiGet, apiPost, downloadUrl, STATUS_LABEL } from '../api'

const route = useRoute()
const id = route.params.id as string
const task = ref<any>(null)
const messages = ref<any[]>([])
const artifacts = ref<any[]>([])
const err = ref('')
const newMsg = ref('')
const upKind = ref('reference')
const fileInput = ref<HTMLInputElement | null>(null)

async function load() {
  try {
    task.value = await apiGet(`/api/tasks/${id}`)
    messages.value = await apiGet(`/api/tasks/${id}/messages`)
    artifacts.value = await apiGet(`/api/tasks/${id}/artifacts`)
  } catch (e: any) {
    err.value = e.message
  }
}

async function act(action: string) {
  try {
    task.value = await apiPost(`/api/tasks/${id}/${action}`)
    await load()
  } catch (e: any) {
    err.value = e.message
  }
}

async function handoff(to: string) {
  try {
    task.value = await apiPost(`/api/tasks/${id}/handoff`, { to, note: `用户手动交给 ${to}` })
    await load()
  } catch (e: any) {
    err.value = e.message
  }
}

async function sendMsg() {
  if (!newMsg.value.trim()) return
  try {
    await apiPost(`/api/tasks/${id}/messages`, { author: 'user', body: newMsg.value })
    newMsg.value = ''
    await load()
  } catch (e: any) {
    err.value = e.message
  }
}

async function upload() {
  const f = fileInput.value?.files?.[0]
  if (!f) {
    err.value = '请先选择文件'
    return
  }
  const fd = new FormData()
  fd.append('file', f)
  fd.append('kind', upKind.value)
  fd.append('uploaded_by', 'user')
  try {
    const token = localStorage.getItem('hub_token')
    const res = await fetch(`/api/tasks/${id}/artifacts`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    })
    if (!res.ok) throw new Error((await res.json()).detail || `上传失败 ${res.status}`)
    await load()
  } catch (e: any) {
    err.value = e.message
  }
}

onMounted(() => {
  load()
  const t = setInterval(load, 10000)
  return () => clearInterval(t)
})
</script>
