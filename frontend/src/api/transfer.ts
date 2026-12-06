/** 移库环境核验工作流接口封装：核验单、交接、冲突处置与补录测量。 */
import { request } from './client'
import { createEntry, runAction } from './backend-service'
import type { ActionResult, EntryRow } from '@/data/types'

export type TransferOrder = {
  id: number
  status: string
  [key: string]: any
}

export type TransferResult = {
  ok: boolean
  message: string
  entry?: TransferOrder | null
  duplicated?: boolean
}

export type WarehouseBoard = {
  库房编号: string
  环境资格: string
  阈值: {
    温度下限: number
    温度上限: number
    湿度下限: number
    湿度上限: number
    阈值来源?: string
    库房管理员?: string
  }
  latest?: {
    id: number
    测量时间: string
    录入时间: string
    温度: number | null
    湿度: number | null
  } | null
  evaluation?: { 正常: boolean; 越界项: string[] } | null
}

export type HandoverItem = {
  id: number
  单号: string
  古籍编号: string
  书名: string
  原库房: string
  拟移入库房: string
  status: string
  当前处置: string
  交接位置: string
  交接时间: string
  经办责任: { 移出经办人: string; 转运经办人: string; 接收管理员: string }
  处置方式: string
  保管责任人: string
  冲突: any
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const data = await response.json()
      detail = data.detail || data.message || detail
    } catch {
      /* 忽略非 JSON 错误体 */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(data?.detail || data?.message || `接口返回 ${response.status}`)
  }
  return data as T
}

export const transferApi = {
  warehouses: () => getJson<{ items: WarehouseBoard[]; total: number }>('/api/transfer/warehouses'),
  handovers: () => getJson<{ items: HandoverItem[]; total: number }>('/api/transfer/handovers'),
  list: () => getJson<{ items: TransferOrder[]; total: number }>('/api/transfer/applications?size=200'),
  detail: (id: number) => getJson<TransferOrder>(`/api/transfer/applications/${id}`),
  create: (values: Record<string, string>) =>
    postJson<TransferResult>('/api/transfer/applications', { values }),
  verify: (id: number, values: Record<string, string> = {}) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/verify`, { values }),
  handover: (id: number, values: Record<string, string>) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/handover`, { values }),
  warehouseIn: (id: number, values: Record<string, string> = {}) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/warehouse-in`, { values }),
  hold: (id: number, values: Record<string, string> = {}) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/hold`, { values }),
  recheck: (id: number, values: Record<string, string>) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/recheck`, { values }),
  returnOrder: (id: number, values: Record<string, string> = {}) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/return`, { values }),
  cancel: (id: number, values: Record<string, string> = {}) =>
    postJson<TransferResult>(`/api/transfer/applications/${id}/cancel`, { values }),
  /** 补录温湿度测量（通用模块接口），返回带 entry 的完整结果。 */
  createTemp: (values: Record<string, string>) =>
    createEntry('temp_monitor', values) as Promise<ActionResult & { entry?: EntryRow }>,
  runTempAction: (id: number, action: string) => runAction('temp_monitor', id, action),
  confirmedBooks: () =>
    getJson<{ items: { 馆藏编号?: string; 书名?: string }[] }>('/api/cross/books/confirmed'),
  tempRows: () =>
    getJson<{ items: EntryRow[]; total: number }>('/api/temp_monitor?size=200'),
}
