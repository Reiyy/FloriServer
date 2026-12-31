<template>
  <div>
    <div class="toolbar">
      <div class="toolbar-left">
        <el-radio-group v-model="promoFilter.status" size="small">
          <el-radio-button value="all">全部 ({{ promos.length }})</el-radio-button>
          <el-radio-button value="discounted">折扣中 ({{ discountedCount }})</el-radio-button>
          <el-radio-button value="free">限时免费 ({{ freeCount }})</el-radio-button>
          <el-radio-button value="retired">已下架 ({{ retiredCount }})</el-radio-button>
        </el-radio-group>

        <el-select v-model="promoFilter.category" size="small" style="width: 115px">
          <el-option label="全部分类" value="all" />
          <el-option label="曲包" value="pack" />
          <el-option label="单曲" value="single" />
          <el-option label="合集" value="bundle" />
          <el-option label="角色" value="character" />
        </el-select>

        <el-input
          v-model="promoFilter.keyword"
          size="small"
          clearable
          placeholder="搜索商品名称或 SID"
          style="width: 215px"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>
      </div>

      <div class="toolbar-right">
        <el-button
          size="small"
          type="success"
          :disabled="selectedPromoSids.length === 0"
          @click="openBatchPromoDialog('set_free')"
        >
          批量限免 ({{ selectedPromoSids.length }})
        </el-button>
        <el-button
          size="small"
          type="primary"
          plain
          :disabled="selectedPromoSids.length === 0"
          @click="openBatchPromoDialog('set_percent')"
        >
          批量打折 / 改期
        </el-button>
        <el-button
          size="small"
          type="warning"
          plain
          :disabled="selectedPromoSids.length === 0"
          @click="quickPromoAction(selectedPromoSids, 'clear_discount')"
        >
          恢复原价
        </el-button>
      </div>
    </div>

    <el-table
      :data="filteredPromos"
      stripe
      style="width: 100%"
      max-height="540"
      @selection-change="onPromoSelectionChange"
    >
      <el-table-column type="selection" width="44" />
      <el-table-column label="商品" min-width="260">
        <template #default="{ row }">
          <div class="pack-cell">
            <AssetThumb :src="row.icon_url" :alt="row.name" :fallback="row.name" :width="40" :height="40" tone="dark" />
            <div class="pack-cell-meta">
              <div class="pack-name">{{ row.name }}</div>
              <div class="mono sub-sid">{{ row.item_sid }}</div>
            </div>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="原价 / 现价" width="175">
        <template #default="{ row }">
          <span v-if="row.has_discount && row.current_price === 0" class="price-free">
            限免 0 星钻 <s class="muted-s">{{ row.base_price }}</s>
          </span>
          <span v-else-if="row.has_discount" class="price-disc">
            {{ row.current_price }} 星钻 <s class="muted-s">{{ row.base_price }}</s>
          </span>
          <span v-else>{{ row.base_price }} 星钻</span>
        </template>
      </el-table-column>
      <el-table-column label="促销截止时间 (UTC+8)" width="180">
        <template #default="{ row }">
          <span v-if="!row.discount_end_time || row.discounted_price < 0" class="muted-txt">—</span>
          <el-tag v-else-if="String(row.discount_end_time).startsWith('9999-12-31')" size="small" type="info" effect="plain">
            常驻折扣
          </el-tag>
          <span v-else class="mono" style="font-size: 12px">{{ formatIsoShort(row.discount_end_time) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag v-if="row.is_retired" size="small" type="danger">已下架</el-tag>
          <el-tag v-else-if="row.has_discount && row.current_price === 0" size="small" type="success" effect="dark">限免</el-tag>
          <el-tag v-else-if="row.has_discount" size="small" type="warning">特惠</el-tag>
          <el-tag v-else size="small" type="info" effect="plain">正常</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="快捷操作" width="200" align="right" fixed="right">
        <template #default="{ row }">
          <el-button size="small" type="success" link @click="quickPromoAction([row.item_sid], 'set_free')">限免</el-button>
          <el-button size="small" type="primary" link @click="openSingleDiscount(row)">设价</el-button>
          <el-button
            v-if="row.discounted_price >= 0"
            size="small"
            type="warning"
            link
            @click="quickPromoAction([row.item_sid], 'clear_discount')"
          >
            原价
          </el-button>
          <el-button
            size="small"
            :type="row.is_retired ? 'primary' : 'danger'"
            link
            @click="toggleRetire(row)"
          >
            {{ row.is_retired ? '上架' : '下架' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="promoDialogVisible" title="设置限时折扣 / 限免" width="500px">
      <el-form label-width="125px" size="small">
        <el-form-item v-if="promoSingleItem" label="目标商品">
          <div>
            <strong>{{ promoSingleItem.name }}</strong>
            <span class="muted-txt" style="margin-left: 8px">（原价 {{ promoSingleItem.base_price }} 星钻）</span>
          </div>
        </el-form-item>
        <el-form-item v-else label="批量目标">
          <span class="mono">已选中 {{ promoForm.sids.length }} 项商品</span>
        </el-form-item>

        <el-form-item label="操作方式">
          <el-radio-group v-model="promoForm.action">
            <el-radio-button value="set_percent">按折扣比例</el-radio-button>
            <el-radio-button value="set_price">指定折后价</el-radio-button>
            <el-radio-button value="set_free">限时免费 (0)</el-radio-button>
            <el-radio-button value="extend_time">仅顺延截止时间</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <el-form-item v-if="promoForm.action === 'set_percent'" label="折扣比例 (%)">
          <div class="inline-row">
            <el-input-number v-model="promoForm.discount_percent" :min="1" :max="99" :step="5" />
            <span class="muted-txt">
              （{{ (promoForm.discount_percent / 10).toFixed(1).replace(/\.0$/, '') }} 折
              <template v-if="promoSingleItem">
                → {{ Math.round((promoSingleItem.base_price * promoForm.discount_percent) / 100) }} 星钻
              </template>
              ）
            </span>
          </div>
        </el-form-item>

        <el-form-item v-if="promoForm.action === 'set_price'" label="折后价格 (星钻)">
          <el-input-number v-model="promoForm.discounted_price" :min="0" :step="50" />
          <span
            v-if="promoSingleItem && promoForm.discounted_price > promoSingleItem.base_price"
            class="warn-inline"
            style="margin-left: 8px"
          >
            高于原价 {{ promoSingleItem.base_price }} 星钻
          </span>
        </el-form-item>

        <template v-if="promoForm.action !== 'extend_time'">
          <el-form-item label="有效期">
            <el-checkbox v-model="promoForm.permanent">设为常驻折扣 (9999-12-31)</el-checkbox>
          </el-form-item>
        </template>
        <el-alert
          v-else
          type="info"
          :closable="false"
          style="margin-bottom: 12px"
          :title="`所选 ${promoForm.sids.length} 项中有 ${selectedDiscountedCount} 项处于折扣/限免状态，其余原价商品将跳过。`"
        />

        <el-form-item v-if="!promoForm.permanent" label="持续天数">
          <el-input-number v-model="promoForm.duration_days" :min="1" :max="3650" />
          <span class="muted-txt" style="margin-left: 8px">（自当前服务端时间起算）</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="promoDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingPromo" @click="submitPromoDialog">确认下发</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import { adminApi, type EventPromoItem, type EventsOverview } from '@/api/admin'
import { formatIsoShort } from '@/utils/time'

const props = defineProps<{
  promos: EventPromoItem[]
}>()

const emit = defineEmits<{
  updated: [data: EventsOverview]
}>()

const savingPromo = ref(false)
const promoFilter = reactive({ status: 'all', category: 'all', keyword: '' })
const selectedPromoSids = ref<string[]>([])
const promoDialogVisible = ref(false)
const promoSingleItem = ref<EventPromoItem | null>(null)
const promoForm = reactive<{
  sids: string[]
  action: 'set_percent' | 'set_price' | 'set_free' | 'extend_time'
  discount_percent: number
  discounted_price: number
  duration_days: number
  permanent: boolean
}>({
  sids: [],
  action: 'set_percent',
  discount_percent: 50,
  discounted_price: 300,
  duration_days: 14,
  permanent: false,
})

const discountedCount = computed(
  () => props.promos.filter((p) => p.has_discount && p.current_price > 0).length,
)
const freeCount = computed(
  () => props.promos.filter((p) => p.has_discount && p.current_price === 0).length,
)
const retiredCount = computed(() => props.promos.filter((p) => p.is_retired).length)

const filteredPromos = computed(() => {
  const kw = promoFilter.keyword.trim().toLowerCase()
  return props.promos.filter((p) => {
    if (promoFilter.status === 'discounted' && !(p.has_discount && p.current_price > 0)) return false
    if (promoFilter.status === 'free' && !(p.has_discount && p.current_price === 0)) return false
    if (promoFilter.status === 'retired' && !p.is_retired) return false
    if (promoFilter.category !== 'all' && p.category !== promoFilter.category) return false
    if (kw && !p.item_sid.toLowerCase().includes(kw) && !p.name.toLowerCase().includes(kw)) return false
    return true
  })
})

const selectedDiscountedCount = computed(() => {
  return promoForm.sids.filter((sid) => {
    const found = props.promos.find((p) => p.item_sid === sid)
    return found && found.discounted_price >= 0
  }).length
})

function onPromoSelectionChange(rows: EventPromoItem[]) {
  selectedPromoSids.value = rows.map((r) => r.item_sid)
}

async function quickPromoAction(
  sids: string[],
  action: 'set_free' | 'clear_discount' | 'set_retired',
  isRetired?: boolean,
) {
  try {
    const data = await adminApi.batchUpdatePromos({
      item_sids: sids,
      action,
      duration_days: 14,
      is_retired: isRetired ?? null,
    })
    emit('updated', data)
    ElMessage.success(`已更新 ${sids.length} 项商店配置`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

function toggleRetire(row: EventPromoItem) {
  quickPromoAction([row.item_sid], 'set_retired', !row.is_retired)
}

function openBatchPromoDialog(defaultAction: 'set_percent' | 'set_free' = 'set_percent') {
  promoSingleItem.value = null
  promoForm.sids = [...selectedPromoSids.value]
  promoForm.action = defaultAction
  promoForm.discount_percent = 50
  promoForm.discounted_price = 300
  promoForm.duration_days = 14
  promoForm.permanent = false
  promoDialogVisible.value = true
}

function openSingleDiscount(row: EventPromoItem) {
  promoSingleItem.value = row
  promoForm.sids = [row.item_sid]
  promoForm.action = 'set_price'
  promoForm.discount_percent = 50
  promoForm.discounted_price = row.discounted_price >= 0 ? row.discounted_price : Math.floor(row.base_price / 2)
  promoForm.duration_days = 14
  promoForm.permanent = String(row.discount_end_time || '').startsWith('9999-12-31')
  promoDialogVisible.value = true
}

async function submitPromoDialog() {
  savingPromo.value = true
  try {
    const sids = promoForm.sids
    const skipped = sids.length - selectedDiscountedCount.value
    const apiAction =
      promoForm.action === 'set_percent' || promoForm.action === 'set_price'
        ? 'set_discount'
        : promoForm.action

    const data = await adminApi.batchUpdatePromos({
      item_sids: sids,
      action: apiAction,
      discount_percent: promoForm.action === 'set_percent' ? promoForm.discount_percent : null,
      discounted_price: promoForm.action === 'set_price' ? promoForm.discounted_price : null,
      duration_days: promoForm.permanent ? null : promoForm.duration_days,
      permanent: promoForm.action === 'extend_time' ? false : promoForm.permanent,
    })
    promoDialogVisible.value = false
    emit('updated', data)

    if (promoForm.action === 'extend_time') {
      if (selectedDiscountedCount.value === 0) {
        ElMessage.warning('所选商品均为原价商品，未发生顺延')
      } else if (skipped > 0) {
        ElMessage.success(`已顺延 ${selectedDiscountedCount.value} 项折扣商品（跳过 ${skipped} 项原价商品）`)
      } else {
        ElMessage.success(`已顺延 ${selectedDiscountedCount.value} 项商品的促销截止时间`)
      }
    } else {
      ElMessage.success('促销配置已生效')
    }
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingPromo.value = false
  }
}
</script>

<style scoped>
.warn-inline {
  color: #dc2626;
  font-weight: 600;
}

.price-free {
  color: #16a34a;
  font-weight: 700;
}

.price-disc {
  color: #ea580c;
  font-weight: 700;
}

.muted-s {
  color: #94a3b8;
  font-weight: 400;
  margin-left: 4px;
}
</style>
