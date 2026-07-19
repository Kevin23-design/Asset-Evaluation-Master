import type { Task } from './types'

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(body.detail || '请求失败')
  }
  return response.json() as Promise<T>
}

export const api = {
  listTasks: () => request<{ items: Task[] }>('/api/tasks'),
  getTask: (id: string) => request<Task>(`/api/tasks/${id}`),
  createTask: (form: FormData) => request<{ task_id: string }>('/api/tasks', { method: 'POST', body: form }),
  retryTask: (id: string) => request(`/api/tasks/${id}/retry`, { method: 'POST' }),
  saveValuation: (taskId: string, imageId: string, price: number | null, note: string) =>
    request(`/api/tasks/${taskId}/images/${imageId}/valuation`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ price, note }),
    }),
  searchOfficialPrice: (taskId: string, imageId: string, body: Record<string, string>) =>
    request(`/api/tasks/${taskId}/images/${imageId}/official-price-searches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  selectOfficialPrice: (taskId: string, imageId: string, runId: string) =>
    request(`/api/tasks/${taskId}/images/${imageId}/official-price-searches/${runId}/select`, { method: 'PATCH' }),
}
