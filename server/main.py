from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel, Field
from datetime import date, timedelta
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

# Lead times (days) per warehouse for supplier restocking shipments
WAREHOUSE_LEAD_TIMES = {
    "San Francisco": 3,
    "London": 7,
    "Tokyo": 10,
}
DEFAULT_LEAD_TIME = 7

# In-memory store for submitted restocking POs. Resets on server restart, like the rest of the mock data.
submitted_restocking_orders: list = []

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

class RestockingRecommendation(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    target_stock: int
    suggested_quantity: int
    unit_cost: float
    line_total: float
    tier: int  # 1 = below reorder point (urgent); 2 = proactive top-up
    trend: Optional[str] = None  # increasing | stable | decreasing (when SKU appears in demand forecast)

class RestockingRecommendationsResponse(BaseModel):
    budget: float
    total_cost: float
    remaining: float
    items: List[RestockingRecommendation]

class RestockingOrderItem(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    quantity: int = Field(gt=0)
    unit_cost: float = Field(ge=0)
    line_total: float = Field(ge=0)

class SubmitRestockingOrderRequest(BaseModel):
    items: List[RestockingOrderItem]

class SubmittedRestockingOrder(BaseModel):
    id: str
    order_number: str
    submitted_at: str
    items: List[RestockingOrderItem]
    total_value: float
    primary_warehouse: str
    lead_time_days: int
    expected_delivery: str
    status: str

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

def _compute_restocking_recommendations(budget: float) -> dict:
    """Hybrid strategy: tier 1 (below reorder_point) first, then tier 2 (proactive top-up to 1.5x reorder).
    Within each tier, priority = stock gap %, boosted by demand-forecast trend when the SKU matches."""
    demand_by_sku = {d["item_sku"]: d for d in demand_forecasts}

    candidates = []
    for item in inventory_items:
        qty = item["quantity_on_hand"]
        reorder = item["reorder_point"]
        # Target stock = 1.5x reorder point; items already above target aren't recommended
        target = int(reorder * 1.5)
        if qty >= target:
            continue

        suggested_qty = target - qty
        line_total = round(suggested_qty * item["unit_cost"], 2)
        tier = 1 if qty < reorder else 2

        # Gap as fraction of target — bigger gap = higher priority
        priority = (target - qty) / target if target > 0 else 0
        forecast = demand_by_sku.get(item["sku"])
        trend = forecast["trend"] if forecast else None
        # Forecast trend nudges priority: rising demand bumps up, falling demand deprioritizes
        if trend == "increasing":
            priority *= 1.25
        elif trend == "decreasing":
            priority *= 0.85

        candidates.append({
            "sku": item["sku"],
            "name": item["name"],
            "category": item["category"],
            "warehouse": item["warehouse"],
            "quantity_on_hand": qty,
            "reorder_point": reorder,
            "target_stock": target,
            "suggested_quantity": suggested_qty,
            "unit_cost": item["unit_cost"],
            "line_total": line_total,
            "tier": tier,
            "trend": trend,
            "_priority": priority,
        })

    # Tier 1 before tier 2; within tier, higher priority first
    candidates.sort(key=lambda c: (c["tier"], -c["_priority"]))

    selected = []
    spent = 0.0
    # Greedy fill: take items in priority order until adding the next one would exceed budget
    for c in candidates:
        if spent + c["line_total"] <= budget:
            selected.append({k: v for k, v in c.items() if not k.startswith("_")})
            spent += c["line_total"]

    return {
        "budget": round(budget, 2),
        "total_cost": round(spent, 2),
        "remaining": round(budget - spent, 2),
        "items": selected,
    }


@app.get("/api/restocking/recommendations", response_model=RestockingRecommendationsResponse)
def get_restocking_recommendations(budget: float = 50000.0):
    """Recommend inventory items to restock within the given budget using a hybrid urgency + demand-trend strategy."""
    if budget < 0:
        raise HTTPException(status_code=400, detail="Budget must be non-negative")
    return _compute_restocking_recommendations(budget)


@app.post("/api/restocking/orders", response_model=SubmittedRestockingOrder)
def submit_restocking_order(req: SubmitRestockingOrderRequest):
    """Submit a restocking purchase order. Lead time is the longest warehouse lead time across the order."""
    if not req.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    warehouses = {item.warehouse for item in req.items}
    lead_time = max(WAREHOUSE_LEAD_TIMES.get(w, DEFAULT_LEAD_TIME) for w in warehouses)
    # Primary warehouse = the one with the largest dollar share of the order
    primary_warehouse = max(
        warehouses,
        key=lambda w: sum(i.line_total for i in req.items if i.warehouse == w),
    )

    today = date.today()
    expected = today + timedelta(days=lead_time)
    next_num = len(submitted_restocking_orders) + 1

    order = {
        "id": f"PO-{next_num:04d}",
        "order_number": f"PO-{today.year}-{next_num:04d}",
        "submitted_at": today.isoformat(),
        "items": [item.model_dump() for item in req.items],
        "total_value": round(sum(i.line_total for i in req.items), 2),
        "primary_warehouse": primary_warehouse,
        "lead_time_days": lead_time,
        "expected_delivery": expected.isoformat(),
        "status": "Submitted",
    }
    submitted_restocking_orders.append(order)
    return order


@app.get("/api/restocking/orders", response_model=List[SubmittedRestockingOrder])
def list_submitted_restocking_orders():
    """Return all submitted restocking POs, newest first."""
    return list(reversed(submitted_restocking_orders))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
