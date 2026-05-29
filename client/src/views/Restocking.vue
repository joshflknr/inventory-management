<template>
  <div class="restocking">
    <div class="page-header">
      <h2>Restocking</h2>
      <p>Recommend purchase orders to restock inventory within a target budget.</p>
    </div>

    <div class="card budget-card">
      <div class="budget-control">
        <div class="budget-label">Budget</div>
        <div class="budget-row">
          <input
            type="range"
            class="budget-slider"
            :min="MIN_BUDGET"
            :max="MAX_BUDGET"
            :step="STEP_BUDGET"
            v-model.number="budget"
          />
          <div class="budget-value">{{ formatCurrency(budget) }}</div>
        </div>
        <div class="budget-bounds">
          <span>{{ formatCurrencyShort(MIN_BUDGET) }}</span>
          <span>{{ formatCurrencyShort(MAX_BUDGET) }}</span>
        </div>
      </div>
    </div>

    <div v-if="submitSuccess" class="success-banner">
      Order {{ submitSuccess.order_number }} submitted successfully.
      Expected delivery: {{ formatDate(submitSuccess.expected_delivery) }}.
    </div>
    <div v-if="submitError" class="error">{{ submitError }}</div>

    <div v-if="loading && !recommendations" class="loading">Loading recommendations…</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else-if="recommendations">
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">Recommended Items</div>
          <div class="stat-value">{{ recommendations.items.length }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Total Cost</div>
          <div class="stat-value">{{ formatCurrency(recommendations.total_cost) }}</div>
        </div>
        <div :class="['stat-card', recommendations.remaining > 0 ? 'success' : 'warning']">
          <div class="stat-label">Budget Remaining</div>
          <div class="stat-value">{{ formatCurrency(recommendations.remaining) }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Recommendations ({{ recommendations.items.length }})</h3>
        </div>

        <div v-if="recommendations.items.length === 0" class="empty-state">
          No items need restocking within this budget. Try increasing the budget.
        </div>

        <div v-else class="table-container">
          <table class="restocking-table">
            <thead>
              <tr>
                <th class="col-priority">Priority</th>
                <th class="col-sku">SKU</th>
                <th class="col-name">Name</th>
                <th class="col-category">Category</th>
                <th class="col-warehouse">Warehouse</th>
                <th class="col-num">On Hand</th>
                <th class="col-num">Reorder Pt</th>
                <th class="col-num">Qty to Order</th>
                <th class="col-num">Unit Cost</th>
                <th class="col-num">Line Total</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations.items" :key="item.sku">
                <td class="col-priority">
                  <div class="badge-stack">
                    <span :class="['badge', item.tier === 1 ? 'danger' : 'info']">
                      {{ item.tier === 1 ? 'URGENT' : 'PROACTIVE' }}
                    </span>
                    <span
                      v-if="item.trend"
                      :class="['badge', item.trend]"
                    >
                      {{ item.trend }}
                    </span>
                  </div>
                </td>
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ item.name }}</td>
                <td>{{ item.category }}</td>
                <td>{{ item.warehouse }}</td>
                <td class="col-num">{{ item.quantity_on_hand.toLocaleString() }}</td>
                <td class="col-num">{{ item.reorder_point.toLocaleString() }}</td>
                <td class="col-num"><strong>{{ item.suggested_quantity.toLocaleString() }}</strong></td>
                <td class="col-num">{{ formatCurrency(item.unit_cost) }}</td>
                <td class="col-num"><strong>{{ formatCurrency(item.line_total) }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="actions">
          <button
            class="place-order-btn"
            :disabled="!canSubmit"
            @click="placeOrder"
          >
            {{ submitting ? 'Submitting…' : 'Place Order' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from 'vue'
import { api } from '../api'

export default {
  name: 'Restocking',
  setup() {
    const MIN_BUDGET = 5000
    const MAX_BUDGET = 500000
    const STEP_BUDGET = 5000
    const DEFAULT_BUDGET = 50000

    const budget = ref(DEFAULT_BUDGET)
    const recommendations = ref(null)
    const loading = ref(true)
    const error = ref(null)
    const submitting = ref(false)
    const submitSuccess = ref(null)
    const submitError = ref(null)

    let debounceTimer = null

    const canSubmit = computed(() => {
      return (
        !submitting.value &&
        recommendations.value &&
        recommendations.value.items.length > 0
      )
    })

    const loadRecommendations = async () => {
      try {
        loading.value = true
        error.value = null
        const data = await api.getRestockingRecommendations(budget.value)
        recommendations.value = data
      } catch (err) {
        error.value = 'Failed to load recommendations: ' + err.message
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      if (!canSubmit.value) return
      submitting.value = true
      submitError.value = null
      submitSuccess.value = null
      try {
        const items = recommendations.value.items.map(item => ({
          sku: item.sku,
          name: item.name,
          category: item.category,
          warehouse: item.warehouse,
          quantity: item.suggested_quantity,
          unit_cost: item.unit_cost,
          line_total: item.line_total
        }))
        const result = await api.submitRestockingOrder(items)
        submitSuccess.value = result
        await loadRecommendations()
      } catch (err) {
        submitError.value = 'Failed to submit order: ' + err.message
      } finally {
        submitting.value = false
      }
    }

    const formatCurrency = (value) => {
      return Number(value || 0).toLocaleString('en-US', {
        style: 'currency',
        currency: 'USD',
        maximumFractionDigits: 2
      })
    }

    const formatCurrencyShort = (value) => {
      if (value >= 1000) return `$${(value / 1000).toFixed(0)}K`
      return `$${value}`
    }

    const formatDate = (dateString) => {
      if (!dateString) return ''
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return dateString
      return date.toLocaleDateString('en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    // Debounced reload when budget changes
    watch(budget, () => {
      if (debounceTimer) clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => {
        loadRecommendations()
      }, 250)
    })

    onMounted(loadRecommendations)

    return {
      MIN_BUDGET,
      MAX_BUDGET,
      STEP_BUDGET,
      budget,
      recommendations,
      loading,
      error,
      submitting,
      submitSuccess,
      submitError,
      canSubmit,
      placeOrder,
      formatCurrency,
      formatCurrencyShort,
      formatDate
    }
  }
}
</script>

<style scoped>
.restocking {
  /* layout handled by global .main-content */
}

.budget-card {
  padding: 1.5rem 1.25rem;
}

.budget-control {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.budget-label {
  color: #64748b;
  font-size: 0.875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.budget-row {
  display: flex;
  align-items: center;
  gap: 1.5rem;
}

.budget-value {
  font-size: 1.875rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
  min-width: 160px;
  text-align: right;
}

.budget-bounds {
  display: flex;
  justify-content: space-between;
  font-size: 0.75rem;
  color: #64748b;
  font-weight: 500;
  padding-right: calc(160px + 1.5rem);
}

/* Slider */
.budget-slider {
  flex: 1;
  -webkit-appearance: none;
  appearance: none;
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
  outline: none;
  cursor: pointer;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid #ffffff;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
  cursor: pointer;
  transition: background 0.15s ease, transform 0.15s ease;
}

.budget-slider::-webkit-slider-thumb:hover {
  background: #1d4ed8;
  transform: scale(1.08);
}

.budget-slider::-moz-range-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid #ffffff;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
  cursor: pointer;
}

.budget-slider::-moz-range-track {
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
}

/* Table */
.restocking-table {
  table-layout: auto;
  width: 100%;
}

.col-num {
  text-align: right;
  white-space: nowrap;
}

th.col-num {
  text-align: right;
}

.col-priority {
  width: 180px;
}

.badge-stack {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  align-items: center;
}

/* Empty state */
.empty-state {
  text-align: center;
  padding: 3rem 1rem;
  color: #64748b;
  font-size: 0.938rem;
}

/* Actions */
.actions {
  display: flex;
  justify-content: flex-end;
  padding-top: 1.25rem;
  margin-top: 1rem;
  border-top: 1px solid #e2e8f0;
}

.place-order-btn {
  background: #2563eb;
  color: #ffffff;
  border: none;
  padding: 0.75rem 1.5rem;
  border-radius: 6px;
  font-weight: 600;
  font-size: 0.938rem;
  cursor: pointer;
  transition: background 0.15s ease;
  min-width: 220px;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  color: #f8fafc;
  cursor: not-allowed;
}

/* Success banner */
.success-banner {
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin: 1rem 0;
  font-size: 0.938rem;
  font-weight: 500;
}
</style>
