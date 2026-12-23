#!/usr/bin/env python3
"""Build the 96-question FinTwin AI service evaluation set.

Ground-truth answers are computed directly from the raw bank-statement CSV
without importing the service's tools or router. Run:

    python3 benchmark/build_questions.py
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

BENCHMARK_DIR = Path(__file__).resolve().parent
SERVICE_DIR = BENCHMARK_DIR.parent
CSV_PATH = SERVICE_DIR / "data" / "bank_statement_nov_2026.csv"
OUTPUT_PATH = BENCHMARK_DIR / "questions.json"


def indian_number(value: float) -> str:
    number = int(round(abs(float(value)) + 1e-9))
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
    return ("-" if value < 0 else "") + text


def inr(value: float) -> str:
    return "₹" + indian_number(value)


def compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


CATEGORY_MAP = {
    "groceries": "GROCERIES",
    "food & dining": "FOOD_DINING",
    "food dining": "FOOD_DINING",
    "shopping": "SHOPPING",
    "transport": "TRANSPORT",
    "rent": "RENT",
    "utilities": "UTILITIES",
    "healthcare": "HEALTHCARE",
    "entertainment": "ENTERTAINMENT",
    "education": "EDUCATION",
    "subscriptions": "SUBSCRIPTIONS",
    "fitness": "FITNESS",
    "income": "INCOME",
    "transfers": "TRANSFERS",
}


def load_raw_transactions() -> list[dict]:
    rows = []
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            raw_type = row.get("Type", "").strip().lower()
            amount = abs(float(row["Amount_INR"]))
            tx_type = "INCOME" if raw_type in ("credit", "income") else "EXPENSE"
            raw_category = row.get("Category", "").strip()
            category = CATEGORY_MAP.get(raw_category.lower(), raw_category.upper().replace(" ", "_"))
            rows.append(
                {
                    "date": row["Date"].strip(),
                    "description": row["Description"].strip(),
                    "amount": amount,
                    "type": tx_type,
                    "category": category,
                    "subscription": category == "SUBSCRIPTIONS",
                }
            )
    return rows


def main() -> None:
    raw = load_raw_transactions()
    incomes = [tx for tx in raw if tx["type"] == "INCOME"]
    expenses = [tx for tx in raw if tx["type"] == "EXPENSE"]
    total_income = sum(tx["amount"] for tx in incomes)
    total_expenses = sum(tx["amount"] for tx in expenses)
    net_savings = total_income - total_expenses
    savings_percent = round((net_savings / total_income) * 100)
    average_expense = total_expenses / len(expenses)
    average_income = total_income / len(incomes)

    category_totals: dict[str, dict] = {}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for tx in expenses:
        grouped[tx["category"]].append(tx)
    for category, items in grouped.items():
        amount = sum(tx["amount"] for tx in items)
        category_totals[category] = {
            "amount": amount,
            "count": len(items),
            "share": round((amount / total_expenses) * 100),
        }
    ordered_categories = sorted(
        category_totals.items(), key=lambda kv: (-kv[1]["amount"], kv[0])
    )
    highest_category, highest_info = ordered_categories[0]

    subscription_tx = [tx for tx in expenses if tx["subscription"]]
    sub_services: dict[str, list[dict]] = defaultdict(list)
    for tx in subscription_tx:
        name = "Netflix" if "netflix" in tx["description"].lower() else (
            "YouTube Premium" if "youtube" in tx["description"].lower() else tx["description"]
        )
        sub_services[name].append(tx)
    sub_total = 0.0
    confirmed_waste = 0.0
    service_facts: dict[str, dict] = {}
    for name, items in sub_services.items():
        monthly = sum(tx["amount"] for tx in items) / len(items)
        sub_total += monthly
        by_month: dict[str, list[float]] = defaultdict(list)
        for tx in items:
            by_month[tx["date"][:7]].append(tx["amount"])
        for amounts in by_month.values():
            if len(amounts) > 1:
                confirmed_waste += sum(amounts) - max(amounts)
        service_facts[name] = {"monthly": monthly, "count": len(items)}
    sub_share = round((sub_total / total_expenses) * 100)

    def find_merchant(term: str, tx_type: str) -> list[dict]:
        key = compact(term)
        return [
            tx
            for tx in raw
            if tx["type"] == tx_type and key in compact(tx["description"])
        ]

    def period_totals(start: str, end: str, tx_type: str | None = "EXPENSE") -> list[dict]:
        return [
            tx
            for tx in raw
            if (tx_type is None or tx["type"] == tx_type) and start <= tx["date"] <= end
        ]

    def threshold_totals(minimum: float | None = None, maximum: float | None = None) -> list[dict]:
        selected = []
        for tx in expenses:
            if minimum is not None and not tx["amount"] > minimum:
                continue
            if maximum is not None and not tx["amount"] < maximum:
                continue
            selected.append(tx)
        return selected

    def totals(items: list[dict]) -> tuple[float, int]:
        return sum(tx["amount"] for tx in items), len(items)

    def top_items(limit: int, tx_type: str = "EXPENSE") -> list[dict]:
        pool = [tx for tx in raw if tx["type"] == tx_type]
        return sorted(pool, key=lambda tx: -tx["amount"])[:limit]

    questions: list[dict] = []

    def add(category: str, question: str, expected_answer: str, checks: list[str]) -> None:
        questions.append(
            {
                "id": f"Q{len(questions) + 1:03d}",
                "category": category,
                "question": question,
                "expected_answer": expected_answer,
                "must_include": checks,
            }
        )

    def category_item(key: str) -> dict:
        return category_totals[key]

    # ------------------------------------------------------------------
    # 1. Core summary questions (13)
    # ------------------------------------------------------------------
    add(
        "summary",
        "What is my total income?",
        f"Total income is {inr(total_income)} across {len(incomes)} income transactions.",
        [inr(total_income), f"{len(incomes)} income transactions"],
    )
    add(
        "summary",
        "What are my total expenses?",
        f"Total expenses are {inr(total_expenses)} across {len(expenses)} expense transactions.",
        [inr(total_expenses), f"{len(expenses)} expense transactions"],
    )
    add(
        "summary",
        "What are my net savings?",
        f"Net savings are {inr(net_savings)}.",
        [inr(net_savings)],
    )
    add(
        "summary",
        "What is my savings ratio?",
        f"Savings ratio is {savings_percent}% of income.",
        [f"{savings_percent}%", "savings ratio"],
    )
    add(
        "summary",
        "How many transactions do I have?",
        f"There are {len(raw)} stored transactions.",
        [f"{len(raw)} stored transactions"],
    )
    add(
        "summary",
        "How many income transactions do I have?",
        f"There are {len(incomes)} income transactions.",
        [f"{len(incomes)} income transactions"],
    )
    add(
        "summary",
        "How many expense transactions do I have?",
        f"There are {len(expenses)} expense transactions.",
        [f"{len(expenses)} expense transactions"],
    )
    add(
        "summary",
        "What is my average expense?",
        f"Average expense is {inr(round(average_expense))} across {len(expenses)} expense transactions.",
        [inr(round(average_expense)), f"{len(expenses)} expense transactions"],
    )
    add(
        "summary",
        "What is my average income?",
        f"Average income is {inr(round(average_income))} across {len(incomes)} income transactions.",
        [inr(round(average_income)), f"{len(incomes)} income transactions"],
    )
    largest_expense = max(expenses, key=lambda tx: tx["amount"])
    add(
        "summary",
        "What was my largest expense?",
        f"Largest expense is {inr(largest_expense['amount'])} for {largest_expense['description']} on {largest_expense['date']}.",
        [inr(largest_expense["amount"]), largest_expense["description"], largest_expense["date"]],
    )
    largest_income = max(incomes, key=lambda tx: tx["amount"])
    add(
        "summary",
        "What was my largest income?",
        f"Largest income is {inr(largest_income['amount'])} from {largest_income['description']} on {largest_income['date']}.",
        [inr(largest_income["amount"]), largest_income["description"], largest_income["date"]],
    )
    add(
        "summary",
        "What are my total income and total expenses?",
        f"Total income is {inr(total_income)} and total expenses are {inr(total_expenses)}.",
        [inr(total_income), inr(total_expenses), f"{len(incomes)} income transactions", f"{len(expenses)} expense transactions"],
    )
    add(
        "summary",
        "How much did I spend in total?",
        f"Total spending is {inr(total_expenses)} across {len(expenses)} expense transactions.",
        [inr(total_expenses), f"{len(expenses)} expense transactions"],
    )

    # ------------------------------------------------------------------
    # 2. Category questions (19)
    # ------------------------------------------------------------------
    category_questions = [
        ("GROCERIES", "How much did I spend on groceries?"),
        ("FOOD_DINING", "How much did I spend on Food & Dining?"),
        ("SHOPPING", "How much did I spend on shopping?"),
        ("TRANSPORT", "How much did I spend on transport?"),
        ("RENT", "How much did I spend on rent?"),
        ("UTILITIES", "How much did I spend on utilities?"),
        ("HEALTHCARE", "How much did I spend on healthcare?"),
        ("ENTERTAINMENT", "How much did I spend on entertainment?"),
        ("EDUCATION", "How much did I spend on education?"),
        ("FITNESS", "How much did I spend on fitness?"),
    ]
    category_labels = {
        "GROCERIES": "Groceries",
        "FOOD_DINING": "Food & Dining",
        "SHOPPING": "Shopping",
        "TRANSPORT": "Transport",
        "RENT": "Rent",
        "UTILITIES": "Utilities",
        "HEALTHCARE": "Healthcare",
        "ENTERTAINMENT": "Entertainment",
        "EDUCATION": "Education",
        "FITNESS": "Fitness",
    }
    for key, question in category_questions:
        info = category_item(key)
        label = category_labels[key]
        plural = "transaction" if info["count"] == 1 else "transactions"
        checks = [
            inr(info["amount"]),
            label,
            f"{info['count']} {plural}",
            f"{info['share']}% of total expenses",
        ]
        add(
            "categories",
            question,
            f"{label} spending is {inr(info['amount'])} across {info['count']} {plural} ({info['share']}% of total expenses).",
            checks,
        )

    add(
        "categories",
        "What percentage of my expenses are subscriptions?",
        f"Subscriptions are {sub_share}% of total expenses: {inr(sub_total)}/month across {len(service_facts)} subscriptions.",
        [f"{sub_share}% of total expenses", f"{inr(sub_total)}/month", "Netflix", "YouTube Premium", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "categories",
        "What is my highest spending category?",
        f"The highest spending category is {highest_category} at {inr(highest_info['amount'])} ({highest_info['share']}% of {inr(total_expenses)}).",
        ["Rent", inr(highest_info["amount"]), f"{highest_info['share']}%", inr(total_expenses)],
    )
    breakdown_checks = [
        f"{label} {inr(category_totals[key]['amount'])} ({category_totals[key]['share']}%)"
        for key, label in category_labels.items()
        if key in category_totals
    ][:4] + [f"Total expenses are {inr(total_expenses)}"]
    add(
        "categories",
        "Give me my category-wise spending breakdown.",
        "Category breakdown lists every expense category with amount and share, totaling " + inr(total_expenses) + ".",
        breakdown_checks,
    )
    rent = category_item("RENT")
    add(
        "categories",
        "What percentage of my total expenses was rent?",
        f"Rent was {inr(rent['amount'])} ({rent['share']}% of total expenses) across {rent['count']} transaction.",
        [inr(rent["amount"]), "Rent", f"{rent['share']}%", "1 transaction"],
    )
    food = category_item("FOOD_DINING")
    add(
        "categories",
        "What share of total expenses was food & dining?",
        f"Food & Dining was {inr(food['amount'])} ({food['share']}% of total expenses) across {food['count']} transactions.",
        [inr(food["amount"]), "Food & Dining", f"{food['share']}%", f"{food['count']} transactions"],
    )
    add(
        "categories",
        "Which category did I spend the most on, and how much?",
        f"I spent the most on {highest_category}: {inr(highest_info['amount'])} ({highest_info['share']}% of total expenses).",
        ["Rent", inr(highest_info["amount"]), f"{highest_info['share']}%", inr(total_expenses)],
    )
    groceries = category_item("GROCERIES")
    add(
        "categories",
        "How many grocery transactions did I have?",
        f"There were {groceries['count']} Groceries transactions totaling {inr(groceries['amount'])} ({groceries['share']}%).",
        [f"{groceries['count']} Groceries transactions", inr(groceries["amount"]), f"{groceries['share']}%"],
    )
    add(
        "categories",
        "How many food and dining transactions did I have?",
        f"There were {food['count']} Food & Dining transactions totaling {inr(food['amount'])} ({food['share']}%).",
        [f"{food['count']} Food & Dining transactions", inr(food["amount"]), f"{food['share']}%"],
    )
    add(
        "categories",
        "How many transactions were for rent?",
        f"There was {rent['count']} Rent transaction totaling {inr(rent['amount'])} ({rent['share']}%).",
        [f"{rent['count']} Rent transaction", inr(rent["amount"]), f"{rent['share']}%"],
    )

    # ------------------------------------------------------------------
    # 3. Specific merchant, transaction and subscription fact lookups (30)
    # ------------------------------------------------------------------
    merchant_questions = [
        ("How much did I spend at BigBasket?", "bigbasket", "EXPENSE"),
        ("How much did I spend at D-Mart?", "d-mart", "EXPENSE"),
        ("How much did I spend at the grocery store?", "grocery store", "EXPENSE"),
        ("How much was the Uber ride?", "uber", "EXPENSE"),
        ("How much was the cab ride?", "cab ride", "EXPENSE"),
        ("How much did I spend on the metro recharge?", "metro recharge", "EXPENSE"),
        ("How much did I spend on fuel?", "fuel", "EXPENSE"),
        ("How much was the Cafe Coffee Day order?", "cafe coffee day", "EXPENSE"),
        ("How much was the electricity bill?", "electricity", "EXPENSE"),
        ("How much was the mobile phone bill?", "mobile phone bill", "EXPENSE"),
        ("How much was the water bill?", "water bill", "EXPENSE"),
        ("How much was the Amazon order?", "amazon order", "EXPENSE"),
        ("How much did I spend on Swiggy?", "swiggy", "EXPENSE"),
        ("How much was the restaurant dinner?", "restaurant dinner", "EXPENSE"),
        ("How much was the Zomato order?", "zomato", "EXPENSE"),
        ("How much was the food delivery?", "food delivery", "EXPENSE"),
        ("How much did I spend at the pharmacy?", "pharmacy", "EXPENSE"),
        ("How much was the gym membership?", "gym membership", "EXPENSE"),
        ("How much were the movie tickets?", "movie tickets", "EXPENSE"),
        ("How much was the weekend outing?", "weekend outing", "EXPENSE"),
        ("How much was the book purchase?", "book purchase", "EXPENSE"),
        ("How much was the online course?", "online course", "EXPENSE"),
        ("How much was the clothing store purchase?", "clothing", "EXPENSE"),
        ("How much did I earn from salary?", "salary", "INCOME"),
        ("How much did I earn from freelance?", "freelance", "INCOME"),
        ("How much did I receive from the UPI transfer?", "upi transfer", "INCOME"),
    ]
    for question, term, tx_type in merchant_questions:
        matched = find_merchant(term, tx_type)
        total, count = totals(matched)
        noun = "transaction" if count == 1 else "transactions"
        verb = "earned" if tx_type == "INCOME" else "spent"
        checks = [inr(total), f"{count} {noun}"]
        checks.append(matched[0]["description"])
        if count == 1:
            checks.append(matched[0]["date"])
        if tx_type == "INCOME":
            checks.append("earned")
        add(
            "merchant_lookup",
            question,
            f"{verb.capitalize()} {inr(total)} across {count} {noun} matching {term} ({'; '.join(tx['description'] + ' ' + tx['date'] for tx in matched)}).",
            checks,
        )

    add(
        "merchant_lookup",
        "How many transactions did I have at the pharmacy?",
        f"There were {len(find_merchant('pharmacy', 'EXPENSE'))} Pharmacy transactions totaling {inr(totals(find_merchant('pharmacy', 'EXPENSE'))[0])}.",
        [f"{len(find_merchant('pharmacy', 'EXPENSE'))} transactions", inr(totals(find_merchant("pharmacy", "EXPENSE"))[0]), "Pharmacy"],
    )
    add(
        "subscriptions",
        "How much is Netflix?",
        f"Netflix costs {inr(service_facts['Netflix']['monthly'])}/month; total subscription spending is {inr(sub_total)}/month and confirmed waste is {inr(confirmed_waste)}/month.",
        ["Netflix", f"{inr(service_facts['Netflix']['monthly'])}/month", f"{inr(sub_total)}/month", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "How much is YouTube Premium?",
        f"YouTube Premium costs {inr(service_facts['YouTube Premium']['monthly'])}/month; total subscription spending is {inr(sub_total)}/month and confirmed waste is {inr(confirmed_waste)}/month.",
        ["YouTube Premium", f"{inr(service_facts['YouTube Premium']['monthly'])}/month", f"{inr(sub_total)}/month", f"{inr(confirmed_waste)}/month"],
    )

    # ------------------------------------------------------------------
    # 4. Date, amount, top-N and filtered transaction questions (16)
    # ------------------------------------------------------------------
    for start, end in [
        ("2026-11-01", "2026-11-10"),
        ("2026-11-15", "2026-11-20"),
        ("2026-11-26", "2026-11-30"),
    ]:
        matched = period_totals(start, end, "EXPENSE")
        total, count = totals(matched)
        add(
            "date_filter",
            f"How much did I spend between {start} and {end}?",
            f"Spending between {start} and {end} was {inr(total)} across {count} transactions.",
            [inr(total), f"{count} transactions", start, end],
        )
    matched = period_totals("2026-11-14", "2026-11-14", "EXPENSE")
    add(
        "date_filter",
        "How much did I spend on 2026-11-14?",
        f"Spending on 2026-11-14 was {inr(totals(matched)[0])} across 1 transaction.",
        [inr(totals(matched)[0]), "1 transaction", "2026-11-14", "Restaurant dinner"],
    )
    matched = period_totals("2026-11-01", "2026-11-01", "INCOME")
    add(
        "date_filter",
        "How much did I earn on 2026-11-01?",
        f"Income on 2026-11-01 was {inr(totals(matched)[0])} from Monthly salary.",
        [inr(totals(matched)[0]), "1 transaction", "2026-11-01", "Monthly salary"],
    )
    over_2000 = threshold_totals(minimum=2000)
    total, count = totals(over_2000)
    add(
        "amount_filter",
        "How many transactions were over ₹2000?",
        f"There were {count} expense transactions over ₹2,000 totaling {inr(total)}.",
        [f"{count} transactions", inr(total), "over ₹2,000"],
    )
    under_300 = threshold_totals(maximum=300)
    total, count = totals(under_300)
    add(
        "amount_filter",
        "How many transactions were under ₹300?",
        f"There were {count} expense transactions under ₹300 totaling {inr(total)}.",
        [f"{count} transactions", inr(total), "under ₹300"],
    )
    over_1000 = threshold_totals(minimum=1000)
    total, count = totals(over_1000)
    add(
        "amount_filter",
        "How many transactions were over ₹1000?",
        f"There were {count} expense transactions over ₹1,000 totaling {inr(total)}.",
        [f"{count} transactions", inr(total), "over ₹1,000"],
    )
    total, count = totals(over_2000)
    add(
        "amount_filter",
        "Which transactions were over ₹2000?",
        f"The {count} expense transactions over ₹2,000 are: " + "; ".join(f"{tx['description']} {inr(tx['amount'])}" for tx in sorted(over_2000, key=lambda tx: -tx["amount"])) + f" (total {inr(total)}).",
        [f"{count} transactions", inr(total), "Monthly rent", "Clothing store", "D-Mart groceries", "Amazon order"],
    )
    top5 = top_items(5, "EXPENSE")
    add(
        "top_transactions",
        "What are my top 5 expenses?",
        "Top 5 expenses: " + "; ".join(f"{tx['description']} {inr(tx['amount'])}" for tx in top5) + f". Combined total {inr(sum(tx['amount'] for tx in top5))}.",
        [f"{i}. {tx['description']} — {inr(tx['amount'])}" for i, tx in enumerate(top5, start=1)]
        + [f"Combined total: {inr(sum(tx['amount'] for tx in top5))}"],
    )
    top3 = top_items(3, "EXPENSE")
    add(
        "top_transactions",
        "What are my top 3 expenses?",
        "Top 3 expenses: " + "; ".join(f"{tx['description']} {inr(tx['amount'])}" for tx in top3) + f". Combined total {inr(sum(tx['amount'] for tx in top3))}.",
        [f"{i}. {tx['description']} — {inr(tx['amount'])}" for i, tx in enumerate(top3, start=1)]
        + [f"Combined total: {inr(sum(tx['amount'] for tx in top3))}"],
    )
    top3_income = top_items(3, "INCOME")
    add(
        "top_transactions",
        "What are the top 3 income transactions?",
        "Top 3 incomes: " + "; ".join(f"{tx['description']} {inr(tx['amount'])}" for tx in top3_income) + f". Combined total {inr(sum(tx['amount'] for tx in top3_income))}.",
        [f"{i}. {tx['description']} — {inr(tx['amount'])}" for i, tx in enumerate(top3_income, start=1)]
        + [f"Combined total: {inr(sum(tx['amount'] for tx in top3_income))}"],
    )
    matched = period_totals("2026-11-01", "2026-11-01", None)
    add(
        "date_filter",
        "How many transactions did I have on 2026-11-01?",
        f"There was {len(matched)} transaction on 2026-11-01, totaling {inr(totals(matched)[0])}.",
        [f"{len(matched)} transaction", inr(totals(matched)[0]), "2026-11-01", "Monthly salary"],
    )
    total, count = totals(over_2000)
    add(
        "amount_filter",
        "List all transactions over ₹2000",
        f"There are {count} transactions over ₹2,000 totaling {inr(total)}.",
        [f"{count} transactions", inr(total), "Monthly rent", "Clothing store", "D-Mart groceries", "Amazon order"],
    )
    matched = period_totals("2026-11-30", "2026-11-30", "EXPENSE")
    add(
        "date_filter",
        "What was my largest expense on 2026-11-30?",
        f"The expense on 2026-11-30 was {inr(totals(matched)[0])} for Monthly rent.",
        [inr(totals(matched)[0]), "1 transaction", "2026-11-30", "Monthly rent"],
    )
    matched = period_totals("2026-11-01", "2026-11-10", None)
    total, count = totals(matched)
    add(
        "date_filter",
        "How many transactions were there between 2026-11-01 and 2026-11-10?",
        f"There were {count} transactions between 2026-11-01 and 2026-11-10, totaling {inr(total)}.",
        [f"{count} transactions", inr(total), "2026-11-01", "2026-11-10"],
    )

    # ------------------------------------------------------------------
    # 5. Subscription questions (12)
    # ------------------------------------------------------------------
    add(
        "subscriptions",
        "What is my total subscription spending?",
        f"Total subscription spending is {inr(sub_total)}/month across {len(service_facts)} active subscriptions: Netflix {inr(service_facts['Netflix']['monthly'])}/month and YouTube Premium {inr(service_facts['YouTube Premium']['monthly'])}/month.",
        [f"{inr(sub_total)}/month", f"{len(service_facts)} active subscriptions", "Netflix", "YouTube Premium", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "What is my confirmed subscription waste?",
        f"Confirmed subscription waste is {inr(confirmed_waste)}/month because there are no duplicate same-month charges; total subscription spending is {inr(sub_total)}/month.",
        [f"Confirmed subscription waste is {inr(confirmed_waste)}/month", "duplicate", f"{inr(sub_total)}/month"],
    )
    add(
        "subscriptions",
        "How many subscriptions do I have?",
        f"There are {len(service_facts)} active subscriptions: Netflix and YouTube Premium.",
        [f"{len(service_facts)} active subscriptions", "Netflix", "YouTube Premium", f"{inr(sub_total)}/month"],
    )
    add(
        "subscriptions",
        "Which subscriptions do I have and what do they cost?",
        f"Netflix costs {inr(service_facts['Netflix']['monthly'])}/month and YouTube Premium costs {inr(service_facts['YouTube Premium']['monthly'])}/month; total {inr(sub_total)}/month.",
        ["Netflix", f"{inr(service_facts['Netflix']['monthly'])}/month", "YouTube Premium", f"{inr(service_facts['YouTube Premium']['monthly'])}/month", f"{inr(sub_total)}/month"],
    )
    add(
        "subscriptions",
        "Should I cancel Netflix?",
        f"Netflix costs {inr(service_facts['Netflix']['monthly'])}/month. Confirmed subscription waste is {inr(confirmed_waste)}/month, so it is not automatically waste; review usage before cancelling.",
        ["Netflix", f"{inr(service_facts['Netflix']['monthly'])}/month", "not automatically waste", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "Should I cancel YouTube Premium?",
        f"YouTube Premium costs {inr(service_facts['YouTube Premium']['monthly'])}/month. Confirmed subscription waste is {inr(confirmed_waste)}/month, so it is not automatically waste; review usage before cancelling.",
        ["YouTube Premium", f"{inr(service_facts['YouTube Premium']['monthly'])}/month", "not automatically waste", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "Are my subscriptions counted as waste?",
        f"Confirmed subscription waste is {inr(confirmed_waste)}/month; total subscription spending is {inr(sub_total)}/month and recurring subscriptions are not automatically waste.",
        ["not automatically waste", f"{inr(confirmed_waste)}/month", f"{inr(sub_total)}/month", "Netflix", "YouTube Premium"],
    )
    add(
        "subscriptions",
        "How much could I save by cancelling Netflix?",
        f"Netflix costs {inr(service_facts['Netflix']['monthly'])}/month; cancelling it would remove that charge, but confirmed waste is {inr(confirmed_waste)}/month so it is not automatically waste.",
        ["Netflix", f"{inr(service_facts['Netflix']['monthly'])}/month", "not automatically waste", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "List my recurring payments.",
        f"Recurring payments total {inr(sub_total)}/month: Netflix {inr(service_facts['Netflix']['monthly'])}/month and YouTube Premium {inr(service_facts['YouTube Premium']['monthly'])}/month; confirmed waste {inr(confirmed_waste)}/month.",
        [f"{inr(sub_total)}/month", "Netflix", "YouTube Premium", "Netflix", f"{inr(confirmed_waste)}/month"],
    )
    add(
        "subscriptions",
        "What is my subscription share of total expenses?",
        f"Subscriptions are {sub_share}% of total expenses ({inr(sub_total)}/month out of {inr(total_expenses)}).",
        [f"{sub_share}% of total expenses", f"{inr(sub_total)}/month", "Netflix", "YouTube Premium"],
    )
    add(
        "subscriptions",
        "How many active subscriptions do I have and what is the total subscription spending?",
        f"There are {len(service_facts)} active subscriptions (Netflix and YouTube Premium) with total subscription spending of {inr(sub_total)}/month.",
        [f"{len(service_facts)} active subscriptions", f"{inr(sub_total)}/month", "Netflix", "YouTube Premium"],
    )
    add(
        "subscriptions",
        "Should I cancel my subscriptions?",
        f"Total subscription spending is {inr(sub_total)}/month with confirmed waste of {inr(confirmed_waste)}/month; recurring subscriptions are not automatically waste, so review usage before cancelling Netflix or YouTube Premium.",
        [f"{inr(sub_total)}/month", f"{inr(confirmed_waste)}/month", "not automatically waste", "Netflix", "YouTube Premium"],
    )

    # ------------------------------------------------------------------
    # 6. Full analysis and recommendations (6)
    # ------------------------------------------------------------------
    shopping = category_item("SHOPPING")
    base_analysis_checks = [
        inr(total_income),
        inr(total_expenses),
        inr(net_savings),
        f"{savings_percent}%",
        "Rent",
        inr(highest_info["amount"]),
        f"{highest_info['share']}%",
        f"{inr(sub_total)}/month",
        f"{inr(confirmed_waste)}/month",
        "Netflix",
        "YouTube Premium",
        "Three practical saving recommendations",
        "(1)",
        "(2)",
        "(3)",
    ]
    add(
        "full_analysis",
        "Give me a full financial analysis with total income, total expenses, net savings, savings ratio, highest category, subscription breakdown, and 3 saving recommendations.",
        "Complete data-grounded financial analysis with all requested metrics, subscription breakdown, and three personalized recommendations.",
        base_analysis_checks,
    )
    add(
        "full_analysis",
        "What are my total income, total expenses, net savings, and savings ratio?",
        f"Income {inr(total_income)}, expenses {inr(total_expenses)}, net savings {inr(net_savings)}, savings ratio {savings_percent}%.",
        [inr(total_income), inr(total_expenses), inr(net_savings), f"{savings_percent}%"],
    )
    add(
        "full_analysis",
        "What is my highest spending category and its percentage of total expenses?",
        f"Rent is the highest category: {inr(highest_info['amount'])}, {highest_info['share']}% of {inr(total_expenses)}.",
        ["Rent", inr(highest_info["amount"]), f"{highest_info['share']}%", inr(total_expenses)],
    )
    add(
        "full_analysis",
        "Give me 3 practical saving recommendations based on my spending.",
        f"Three recommendations grounded in the data: review {inr(sub_total)}/month subscriptions (confirmed waste {inr(confirmed_waste)}/month), trim Shopping ({inr(shopping['amount'])}), and raise savings toward 25%.",
        [
            "Three practical saving recommendations",
            "(1)",
            "(2)",
            "(3)",
            f"{inr(sub_total)}/month",
            f"{inr(confirmed_waste)}/month",
            "Shopping",
            inr(shopping["amount"]),
            "25%",
            inr(round(total_income * 0.25 - net_savings)),
        ],
    )
    add(
        "full_analysis",
        "Analyze my spending and tell me my total income, expenses, savings ratio, highest category, subscriptions, and whether I should cancel Netflix, with 3 saving tips.",
        "Full analysis plus a Netflix-specific, data-grounded cancellation answer and three recommendations.",
        base_analysis_checks
        + ["Specifically for Netflix", f"{inr(service_facts['Netflix']['monthly'])}/month", "not automatically waste"],
    )
    add(
        "full_analysis",
        "Where did my money go?",
        "Data-grounded spending overview covering income, expenses, savings, categories, subscriptions, and recommendations.",
        base_analysis_checks + ["Groceries", inr(category_item("GROCERIES")["amount"]), "Shopping", inr(shopping["amount"])],
    )

    if not (50 <= len(questions) <= 100):
        raise SystemExit(f"Expected 50-100 questions, got {len(questions)}")
    ids = [item["id"] for item in questions]
    if len(ids) != len(set(ids)):
        raise SystemExit("Duplicate question IDs")

    OUTPUT_PATH.write_text(json.dumps(questions, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(questions)} questions to {OUTPUT_PATH}")
    categories: dict[str, int] = defaultdict(int)
    for item in questions:
        categories[item["category"]] += 1
    for category, count in categories.items():
        print(f"  {category}: {count}")


if __name__ == "__main__":
    main()
