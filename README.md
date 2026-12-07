# sales-summary-agent

A small Python example of a back-office task I usually hand to an agent: take an orders file, summarize sales by customer, and suggest a reorder quantity from inventory turnover.

The CSV files in `sample_data/` are **fictional**. Customer names, SKUs, quantities, and prices were invented for this demo and do not come from a real store.

## What it does

1. Reads an orders CSV and prints a per-customer summary (order count, units, revenue, top SKU).
2. Reads an inventory CSV and, for the same period, computes:
   - inventory turns = units sold ÷ average on-hand stock
   - days of supply = ending on-hand ÷ daily sales
   - a suggested reorder quantity that covers lead time plus a target cover window
3. Writes `output/customer_summary.csv` and `output/reorder_suggestions.csv`.

No third-party packages are required (Python 3.10+).

## Run it

```bash
python3 summarize.py
```

Or point it at your own files, as long as they use the same columns as the samples:

```bash
python3 summarize.py --orders path/to/orders.csv --inventory path/to/inventory.csv --out-dir path/to/output
```

## How the reorder quantity is calculated

```
average inventory = (starting_on_hand + ending_on_hand) / 2
turns             = units_sold / average inventory
daily sales       = units_sold / days in the order period
days of supply    = ending_on_hand / daily sales
suggested qty     = max(0, round(daily sales × (lead_time_days + target_cover_days) - ending_on_hand))
```

This is a simple, transparent rule. It is not a demand forecast.

## Sample columns

**orders.csv:** `order_id,order_date,customer_id,customer_name,sku,product_name,qty,unit_price,currency`

**inventory.csv:** `sku,product_name,starting_on_hand,ending_on_hand,unit_cost,lead_time_days,target_cover_days`
