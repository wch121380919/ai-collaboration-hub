<template>
  <div class="card" style="max-width: 420px; margin: 40px auto;">
    <h2>登录协作中枢</h2>
    <p class="muted">不开放公开注册，请使用管理员账号。</p>
    <label>用户名</label>
    <input v-model="username" placeholder="admin" @keyup.enter="doLogin" />
    <label>密码</label>
    <input v-model="password" type="password" placeholder="密码" @keyup.enter="doLogin" />
    <p v-if="err" class="err">{{ err }}</p>
    <button class="btn" :disabled="busy" @click="doLogin">{{ busy ? '登录中…' : '登录' }}</button>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { login } from '../api'

const router = useRouter()
const username = ref('')
const password = ref('')
const err = ref('')
const busy = ref(false)

async function doLogin() {
  err.value = ''
  busy.value = true
  try {
    await login(username.value.trim(), password.value)
    router.push('/')
  } catch (e: any) {
    err.value = e.message || '登录失败'
  } finally {
    busy.value = false
  }
}
</script>
