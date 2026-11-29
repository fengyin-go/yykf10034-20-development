<template>
  <section class="handover-panel" data-testid="handover-panel">
    <header class="handover-head">
      <h3>库房交接办理台</h3>
      <button class="btn ghost" type="button" @click="load">刷新交接状态</button>
    </header>
    <p v-if="error" class="error-text">{{ error }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">可用库存</span>
        <strong class="stat-value">{{ overview?.stock['可用库存'] ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">等待验收</span>
        <strong class="stat-value">{{ overview?.waiting_acceptance.length ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">损坏冻结</span>
        <strong class="stat-value">{{ overview?.damaged_blocked.length ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">报损回条</span>
        <strong class="stat-value">{{ overview?.receipts.length ?? 0 }}</strong>
      </article>
    </div>

    <div class="handover-grid">
      <article class="handover-card ok" data-testid="signed-in">
        <h4>已签收入库（完好件）</h4>
        <p v-if="!overview?.signed_in.length" class="muted">暂无已签收器材</p>
        <ul v-else>
          <li v-for="item in overview.signed_in" :key="String(item.id)">
            {{ item.器材名称 }} <span class="muted">（{{ item.领用单号 || '无领用单' }}）</span>
          </li>
        </ul>
      </article>

      <article class="handover-card warn" data-testid="waiting-acceptance">
        <h4>仍在等待验收 / 库房未办结</h4>
        <p v-if="!overview?.waiting_acceptance.length" class="muted">当前没有待验收器材</p>
        <ul v-else>
          <li v-for="item in overview.waiting_acceptance" :key="String(item.id)">
            {{ item.器材名称 }}
            <span class="tag">{{ item.status }}</span>
            <span class="muted">单号 {{ item.领用单号 || '—' }}</span>
          </li>
        </ul>
      </article>

      <article class="handover-card danger" data-testid="damaged-blocked">
        <h4>已确认有损（不得释放）</h4>
        <p v-if="!overview?.damaged_blocked.length" class="muted">暂无损坏冻结器材</p>
        <ul v-else>
          <li v-for="item in overview.damaged_blocked" :key="String(item.id)">
            {{ item.器材名称 }}
            <span class="tag danger-tag">{{ item.status }}</span>
            <span class="muted">回条状态：{{ item.receipt_status || '—' }}</span>
          </li>
        </ul>
      </article>
    </div>

    <article class="handover-card" data-testid="open-orders">
      <h4>领用单办理进度</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>领用单号</th>
            <th>器材</th>
            <th>未办结项</th>
            <th>库房办理</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="order in overview?.open_orders ?? []" :key="order.领用单号">
            <td>{{ order.领用单号 }}</td>
            <td>{{ order.items.map((i) => i.器材名称).join('、') }}</td>
            <td>
              <span v-if="!order.open_items.length" class="muted">无</span>
              <span v-else>{{ order.open_items.map((i) => `${i.器材名称}（${i.status}）`).join('、') }}</span>
            </td>
            <td>
              <span :class="order.finished ? 'tag ok-tag' : 'tag warn-tag'">
                {{ order.finished ? '已结束' : '办理未结束' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </article>

    <article v-if="overview?.receipts.length" class="handover-card" data-testid="receipt-list">
      <h4>报损交接回条台账</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>回条编号</th>
            <th>领用单号</th>
            <th>器材</th>
            <th>报损数量</th>
            <th>送达次数</th>
            <th>签收状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="receipt in overview.receipts" :key="String(receipt.id)">
            <td>{{ receipt.回条编号 }}</td>
            <td>{{ receipt.领用单号 }}</td>
            <td>{{ receipt.器材名称 }}</td>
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
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchEquipmentHandover, type HandoverOverview } from '@/api/backend-service'

const overview = ref<HandoverOverview | null>(null)
const error = ref('')

async function load() {
  error.value = ''
  try {
    overview.value = await fetchEquipmentHandover()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '交接总览读取失败'
  }
}

defineExpose({ load })
onMounted(load)
</script>
