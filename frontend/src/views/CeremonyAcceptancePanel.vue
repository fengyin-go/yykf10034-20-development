<template>
  <section class="handover-panel" data-testid="acceptance-panel">
    <header class="handover-head">
      <h3>彩排物资验收台</h3>
      <div class="handover-actions">
        <select v-model.number="selectedId" data-testid="acceptance-select" @change="load">
          <option v-for="row in ceremonies" :key="String(row.id)" :value="Number(row.id)">
            #{{ row.id }} {{ row.仪式类型 }}（{{ row.举办日期 }}）
          </option>
        </select>
        <button class="btn ghost" type="button" @click="load">读取验收报告</button>
      </div>
    </header>
    <p v-if="error" class="error-text">{{ error }}</p>

    <template v-if="report">
      <div class="verdict-banner" :class="report.handover_ready ? 'ok' : 'warn'" data-testid="verdict">
        <strong>{{ report.verdict }}</strong>
        <span class="muted">
          有效设备 {{ report.valid_count }} / 需 {{ report.required_count }}
          <template v-if="report.shortfall">，缺额 {{ report.shortfall }} 件</template>
        </span>
      </div>

      <div class="handover-grid">
        <article class="handover-card ok">
          <h4>有效设备（可交班）</h4>
          <ul>
            <li v-for="item in report.valid_equipment" :key="`v-${String(item.id)}`">
              {{ item.器材名称 }}
              <span class="tag ok-tag">{{ item.status }}</span>
            </li>
            <li v-for="item in report.spare_equipment" :key="`s-${String(item.id)}`">
              {{ item.器材名称 }}
              <span class="tag">在库备件可补入</span>
            </li>
          </ul>
        </article>

        <article class="handover-card warn">
          <h4>可先领取 / 等待库房验收</h4>
          <p v-if="!report.can_take_now.length" class="muted">暂无待验收可接收器材</p>
          <ul v-else>
            <li v-for="item in report.can_take_now" :key="`t-${String(item.id)}`">
              {{ item.器材名称 }}
              <span class="tag warn-tag">待验收，可仪式接收先领</span>
            </li>
          </ul>
          <p v-if="report.open_warehouse.length" class="muted">
            库房未结束：{{ report.open_warehouse.map((i) => `${i.器材名称}（${i.status}）`).join('、') }}
          </p>
        </article>

        <article class="handover-card danger">
          <h4>损坏冻结（不能补足清单）</h4>
          <p v-if="!report.damaged_blocked.length" class="muted">无损坏件</p>
          <ul v-else>
            <li v-for="item in report.damaged_blocked" :key="`d-${String(item.id)}`">
              {{ item.器材名称 }}
              <span class="tag danger-tag">{{ item.status }}</span>
              <span class="muted">{{ item.损坏情况 }}</span>
            </li>
          </ul>
        </article>
      </div>

      <article class="handover-card" data-testid="acceptance-receipts">
        <h4>
          报损交接回条（{{ report.receipt_count }} 张，去重后报损 {{ report.unique_loss_count }} 件）
        </h4>
        <p v-if="!report.damage_receipts.length" class="muted">暂未关联回条</p>
        <table v-else class="data-table">
          <thead>
            <tr>
              <th>回条编号</th>
              <th>领用单号</th>
              <th>器材</th>
              <th>损坏情况</th>
              <th>报损数量</th>
              <th>送达次数</th>
              <th>签收状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="receipt in report.damage_receipts" :key="String(receipt.id ?? receipt.回条编号)">
              <td>{{ receipt.回条编号 }}</td>
              <td>{{ receipt.领用单号 }}</td>
              <td>{{ receipt.器材名称 }}</td>
              <td>{{ receipt.损坏情况 }}</td>
              <td>{{ receipt.报损数量 }}</td>
              <td>{{ receipt.送达次数 }}</td>
              <td>
                <span class="tag" :class="receipt.status === '已报损' ? 'danger-tag' : 'warn-tag'">
                  {{ receipt.签收状态 }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </article>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  fetchCeremonyAcceptance,
  listEntries,
  type AcceptanceReport,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const ceremonies = ref<EntryRow[]>([])
const selectedId = ref<number>(0)
const report = ref<AcceptanceReport | null>(null)
const error = ref('')

async function loadCeremonies() {
  const page = await listEntries('ceremony', {})
  ceremonies.value = page.items
  if (!selectedId.value && page.items.length) {
    const linked = page.items.find((row) => String(row.关联领用单号 ?? '') !== '')
    selectedId.value = Number((linked ?? page.items[0]).id)
  }
  if (selectedId.value) await load()
}

async function load() {
  if (!selectedId.value) return
  error.value = ''
  try {
    report.value = await fetchCeremonyAcceptance(selectedId.value)
  } catch (e) {
    report.value = null
    error.value = e instanceof Error ? e.message : '验收报告读取失败'
  }
}

onMounted(loadCeremonies)
</script>
