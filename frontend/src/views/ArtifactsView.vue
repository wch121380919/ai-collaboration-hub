<template>
  <h1>成果中心</h1>
  <p class="muted">所有任务的成果文件和参考文件，可下载。文件存在数据库里。</p>
  <div v-if="err" class="err">{{ err }}</div>
  <div v-for="a in artifacts" :key="a.id" class="card">
    <div class="row" style="justify-content: space-between;">
      <span><b>{{ a.filename }}</b> <span class="badge">{{ a.kind === 'result' ? '成果' : '参考' }}</span></span>
      <a :href="downloadUrl(a.task_id, a.id)" target="_blank">下载</a>
    </div>
    <p class="muted">
      任务：<router-link :to="`/tasks/${a.task_id}`">{{ a.task_title }}</router-link>
      · {{ (a.size / 1024).toFixed(1) }} KB · {{ a.uploaded_by }} · {{ a.created_at }}
      <br />SHA-256：{{ a.sha256 }}
    </p>
  </div>
  <p v-if="!artifacts.length" class="muted">暂无文件</p>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiGet, downloadUrl } from '../api'

const artifacts = ref<any[]>([])
const err = ref('')

async function load() {
  try {
    const tasks = await apiGet('/api/tasks?limit=50')
    const all: any[] = []
    for (const t of tasks) {
      const arts = await apiGet(`/api/tasks/${t.task_id}/artifacts`)
      for (const a of arts) all.push({ ...a, task_title: t.title })
    }
    all.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    artifacts.value = all
  } catch (e: any) {
    err.value = e.message
  }
}

onMounted(load)
</script>
