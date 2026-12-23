"""Deterministic tools that operate only on a user's stored transactions."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from .data import (
    Transaction,
    canonical_category_query,
    category_label,
    normalize_compact,
    normalize_text,
    subscription_service_name,
)


def round_money(value: float) -> float:
    return round(float(value) + 1e-9, 2)


def round_ratio(value: float) -> float:
    return round(float(value) + 1e-12, 4)


def format_indian_number(value: float) -> str:
    negative = value < 0
    number = int(abs(float(value)) + 0.5)
    text = str(number)
    if len(text) > 3:
        last_three = text[-3:]
        rest = text[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        text = ",".join(groups + [last_three])
    return ("-" if negative else "") + text


def format_inr(value: float) -> str:
    return "₹" + format_indian_number(float(value or 0))


def format_percent_ratio(ratio: float) -> str:
    return f"{int(round(float(ratio or 0) * 100))}%"


def share_percent(part: float, total: float) -> int:
    if not total:
        return 0
    return int(round((float(part) / float(total)) * 100))


def _tx_brief(tx: Transaction) -> dict[str, Any]:
    return {
        "date": tx.date,
        "description": tx.description,
        "amount": round_money(tx.abs_amount),
        "type": tx.transaction_type,
        "category": tx.category,
        "category_label": category_label(tx.category),
        "subscription": tx.subscription,
    }


class TransactionTools:
    """A collection of small, auditable tools over an in-memory transaction list."""

    def __init__(self, transactions: Iterable[Transaction]):
        self.transactions = list(transactions)
        self._incomes = [t for t in self.transactions if t.transaction_type == "INCOME"]
        self._expenses = [t for t in self.transactions if t.transaction_type == "EXPENSE"]

    # ------------------------------------------------------------------
    # Summary tools
    # ------------------------------------------------------------------
    def get_summary(self) -> dict[str, Any]:
        total_income = round_money(sum(t.abs_amount for t in self._incomes))
        total_expenses = round_money(sum(t.abs_amount for t in self._expenses))
        net_savings = round_money(total_income - total_expenses)
        savings_ratio = round_ratio(net_savings / total_income) if total_income > 0 else 0.0
        largest_expense = max(self._expenses, key=lambda t: t.abs_amount, default=None)
        largest_income = max(self._incomes, key=lambda t: t.abs_amount, default=None)
        return {
            "total_income": total_income,
            "total_expenses": total_expenses,
            "net_savings": net_savings,
            "savings_ratio": savings_ratio,
            "savings_ratio_percent": int(round(savings_ratio * 100)),
            "transaction_count": len(self.transactions),
            "income_transaction_count": len(self._incomes),
            "expense_transaction_count": len(self._expenses),
            "average_expense": round_money(total_expenses / len(self._expenses)) if self._expenses else 0.0,
            "average_income": round_money(total_income / len(self._incomes)) if self._incomes else 0.0,
            "largest_expense": _tx_brief(largest_expense) if largest_expense else None,
            "largest_income": _tx_brief(largest_income) if largest_income else None,
        }

    # ------------------------------------------------------------------
    # Category tools
    # ------------------------------------------------------------------
    def category_breakdown(self) -> dict[str, Any]:
        grouped: dict[str, list[Transaction]] = defaultdict(list)
        for tx in self._expenses:
            grouped[tx.category].append(tx)
        total_expenses = sum(tx.abs_amount for tx in self._expenses)
        categories = []
        for key, items in grouped.items():
            amount = round_money(sum(tx.abs_amount for tx in items))
            categories.append({
                "category": key,
                "label": category_label(key),
                "amount": amount,
                "count": len(items),
                "share_percent": share_percent(amount, total_expenses),
            })
        categories.sort(key=lambda item: (-item["amount"], item["label"]))
        return {
            "total_expenses": round_money(total_expenses),
            "categories": categories,
        }

    def spending_by_category(self, category: str) -> dict[str, Any]:
        canonical = canonical_category_query(category)
        if canonical is None:
            return {"found": False, "category": category, "error": f"Unknown category: {category}"}
        items = [tx for tx in self._expenses if tx.category == canonical]
        total = round_money(sum(tx.abs_amount for tx in items))
        all_expenses = round_money(sum(tx.abs_amount for tx in self._expenses))
        return {
            "found": True,
            "category": canonical,
            "label": category_label(canonical),
            "amount": total,
            "count": len(items),
            "share_percent": share_percent(total, all_expenses),
            "transactions": [_tx_brief(tx) for tx in sorted(items, key=lambda t: t.date, reverse=True)],
        }

    def get_highest_spending_category(self) -> dict[str, Any]:
        breakdown = self.category_breakdown()
        categories = breakdown["categories"]
        if not categories:
            return {"found": False}
        return {"found": True, **categories[0], "total_expenses": breakdown["total_expenses"]}

    # ------------------------------------------------------------------
    # Transaction lookup / filtering tools
    # ------------------------------------------------------------------
    def filter_transactions(
        self,
        *,
        merchant: str | None = None,
        category: str | None = None,
        tx_type: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
    ) -> dict[str, Any]:
        requested_type = tx_type.upper() if tx_type else None
        canonical_category = canonical_category_query(category) if category else None
        merchant_compact = normalize_compact(merchant) if merchant else ""

        matches: list[Transaction] = []
        for tx in self.transactions:
            if requested_type and tx.transaction_type != requested_type:
                continue
            if canonical_category and tx.category != canonical_category:
                continue
            if start_date and tx.date < start_date:
                continue
            if end_date and tx.date > end_date:
                continue
            if min_amount is not None and tx.abs_amount < float(min_amount):
                continue
            if max_amount is not None and tx.abs_amount > float(max_amount):
                continue
            if merchant_compact:
                haystack = normalize_compact(tx.description)
                if merchant_compact not in haystack:
                    continue
            matches.append(tx)

        matches.sort(key=lambda t: (t.date, t.description), reverse=True)
        total_amount = round_money(sum(tx.abs_amount for tx in matches))
        return {
            "count": len(matches),
            "total_amount": total_amount,
            "average_amount": round_money(total_amount / len(matches)) if matches else 0.0,
            "transactions": [_tx_brief(tx) for tx in matches],
            "filters": {
                "merchant": merchant,
                "category": canonical_category,
                "type": requested_type,
                "start_date": start_date,
                "end_date": end_date,
                "min_amount": min_amount,
                "max_amount": max_amount,
            },
        }

    def get_top_transactions(self, limit: int = 5, tx_type: str = "EXPENSE") -> dict[str, Any]:
        requested_type = tx_type.upper()
        pool = self.transactions if requested_type == "ALL" else [
            tx for tx in self.transactions if tx.transaction_type == requested_type
        ]
        ordered = sorted(pool, key=lambda tx: (-tx.abs_amount, tx.date, tx.description))
        selected = ordered[: max(0, int(limit))]
        return {
            "type": requested_type,
            "count": len(selected),
            "transactions": [_tx_brief(tx) for tx in selected],
            "total_amount": round_money(sum(tx.abs_amount for tx in selected)),
        }

    # ------------------------------------------------------------------
    # Subscription tools
    # ------------------------------------------------------------------
    def get_subscriptions(self) -> dict[str, Any]:
        subscription_tx = [tx for tx in self.transactions if tx.subscription]
        grouped: dict[str, list[Transaction]] = defaultdict(list)
        for tx in subscription_tx:
            service = subscription_service_name(tx.description) or category_label(tx.category)
            grouped[service].append(tx)

        services = []
        service_monthly_totals: list[float] = []
        confirmed_waste = 0.0
        for service, items in grouped.items():
            amounts = [tx.abs_amount for tx in items]
            monthly_amount = round_money(sum(amounts) / len(amounts))
            service_monthly_totals.append(monthly_amount)
            services.append({
                "service_name": service,
                "monthly_amount": monthly_amount,
                "occurrence_count": len(items),
                "total_charged": round_money(sum(amounts)),
                "active": True,
            })

            by_month: dict[str, list[float]] = defaultdict(list)
            for tx in items:
                by_month[tx.month].append(tx.abs_amount)
            for month_amounts in by_month.values():
                if len(month_amounts) > 1:
                    confirmed_waste += sum(month_amounts) - max(month_amounts)

        services.sort(key=lambda item: (-item["monthly_amount"], item["service_name"]))
        total_subscription_spending = round_money(sum(service_monthly_totals))
        total_expenses = round_money(sum(tx.abs_amount for tx in self._expenses))
        return {
            "count": len(services),
            "total_subscription_spending": total_subscription_spending,
            "confirmed_waste": round_money(confirmed_waste),
            "share_of_expenses_percent": share_percent(total_subscription_spending, total_expenses),
            "services": services,
            "note": (
                "Recurring subscriptions are not automatically waste; confirmed waste counts "
                "only duplicate/extra same-month charges in the stored transactions. Usage "
                "cannot be determined from bank statement data alone."
            ),
        }

    def get_subscription(self, service_name: str) -> dict[str, Any]:
        summary = self.get_subscriptions()
        target = normalize_text(service_name)
        target_compact = normalize_compact(service_name)
        matched = None
        for service in summary["services"]:
            name = normalize_text(service["service_name"])
            if target == name or target in name or name in target:
                matched = service
                break
            if target_compact and normalize_compact(service["service_name"]).find(target_compact) >= 0:
                matched = service
                break
        if matched is None:
            return {"found": False, "service_name": service_name, "summary": summary}
        return {
            "found": True,
            **matched,
            "total_subscription_spending": summary["total_subscription_spending"],
            "confirmed_waste": summary["confirmed_waste"],
            "share_of_expenses_percent": summary["share_of_expenses_percent"],
            "subscription_count": summary["count"],
        }

    def get_monthly_breakdown(self) -> dict[str, Any]:
        months: dict[str, dict[str, float | int]] = {}
        for month in sorted({tx.month for tx in self.transactions}):
            month_items = [tx for tx in self.transactions if tx.month == month]
            income = sum(tx.abs_amount for tx in month_items if tx.transaction_type == "INCOME")
            expenses = sum(tx.abs_amount for tx in month_items if tx.transaction_type == "EXPENSE")
            months[month] = {
                "income": round_money(income),
                "expenses": round_money(expenses),
                "net_savings": round_money(income - expenses),
                "transaction_count": len(month_items),
            }
        return {"months": months}
