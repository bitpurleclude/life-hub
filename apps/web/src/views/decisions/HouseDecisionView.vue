<script setup lang="ts">
import { computed } from 'vue'
import PageFrame from '@/framework/components/PageFrame.vue'
import HouseScenarioBar from '@/components/house/HouseScenarioBar.vue'
import HouseScenarioModal from '@/components/house/HouseScenarioModal.vue'
import HouseKpiStrip from '@/components/house/HouseKpiStrip.vue'
import HouseParamsWorkbench from '@/components/house/HouseParamsWorkbench.vue'
import HouseTimelinePanel from '@/components/house/HouseTimelinePanel.vue'
import CarHouseImpactPanel from '@/components/house/CarHouseImpactPanel.vue'
import HouseCashflowTable from '@/components/house/HouseCashflowTable.vue'
import { useHouseWorkspace } from '@/composables/useHouseWorkspace'

const {
  cashflowBasis,
  selectedScenarioId,
  tableDensity,
  carDownPayment,
  carPlan,
  carFinanceMode,
  carFinanceOverrides,
  draft,
  dirty,
  isCustomScenario,
  editableCostItems,
  notice,
  modalOpen,
  modalMode,
  modalTarget,
  modalError,
  scenariosData,
  activeResult,
  carHouseData,
  isInitialLoading,
  initialError,
  isHouseUpdating,
  isCarHouseUpdating,
  isCarHouseLoading,
  isSavingScenario,
  selectScenario,
  setBasis,
  setTableDensity,
  updateField,
  setPriceAndSync,
  setDownRatio,
  toggleCostItem,
  updateCostItemAmount,
  toggleCostItemAuto,
  addCostItem,
  removeCostItem,
  resetToDefaults,
  setCarDownPayment,
  setCarPlan,
  setCarFinanceMode,
  setCarFinanceOverride,
  resetCarFinanceOverrides,
  openCreateScenarioModal,
  openSaveAsScenarioModal,
  openEditScenarioModal,
  closeScenarioModal,
  submitScenarioModal,
  saveCurrentCustomScenario,
  removeCustomScenario,
  dismissNotice,
  refetchAll,
} = useHouseWorkspace()

const totalLoanAmount = computed(() =>
  (activeResult.value?.loans ?? []).reduce((sum, l) => sum + l.principalYuan, 0),
)

const pageSubtitle = computed(() => {
  const res = activeResult.value
  if (!res) return '正在加载房产测算模型…'
  const basisLabel = res.baseline?.basisLabel ?? '实时测算'
  return `当前方案：${res.inputs.scenarioName ?? '自定义测算'} · ${basisLabel} · 口径起点 ${res.inputs.startDate}`
})
</script>

<template>
  <PageFrame
    eyebrow="房产台 · 购房测算"
    title="购房测算"
    :subtitle="pageSubtitle"
    :loading="isInitialLoading"
    :error="initialError"
    :notice="notice"
    @retry="refetchAll"
    @dismiss-notice="dismissNotice"
  >
    <template v-if="activeResult">
      <!-- 0. 预设方案 + 自建方案管理 + 资金口径切换 -->
      <HouseScenarioBar
        v-if="scenariosData && scenariosData.scenarios.length > 0"
        :scenarios="scenariosData.scenarios"
        :selected-scenario-id="selectedScenarioId"
        :as-of="scenariosData.asOf"
        :basis="cashflowBasis"
        :baseline="activeResult.baseline"
        :is-updating="isHouseUpdating"
        @select-scenario="selectScenario"
        @update:basis="setBasis"
        @create-scenario="openCreateScenarioModal"
        @edit-scenario="openEditScenarioModal"
        @delete-scenario="removeCustomScenario"
      />

      <!-- 1. 核心测算结论 KPI（保帧局部刷新） -->
      <HouseKpiStrip
        :affordable-now="activeResult.affordableNow"
        :months-to-ready="activeResult.monthsToReady"
        :ready-month="activeResult.readyMonth"
        :total-need-yuan="activeResult.totalNeedYuan"
        :cash-needed-yuan="activeResult.cashNeededYuan"
        :fund-balance-at-ready-yuan="activeResult.fundBalanceAtReadyYuan"
        :monthly-payment-yuan="activeResult.monthlyPaymentYuan"
        :monthly-payment-after-fund-yuan="activeResult.monthlyPaymentAfterFundYuan"
        :total-loan-amount="totalLoanAmount"
        :total-interest-yuan="activeResult.totalInterestYuan"
        :last-month-payment-yuan="activeResult.lastMonthPaymentYuan"
        :is-updating="isHouseUpdating"
      />

      <!-- 2. 实时参数工作台（永不卸载） + ECharts 资金与公积金叠加曲线 -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <HouseParamsWorkbench
          class="lg:col-span-5"
          :draft="draft"
          :cost-items="activeResult.inputs.costItems"
          :editable-cost-items="editableCostItems"
          :other-costs-yuan="activeResult.otherCostsYuan"
          :policy="activeResult.policy"
          :baseline="activeResult.baseline"
          :is-dirty="dirty"
          :is-updating="isHouseUpdating"
          :is-custom-scenario="isCustomScenario"
          :is-saving-scenario="isSavingScenario"
          @update-field="updateField"
          @set-price-and-sync="setPriceAndSync"
          @set-down-ratio="setDownRatio"
          @toggle-cost-item="toggleCostItem"
          @update-cost-item-amount="updateCostItemAmount"
          @toggle-cost-item-auto="toggleCostItemAuto"
          @add-cost-item="addCostItem"
          @remove-cost-item="removeCostItem"
          @save-as-scenario="openSaveAsScenarioModal"
          @save-current-scenario="saveCurrentCustomScenario"
          @reset="resetToDefaults"
        />

        <HouseTimelinePanel
          class="lg:col-span-7"
          :down-yuan="activeResult.inputs.downYuan"
          :other-costs-yuan="activeResult.otherCostsYuan"
          :total-need-yuan="activeResult.totalNeedYuan"
          :timeline="activeResult.timeline"
          :loans="activeResult.loans"
          :is-updating="isHouseUpdating"
        />
      </div>

      <!-- 3. 车房联动测算（全参数透传 + 原地购车首付/补贴/金融方案切换） -->
      <CarHouseImpactPanel
        :plan="carHouseData"
        :down-payment="carDownPayment"
        :plan-id="carPlan"
        :finance-mode="carFinanceMode"
        :finance-overrides="carFinanceOverrides"
        :is-updating="isCarHouseUpdating"
        :is-loading="isCarHouseLoading && !carHouseData"
        @update:down-payment="setCarDownPayment"
        @update:plan-id="setCarPlan"
        @update:finance-mode="setCarFinanceMode"
        @select-car-finance="setCarFinanceOverride"
        @reset-finance-overrides="resetCarFinanceOverrides"
      />

      <!-- 4. 逐月现金流时间表（密度切换独立重绘） -->
      <HouseCashflowTable
        :timeline="activeResult.timeline"
        :density="tableDensity"
        :is-updating="isHouseUpdating"
        @update:density="setTableDensity"
      />

      <!-- 5. 新建 / 另存 / 编辑自建方案弹窗 -->
      <HouseScenarioModal
        :open="modalOpen"
        :mode="modalMode"
        :initial-name="
          modalMode === 'edit'
            ? (modalTarget?.name ?? '')
            : modalMode === 'saveAs'
              ? `${modalTarget?.name ?? '自定义方案'} · 副本`
              : ''
        "
        :initial-note="modalTarget?.note ?? ''"
        :is-saving="isSavingScenario"
        :error-message="modalError"
        @close="closeScenarioModal"
        @submit="submitScenarioModal"
      />
    </template>
  </PageFrame>
</template>
