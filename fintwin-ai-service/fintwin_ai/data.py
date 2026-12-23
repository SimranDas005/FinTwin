"""Transaction loading, normalization, categorization and subscription helpers."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable


CATEGORY_LABELS = {
    "GROCERIES": "Groceries",
    "FOOD_DINING": "Food & Dining",
    "FOOD": "Food & Dining",
    "SHOPPING": "Shopping",
    "TRANSPORT": "Transport",
    "RENT": "Rent",
    "UTILITIES": "Utilities",
    "HEALTHCARE": "Healthcare",
    "ENTERTAINMENT": "Entertainment",
    "EDUCATION": "Education",
    "SUBSCRIPTIONS": "Subscriptions",
    "FITNESS": "Fitness",
    "INCOME": "Income",
    "TRANSFERS": "Transfers",
    "MISCELLANEOUS": "Miscellaneous",
}

CATEGORY_ALIASES = {
    "grocery": "GROCERIES",
    "groceries": "GROCERIES",
    "food": "FOOD_DINING",
    "food & dining": "FOOD_DINING",
    "food and dining": "FOOD_DINING",
    "dining": "FOOD_DINING",
    "restaurants": "FOOD_DINING",
    "shopping": "SHOPPING",
    "transport": "TRANSPORT",
    "transportation": "TRANSPORT",
    "rent": "RENT",
    "utilities": "UTILITIES",
    "healthcare": "HEALTHCARE",
    "health": "HEALTHCARE",
    "entertainment": "ENTERTAINMENT",
    "education": "EDUCATION",
    "subscriptions": "SUBSCRIPTIONS",
    "subscription": "SUBSCRIPTIONS",
    "fitness": "FITNESS",
    "income": "INCOME",
    "transfers": "TRANSFERS",
    "transfer": "TRANSFERS",
    "miscellaneous": "MISCELLANEOUS",
    "other": "MISCELLANEOUS",
}

# Ordered keyword rules; the first match wins. This mirrors the Java backend
# categorization for the supported FinTwin categories.
CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("SUBSCRIPTIONS", (
        "subscription", "netflix", "spotify", "youtube premium", "amazon prime",
        "prime video", "hotstar", "disney", "zee5", "sonyliv", "apple music",
        "apple tv", "microsoft 365", "office 365", "google one", "adobe",
        "dropbox", "slack", "notion", "github", "icloud", "youtube",
    )),
    ("FITNESS", ("gym", "fitness", "cultfit", "yoga")),
    ("RENT", ("rent", "landlord")),
    ("UTILITIES", (
        "electricity", "water bill", "mobile phone bill", "phone bill",
        "internet", "broadband", "gas bill", "utility", "utilities",
    )),
    ("HEALTHCARE", ("pharmacy", "hospital", "doctor", "medicine", "clinic", "medical")),
    ("TRANSPORT", ("uber", "ola", "metro", "fuel", "petrol", "diesel", "cab", "train", "bus")),
    ("GROCERIES", ("bigbasket", "grocery", "groceries", "d-mart", "dmart")),
    ("FOOD_DINING", (
        "restaurant", "swiggy", "zomato", "cafe", "coffee", "food delivery",
        "dining", "dinner", "food",
    )),
    ("ENTERTAINMENT", ("movie", "cinema", "weekend outing", "outing", "concert", "game")),
    ("EDUCATION", ("online course", "course", "book purchase", "tuition", "school", "college")),
    ("SHOPPING", ("amazon order", "amazon", "clothing", "flipkart", "shopping")),
]

SUBSCRIPTION_SERVICE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Netflix", ("netflix",)),
    ("Spotify", ("spotify",)),
    ("Amazon Prime", ("amazon prime", "prime video")),
    ("Disney+ Hotstar", ("hotstar", "disney")),
    ("ZEE5", ("zee5",)),
    ("SonyLIV", ("sonyliv",)),
    ("YouTube Premium", ("youtube premium", "youtube")),
    ("Apple Music", ("apple music",)),
    ("Apple TV+", ("apple tv",)),
    ("Microsoft 365", ("microsoft 365", "office 365")),
    ("Google One", ("google one",)),
    ("Adobe Creative Cloud", ("adobe",)),
    ("Dropbox", ("dropbox",)),
    ("Slack", ("slack",)),
    ("Notion", ("notion",)),
    ("GitHub", ("github",)),
    ("iCloud+", ("icloud",)),
    ("ChatGPT Plus", ("chatgpt", "openai")),
]


@dataclass(frozen=True)
class Transaction:
    date: str
    description: str
    amount: float
    transaction_type: str
    category: str
    subscription: bool

    @property
    def abs_amount(self) -> float:
        return abs(self.amount)

    @property
    def month(self) -> str:
        return self.date[:7]

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "description": self.description,
            "amount": self.abs_amount,
            "type": self.transaction_type,
            "category": self.category,
            "subscription": self.subscription,
        }


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def normalize_compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def canonical_category(value: str | None, description: str, transaction_type: str) -> str:
    if transaction_type == "INCOME":
        return "INCOME"
    if value:
        raw = re.sub(r"[\s-]+", "_", value.strip().upper())
        if raw in CATEGORY_LABELS:
            return "FOOD_DINING" if raw == "FOOD" else raw
        alias = CATEGORY_ALIASES.get(normalize_text(value))
        if alias:
            return alias
    normalized = normalize_text(description)
    for category, keywords in CATEGORY_RULES:
        if any(keyword in normalized for keyword in keywords):
            return category
    return "MISCELLANEOUS"


def subscription_service_name(description: str) -> str | None:
    normalized = normalize_text(description)
    for service, keywords in SUBSCRIPTION_SERVICE_RULES:
        if any(keyword in normalized for keyword in keywords):
            return service
    if "subscription" in normalized or "recurring" in normalized:
        cleaned = re.sub(
            r"\b(subscription|recurring|monthly|payment|autopay|auto debit)\b",
            " ",
            normalized,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned.title() if cleaned else "Recurring service"
    return None


def infer_subscription(description: str, category: str, provided: Any = False) -> bool:
    if isinstance(provided, bool):
        if provided:
            return True
    if category == "SUBSCRIPTIONS":
        return True
    return subscription_service_name(description) is not None


def parse_date(value: str) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10:
        candidate = raw[:10]
        try:
            return date.fromisoformat(candidate).isoformat()
        except ValueError:
            pass
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date: {value!r}")


def transaction_from_mapping(raw: dict[str, Any]) -> Transaction:
    description = str(raw.get("description") or raw.get("Description") or "").strip()
    if not description:
        raise ValueError("Transaction description is required")

    raw_type = str(
        raw.get("transactionType") or raw.get("type") or raw.get("Type") or ""
    ).strip().upper()
    raw_amount = raw.get("amount", raw.get("Amount", raw.get("Amount_INR", 0)))
    if isinstance(raw_amount, str):
        raw_amount = raw_amount.replace(",", "").replace("₹", "").strip()
        if raw_amount.startswith("(") and raw_amount.endswith(")"):
            raw_amount = "-" + raw_amount[1:-1]
    numeric_amount = float(raw_amount or 0)

    if raw_type in ("CREDIT", "INCOME"):
        transaction_type = "INCOME"
    elif raw_type in ("DEBIT", "EXPENSE"):
        transaction_type = "EXPENSE"
    else:
        transaction_type = "EXPENSE" if numeric_amount < 0 else "INCOME"

    # Some enriched exports use positive Amount_INR with Credit/Debit Type.
    amount = abs(numeric_amount)

    category = canonical_category(
        raw.get("category") or raw.get("Category"),
        description,
        transaction_type,
    )
    provided_subscription = raw.get(
        "subscription", raw.get("isSubscription", raw.get("Subscription", False))
    )
    if isinstance(provided_subscription, str):
        provided_subscription = provided_subscription.strip().lower() in ("true", "1", "yes")
    subscription = infer_subscription(description, category, provided_subscription)

    return Transaction(
        date=parse_date(str(raw.get("date") or raw.get("transactionDate") or raw.get("Date") or "")),
        description=description,
        amount=amount,
        transaction_type=transaction_type,
        category=category,
        subscription=subscription,
    )


def transactions_from_mappings(rows: Iterable[dict[str, Any]]) -> list[Transaction]:
    transactions = [transaction_from_mapping(row) for row in rows]
    transactions.sort(key=lambda tx: (tx.date, tx.description))
    return transactions


def load_transactions_csv(path: str | Path) -> list[Transaction]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return transactions_from_mappings(rows)


def category_label(category: str | None) -> str:
    if not category:
        return "Miscellaneous"
    key = str(category).strip().upper().replace(" ", "_")
    if key == "FOOD":
        key = "FOOD_DINING"
    return CATEGORY_LABELS.get(key, key.replace("_", " ").title())


def canonical_category_query(value: str) -> str | None:
    normalized = normalize_text(value)
    if normalized in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[normalized]
    key = re.sub(r"[\s-]+", "_", normalized.upper())
    if key in CATEGORY_LABELS:
        return "FOOD_DINING" if key == "FOOD" else key
    return None
