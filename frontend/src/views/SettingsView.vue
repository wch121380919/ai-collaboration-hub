<template>
  <h1>系统设置</h1>
  <div class="card">
    <h3>连接状态</h3>
    <p v-if="status">后端：<span class="badge">正常</span> · 数据库：{{ status.database }}（{{ status.database_size_bytes ? Math.round(status.database_size_bytes / 1024 / 1024) + ' MB' : '未知' }}）· 运行 {{ Math.round(status.uptime_seconds / 60) }} 分钟</p>
    <p v-if="status">Muse Agent 在线：{{ status.agents_online.length }} 个</p>
    <p class="muted">MCP（GPT）状态：待用户验证，见 docs/GPT_MCP.md。注意：ChatGPT 自定义 MCP 服务器按 OpenAI 帮助中心（2026 年 12 月）只对 Business / Enterprise / Edu 工作区开放，个人账号可能无法添加。</p>
    <p v-if="err" class="err">{{ err }}</p>
    <button class="btn secondary" @click="load">刷新状态</button>
  </div>
  <div class="card">
    <h3>备份</h3>
    <p class="muted">免费 PostgreSQL 在创建 30 天后过期。每天自动备份由用户电脑上的 Muse Agent 在凌晨 3 点执行，备份文件存在用户电脑上（agent-work/backups/）。也可以在这里手动下载一份。</p>
    <button class="btn" :disabled="backupBusy" @click="doBackup">{{ backupBusy ? '备份中…' : '立即下载备份' }}</button>
    <p v-if="backupMsg" class="muted">{{ backupMsg }}</p>
  </div>
  <div class="card">
    <h3>手机安装</h3>
    <p class="muted">本网页是 PWA：手机浏览器打开后选择「添加到主屏幕」，即可像 App 一样使用，电脑和手机用同一账号、同一份任务数据。</p>
  </div>
  <div class="card">
    <h3>最近操作日志</h3>
    <div v-for="a in audit" :key="a.id" class="muted" style="padding: 3px 0;">
      {{ a.created_at }} · {{ a.actor }} · {{ a.action }} <span v-if="a.task_id">· {{ a.task_id.slice(0, 8) }}</span>
    </div>
    <p v-if="!audit.length" class="muted">暂无记录</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, apiGet } from '../api'

const status = ref<any>(null)
const audit = ref<any[]>([])
const err = ref('')
const backupBusy = ref(false)
const backupMsg = ref('')

async function load() {
  try {
    status.value = await apiGet('/api/admin/status')
    audit.value = await apiGet('/api/admin/audit?limit=50')
  } catch (e: any) {
    err.value = e.message
  }
}

async function doBackup() {
  backupBusy.value = true
  backupMsg.value = ''
  try {
    const token = localStorage.getItem('hub_token')
    const res = await fetch('/api/admin/backup', {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) throw new Error(`备份失败 ${res.status}`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `hub-backup-${new Date().toISOString().slice(0, 10)}.sql`
    a.click()
    URL.revokeObjectURL(url)
    backupMsg.value = `已下载备份（${(blob.size / 1024).toFixed(0)} KB），请妥善保存。`
  } catch (e: any) {
    err.value = e.message
  } finally {
    backupBusy.value = false
  }
}

onMounted(load)
</script>
