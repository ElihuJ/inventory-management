<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t("restocking.title") }}</h2>
      <p>{{ t("restocking.description") }}</p>
    </div>

    <div class="card budget-card">
      <div class="budget-header">
        <label for="budget-slider" class="budget-label">{{
          t("restocking.budgetLabel")
        }}</label>
        <span class="budget-value"
          >{{ currencySymbol }}{{ budget.toLocaleString() }}</span
        >
      </div>
      <input
        id="budget-slider"
        v-model.number="budget"
        type="range"
        min="0"
        :max="budgetMax"
        step="500"
        class="budget-slider"
      />
      <p class="budget-hint">{{ t("restocking.budgetHint") }}</p>
    </div>

    <div v-if="successMessage" class="success-banner">
      <div class="success-title">{{ t("restocking.successTitle") }}</div>
      <div class="success-body">{{ successMessage }}</div>
    </div>

    <div v-if="loading" class="loading">{{ t("common.loading") }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t("restocking.totalCost") }}</div>
          <div class="stat-value">
            {{ currencySymbol }}{{ totalCost.toLocaleString() }}
          </div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t("restocking.remainingBudget") }}</div>
          <div class="stat-value">
            {{ currencySymbol }}{{ remainingBudget.toLocaleString() }}
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">
            {{ t("restocking.recommendations") }} ({{ items.length }})
          </h3>
          <button
            class="place-order-btn"
            :disabled="!canPlaceOrder"
            @click="placeOrder"
          >
            {{
              placingOrder
                ? t("restocking.placingOrder")
                : t("restocking.placeOrder")
            }}
          </button>
        </div>

        <div v-if="items.length === 0" class="empty-state">
          {{ t("restocking.emptyState") }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t("restocking.table.sku") }}</th>
                <th>{{ t("restocking.table.itemName") }}</th>
                <th>{{ t("restocking.table.category") }}</th>
                <th>{{ t("restocking.table.warehouse") }}</th>
                <th>{{ t("restocking.table.trend") }}</th>
                <th>{{ t("restocking.table.currentDemand") }}</th>
                <th>{{ t("restocking.table.forecastedDemand") }}</th>
                <th>{{ t("restocking.table.quantity") }}</th>
                <th>{{ t("restocking.table.unitCost") }}</th>
                <th>{{ t("restocking.table.lineTotal") }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.sku">
                <td>
                  <strong>{{ item.sku }}</strong>
                </td>
                <td>{{ translateProductName(item.name) }}</td>
                <td>{{ item.category }}</td>
                <td>{{ translateWarehouse(item.warehouse) }}</td>
                <td>
                  <span :class="['badge', item.trend]">
                    {{ t(`trends.${item.trend}`) }}
                  </span>
                </td>
                <td>{{ item.current_demand }}</td>
                <td>
                  <strong>{{ item.forecasted_demand }}</strong>
                </td>
                <td>{{ item.recommended_quantity }}</td>
                <td>{{ currencySymbol }}{{ item.unit_cost.toFixed(2) }}</td>
                <td>
                  <strong
                    >{{ currencySymbol
                    }}{{ item.line_total.toLocaleString() }}</strong
                  >
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from "vue";
import { api } from "../api";
import { useI18n } from "../composables/useI18n";

export default {
  name: "Restocking",
  setup() {
    const { t, currentCurrency, translateProductName, translateWarehouse } =
      useI18n();

    const currencySymbol = computed(() => {
      return currentCurrency.value === "JPY" ? "¥" : "$";
    });

    const budgetMax = ref(50000);
    const budget = ref(5000);
    const items = ref([]);
    const totalCost = ref(0);
    const remainingBudget = ref(0);

    const loading = ref(true);
    const error = ref(null);
    const placingOrder = ref(false);
    const successMessage = ref(null);

    let debounceTimer = null;

    const canPlaceOrder = computed(() => {
      return items.value.length > 0 && budget.value > 0 && !placingOrder.value;
    });

    const loadRecommendations = async () => {
      try {
        loading.value = true;
        error.value = null;
        const data = await api.getRestockRecommendations(budget.value);
        items.value = data.items || [];
        totalCost.value = data.total_cost || 0;
        remainingBudget.value = data.remaining_budget || 0;
      } catch (err) {
        error.value = "Failed to load restock recommendations: " + err.message;
      } finally {
        loading.value = false;
      }
    };

    const loadBudgetScale = async () => {
      try {
        const summary = await api.getDashboardSummary();
        const rawMax = (summary.total_inventory_value || 0) * 0.15;
        // Round to a clean number (nearest 1000, minimum 1000)
        const cleanMax = Math.max(1000, Math.round(rawMax / 1000) * 1000);
        budgetMax.value = cleanMax;
        if (budget.value > cleanMax) {
          budget.value = cleanMax;
        }
      } catch (err) {
        console.error("Failed to load budget scale:", err);
      }
    };

    watch(budget, () => {
      successMessage.value = null;
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        loadRecommendations();
      }, 300);
    });

    const placeOrder = async () => {
      if (!canPlaceOrder.value) return;

      placingOrder.value = true;
      error.value = null;
      try {
        const payload = {
          budget: budget.value,
          items: items.value.map((item) => ({
            sku: item.sku,
            name: item.name,
            category: item.category,
            quantity: item.recommended_quantity,
            unit_cost: item.unit_cost,
          })),
        };
        const order = await api.createRestockOrder(payload);
        successMessage.value = t("restocking.successMessage", {
          orderNumber: order.order_number,
        });
        await loadRecommendations();
      } catch (err) {
        error.value = "Failed to place order: " + err.message;
      } finally {
        placingOrder.value = false;
      }
    };

    onMounted(async () => {
      await loadBudgetScale();
      await loadRecommendations();
    });

    return {
      t,
      currencySymbol,
      budgetMax,
      budget,
      items,
      totalCost,
      remainingBudget,
      loading,
      error,
      placingOrder,
      successMessage,
      canPlaceOrder,
      placeOrder,
      translateProductName,
      translateWarehouse,
    };
  },
};
</script>

<style scoped>
.budget-card {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.budget-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.5rem;
}

.budget-label {
  font-size: 0.938rem;
  font-weight: 600;
  color: #0f172a;
}

.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #2563eb;
}

.budget-slider {
  width: 100%;
  height: 6px;
  border-radius: 3px;
  background: #e2e8f0;
  outline: none;
  -webkit-appearance: none;
  appearance: none;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  cursor: pointer;
  transition: background 0.2s ease;
}

.budget-slider::-webkit-slider-thumb:hover {
  background: #1d4ed8;
}

.budget-slider::-moz-range-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  cursor: pointer;
  border: none;
}

.budget-hint {
  font-size: 0.813rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.success-banner {
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  border-radius: 8px;
  padding: 1rem 1.25rem;
  margin-bottom: 1.25rem;
}

.success-title {
  font-weight: 700;
  color: #065f46;
  margin-bottom: 0.25rem;
}

.success-body {
  font-size: 0.875rem;
  color: #065f46;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.place-order-btn {
  background: #2563eb;
  color: white;
  border: none;
  padding: 0.625rem 1.25rem;
  border-radius: 8px;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.empty-state {
  text-align: center;
  padding: 2.5rem;
  color: #64748b;
  font-size: 0.938rem;
}
</style>
