/** API client: JWT in localStorage, JSON fetch, WebSocket notifications. */
const TOKEN_KEY = 'hub_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}
export function setToken(t: string | null) {
  if (t) localStorage.setItem(TOKEN_KEY, t)
  else localStorage.removeItem(TOKEN_KEY)
}
export function isLoggedIn(): boolean {
  return !!getToken()
}

export async function api(path: string, init: RequestInit = {}): Promise<any> {
  const headers: Record<string, string> = { ...(init.headers as any) }
  const token = getToken()
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (init.body && typeof init.body === 'string') {
    headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(path, { ...init, headers })
  if (res.status === 401) {
    setToken(null)
    location.hash = '#/login'
    throw new Error('未登录或登录已过期')
  }
  const text = await res.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) throw new Error((data && data.detail) || `请求失败 ${res.status}`)
  return data
}

export const apiGet = (p: string) => api(p)
export const apiPost = (p: string, body?: any) =>
  api(p, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })
export const apiPatch = (p: string, body: any) =>
  api(p, { method: 'PATCH', body: JSON.stringify(body) })

export async function login(username: string, password: string): Promise<void> {
  const data = await api('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  setToken(data.access_token)
}

/** WebSocket live notifications. Reconnects automatically. */
export function connectNotifications(onEvent: (ev: any) => void): () => void {
  let ws: WebSocket | null = null
  let closed = false
  let timer: any = null
  const open = () => {
    if (closed) return
    const token = getToken()
    if (!token) return
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${proto}://${location.host}/ws/notifications?token=${token}`)
    ws.onmessage = (e) => {
      try {
        onEvent(JSON.parse(e.data))
      } catch {
        /* ignore */
      }
    }
    ws.onclose = () => {
      if (!closed) timer = setTimeout(open, 5000)
    }
    ws.onerror = () => ws?.close()
  }
  open()
  const ping = setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send('ping')
  }, 30000)
  return () => {
    closed = true
    clearTimeout(timer)
    clearInterval(ping)
    ws?.close()
  }
}

export function downloadUrl(taskId: string, artifactId: string): string {
  return `/api/tasks/${taskId}/artifacts/${artifactId}/download`
}

export const STATUS_LABEL: Record<string, string> = {
  pending: '等待处理',
  claimed: '已领取',
  working: '执行中',
  waiting_gpt: '等待 GPT',
  waiting_muse: '等待小七',
  review: '等待审核',
  completed: '完成',
  failed: '失败',
}
