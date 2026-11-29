import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export async function fetchCrossModuleSnapshot(): Promise<any> {
  const response = await request('/api/_cross/snapshot')
  if (!response.ok) throw new Error('跨模块快照读取失败')
  return await response.json()
}

export async function executeDataFlow(
  flowName: string,
  params: string | null = null,
): Promise<any> {
  const response = await request('/api/_cross/dataflow', {
    method: 'POST',
    body: JSON.stringify({ action: flowName, remark: params || '' }),
  })
  return await response.json()
}

export type HandoverOverview = {
  stock: Record<string, number>
  items: Array<Record<string, string | number | boolean | null>>
  receipts: Array<Record<string, string | number>>
  open_orders: Array<{
    领用单号: string
    finished: boolean
    items: Array<Record<string, string | number | boolean | null>>
    open_items: Array<Record<string, string | number | boolean | null>>
  }>
  signed_in: Array<Record<string, string | number | boolean | null>>
  waiting_acceptance: Array<Record<string, string | number | boolean | null>>
  damaged_blocked: Array<Record<string, string | number | boolean | null>>
}

export async function fetchEquipmentHandover(): Promise<HandoverOverview> {
  const response = await request('/api/equipment/handover')
  if (!response.ok) throw new Error('库房交接总览读取失败')
  return await response.json()
}

export type AcceptanceReport = {
  order_no: string
  required_count: number
  valid_count: number
  shortfall: number
  handover_ready: boolean
  verdict: string
  valid_equipment: Array<Record<string, string | number>>
  spare_equipment: Array<Record<string, string | number>>
  waiting_acceptance: Array<Record<string, string | number>>
  damaged_blocked: Array<Record<string, string | number>>
  can_take_now: Array<Record<string, string | number>>
  open_warehouse: Array<Record<string, string | number>>
  damage_receipts: Array<Record<string, string | number>>
  receipt_count: number
  unique_loss_count: number
}

export async function fetchCeremonyAcceptance(ceremonyId: number): Promise<AcceptanceReport> {
  const response = await request(`/api/ceremony/${ceremonyId}/acceptance`)
  if (!response.ok) throw new Error('仪式物资验收报告读取失败')
  return await response.json()
}
