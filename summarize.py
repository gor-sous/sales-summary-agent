#!/usr/bin/env python3
"""Turn a fictional orders CSV into per-customer sales summaries
and reorder suggestions based on inventory turnover.

Sample files in sample_data/ are invented. They are not from a real store.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path


def load_csv(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8") as f:
        # Skip comment lines so the sample files can be marked as fake.
        filtered = (line for line in f if line.strip() and not line.lstrip().startswith("#"))
        reader = csv.DictReader(filtered)
        if reader.fieldnames is None:
            raise SystemExit(f"No header row in {path}")
        for row in reader:
            rows.append({k.strip(): (v or "").strip() for k, v in row.items() if k})
    return rows


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def money(value: float, currency: str = "USD") -> str:
    return f"{currency} {value:,.2f}"


def summarize_customers(orders: list[dict[str, str]]) -> list[dict]:
    by_customer: dict[str, dict] = {}
    for row in orders:
        cid = row["customer_id"]
        bucket = by_customer.setdefault(
            cid,
            {
                "customer_id": cid,
                "customer_name": row["customer_name"],
                "orders": set(),
                "lines": 0,
                "units": 0,
                "revenue": 0.0,
                "currency": row.get("currency") or "USD",
                "first_date": None,
                "last_date": None,
                "skus": defaultdict(lambda: {"name": "", "units": 0, "revenue": 0.0}),
            },
        )
        qty = int(row["qty"])
        line_total = qty * float(row["unit_price"])
        order_date = parse_date(row["order_date"])
        bucket["orders"].add(row["order_id"])
        bucket["lines"] += 1
        bucket["units"] += qty
        bucket["revenue"] += line_total
        bucket["first_date"] = order_date if bucket["first_date"] is None else min(bucket["first_date"], order_date)
        bucket["last_date"] = order_date if bucket["last_date"] is None else max(bucket["last_date"], order_date)
        sku = bucket["skus"][row["sku"]]
        sku["name"] = row["product_name"]
        sku["units"] += qty
        sku["revenue"] += line_total

    summaries = []
    for bucket in by_customer.values():
        top_sku, top = max(bucket["skus"].items(), key=lambda item: item[1]["revenue"])
        summaries.append(
            {
                "customer_id": bucket["customer_id"],
                "customer_name": bucket["customer_name"],
                "order_count": len(bucket["orders"]),
                "line_count": bucket["lines"],
                "units": bucket["units"],
                "revenue": bucket["revenue"],
                "currency": bucket["currency"],
                "first_date": bucket["first_date"],
                "last_date": bucket["last_date"],
                "top_sku": top_sku,
                "top_sku_name": top["name"],
                "top_sku_units": top["units"],
            }
        )
    summaries.sort(key=lambda s: s["revenue"], reverse=True)
    return summaries


def sold_by_sku(orders: list[dict[str, str]]) -> tuple[dict[str, dict], date, date]:
    sold: dict[str, dict] = {}
    dates: list[date] = []
    for row in orders:
        qty = int(row["qty"])
        order_date = parse_date(row["order_date"])
        dates.append(order_date)
        item = sold.setdefault(
            row["sku"],
            {"product_name": row["product_name"], "units": 0, "revenue": 0.0, "currency": row.get("currency") or "USD"},
        )
        item["units"] += qty
        item["revenue"] += qty * float(row["unit_price"])
    if not dates:
        raise SystemExit("No order rows found.")
    return sold, min(dates), max(dates)


def reorder_suggestions(inventory: list[dict[str, str]], sold: dict[str, dict], start: date, end: date) -> tuple[list[dict], int]:
    period_days = max((end - start).days + 1, 1)
    suggestions = []
    for row in inventory:
        sku = row["sku"]
        starting = int(row["starting_on_hand"])
        ending = int(row["ending_on_hand"])
        unit_cost = float(row["unit_cost"])
        lead_time = int(row["lead_time_days"])
        target_cover = int(row["target_cover_days"])
        units_sold = sold.get(sku, {}).get("units", 0)
        avg_inventory = (starting + ending) / 2
        turns = (units_sold / avg_inventory) if avg_inventory else 0.0
        daily_sales = units_sold / period_days
        days_of_supply = (ending / daily_sales) if daily_sales else float("inf")
        target_stock = daily_sales * (lead_time + target_cover)
        suggested_qty = max(0, int(round(target_stock - ending)))
        if days_of_supply == float("inf"):
            action = "hold"
            reason = "No sales in this period; no reorder from turnover."
        elif suggested_qty == 0:
            action = "hold"
            reason = "On-hand stock covers lead time plus the target cover window."
        else:
            action = "reorder"
            reason = (
                f"On-hand stock covers about {days_of_supply:.1f} days. "
                f"Suggested fill is lead time ({lead_time} days) plus {target_cover} days of cover."
            )
        suggestions.append(
            {
                "sku": sku,
                "product_name": row["product_name"],
                "units_sold": units_sold,
                "starting_on_hand": starting,
                "ending_on_hand": ending,
                "avg_inventory": avg_inventory,
                "turns": turns,
                "daily_sales": daily_sales,
                "days_of_supply": days_of_supply,
                "lead_time_days": lead_time,
                "target_cover_days": target_cover,
                "suggested_qty": suggested_qty,
                "suggested_value": suggested_qty * unit_cost,
                "action": action,
                "reason": reason,
            }
        )
    suggestions.sort(key=lambda s: (s["action"] != "reorder", s["days_of_supply"]))
    return suggestions, period_days


def print_table(rows: list[dict], columns: list[tuple[str, str, int]]) -> None:
    header = "  ".join(title.ljust(width) for _, title, width in columns)
    rule = "  ".join("-" * width for _, _, width in columns)
    print(header)
    print(rule)
    for row in rows:
        cells = []
        for key, _, width in columns:
            cells.append(str(row[key]).ljust(width)[:width])
        print("  ".join(cells))


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            out = dict(row)
            for key, value in list(out.items()):
                if isinstance(value, date):
                    out[key] = value.isoformat()
                elif isinstance(value, float) and value == float("inf"):
                    out[key] = ""
            writer.writerow(out)


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Summarize fictional orders and suggest reorders from turnover.")
    parser.add_argument("--orders", type=Path, default=here / "sample_data" / "orders.csv")
    parser.add_argument("--inventory", type=Path, default=here / "sample_data" / "inventory.csv")
    parser.add_argument("--out-dir", type=Path, default=here / "output")
    args = parser.parse_args(argv)

    orders = load_csv(args.orders)
    inventory = load_csv(args.inventory)
    if not orders:
        raise SystemExit(f"No orders in {args.orders}")
    if not inventory:
        raise SystemExit(f"No inventory rows in {args.inventory}")

    customers = summarize_customers(orders)
    sold, start, end = sold_by_sku(orders)
    suggestions, period_days = reorder_suggestions(inventory, sold, start, end)

    currency = customers[0]["currency"]
    total_revenue = sum(c["revenue"] for c in customers)
    print("DEMO DATA ONLY. Figures below are from the fictional sample files.")
    print(f"Period: {start.isoformat()} to {end.isoformat()} ({period_days} days)")
    print(f"Customers: {len(customers)}  |  Order lines: {len(orders)}  |  Revenue: {money(total_revenue, currency)}")
    print()
    print("Per-customer sales summary")
    print_table(
        [
            {
                **c,
                "orders": str(c["order_count"]),
                "revenue_fmt": money(c["revenue"], c["currency"]),
                "window": f"{c['first_date']} → {c['last_date']}",
                "top": f"{c['top_sku']} ({c['top_sku_units']} units)",
            }
            for c in customers
        ],
        [
            ("customer_id", "Customer ID", 11),
            ("customer_name", "Name", 22),
            ("orders", "Orders", 6),
            ("units", "Units", 6),
            ("revenue_fmt", "Revenue", 14),
            ("window", "First → last order", 24),
            ("top", "Top SKU by revenue", 28),
        ],
    )
    print()
    print("Reorder suggestions (turnover-based)")
    print_table(
        [
            {
                **s,
                "turns_fmt": f"{s['turns']:.2f}",
                "dos_fmt": "n/a" if s["days_of_supply"] == float("inf") else f"{s['days_of_supply']:.1f}",
                "qty_fmt": str(s["suggested_qty"]),
            }
            for s in suggestions
        ],
        [
            ("sku", "SKU", 12),
            ("product_name", "Product", 26),
            ("units_sold", "Sold", 5),
            ("ending_on_hand", "On hand", 7),
            ("turns_fmt", "Turns", 6),
            ("dos_fmt", "Days left", 9),
            ("action", "Action", 8),
            ("qty_fmt", "Reorder qty", 11),
        ],
    )
    print()
    for s in suggestions:
        print(f"- {s['sku']}: {s['action']} {s['suggested_qty'] or '—'} — {s['reason']}")

    write_csv(
        args.out_dir / "customer_summary.csv",
        customers,
        [
            "customer_id",
            "customer_name",
            "order_count",
            "line_count",
            "units",
            "revenue",
            "currency",
            "first_date",
            "last_date",
            "top_sku",
            "top_sku_name",
            "top_sku_units",
        ],
    )
    write_csv(
        args.out_dir / "reorder_suggestions.csv",
        suggestions,
        [
            "sku",
            "product_name",
            "units_sold",
            "starting_on_hand",
            "ending_on_hand",
            "avg_inventory",
            "turns",
            "daily_sales",
            "days_of_supply",
            "lead_time_days",
            "target_cover_days",
            "suggested_qty",
            "suggested_value",
            "action",
            "reason",
        ],
    )
    print()
    print(f"Wrote {args.out_dir / 'customer_summary.csv'}")
    print(f"Wrote {args.out_dir / 'reorder_suggestions.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
