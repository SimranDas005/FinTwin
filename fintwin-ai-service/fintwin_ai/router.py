"""Small local tool-calling controller for transaction questions.

The controller interprets a user's question, chooses deterministic tools that
operate on the transaction dataset, and composes an answer strictly from the
tool outputs. No answer values are stored in this module.
"""

from __future__ import annotations

import re
from typing import Any

from .data import (
    Transaction,
    canonical_category_query,
    category_label,
    normalize_compact,
    normalize_text,
)
from .tools import TransactionTools, format_inr, format_percent_ratio

AUD = "tool_call"


def _call(
    calls: list[dict[str, Any]],
    results: dict[str, Any],
    key: str,
    tool: str,
    arguments: dict[str, Any],
    function,
) -> Any:
    result = function(**arguments)
    calls.append({"tool": tool, "arguments": arguments, "result": result})
    results[key] = result
    return result


def _iso_dates(q: str) -> list[str]:
    return re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", q)


def _extract_limit(q: str) -> int:
    match = re.search(r"\b(?:top|largest|biggest|highest)\s+(\d+)\b", q)
    if match:
        return max(1, min(50, int(match.group(1))))
    return 5


def _extract_threshold(q: str) -> tuple[float | None, float | None]:
    cleaned = q.replace(",", "")
    min_amount = None
    max_amount = None
    over = re.search(
        r"(?:over|above|more\s+than|greater\s+than|exceeding|at\s+least|>=?)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)",
        cleaned,
    )
    under = re.search(
        r"(?:under|below|less\s+than|at\s+most|up\s+to|<=?)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)",
        cleaned,
    )
    if over:
        min_amount = float(over.group(1))
    if under:
        max_amount = float(under.group(1))
    return min_amount, max_amount


# Unambiguous transaction-description aliases. Ambiguous category words such
# as "groceries", "rent", "transport", "shopping" are handled by the category
# tool instead.
MERCHANT_ALIASES: tuple[tuple[str, str], ...] = (
    ("bigbasket", "bigbasket"),
    ("big basket", "bigbasket"),
    ("d-mart", "d-mart"),
    ("dmart", "d-mart"),
    ("d mart", "d-mart"),
    ("grocery store", "grocery store"),
    ("uber", "uber"),
    ("ola", "ola"),
    ("cab ride", "cab"),
    ("cab", "cab"),
    ("metro recharge", "metro"),
    ("metro", "metro"),
    ("fuel", "fuel"),
    ("petrol", "petrol"),
    ("diesel", "diesel"),
    ("cafe coffee day", "cafe coffee day"),
    ("coffee day", "cafe coffee day"),
    ("electricity bill", "electricity"),
    ("electricity", "electricity"),
    ("water bill", "water bill"),
    ("mobile phone bill", "mobile phone"),
    ("mobile bill", "mobile phone"),
    ("phone bill", "mobile phone"),
    ("amazon order", "amazon"),
    ("amazon", "amazon"),
    ("swiggy", "swiggy"),
    ("restaurant dinner", "restaurant dinner"),
    ("zomato", "zomato"),
    ("food delivery", "food delivery"),
    ("pharmacy", "pharmacy"),
    ("gym membership", "gym"),
    ("movie tickets", "movie tickets"),
    ("movie ticket", "movie tickets"),
    ("weekend outing", "weekend outing"),
    ("book purchase", "book purchase"),
    ("online course", "online course"),
    ("clothing store", "clothing store"),
    ("clothing", "clothing store"),
    ("monthly rent", "monthly rent"),
    ("salary", "salary"),
    ("freelance payment", "freelance"),
    ("freelance", "freelance"),
    ("upi transfer", "upi transfer"),
    ("from friend", "upi transfer"),
)

SERVICE_ALIASES: tuple[tuple[str, str], ...] = (
    ("netflix", "Netflix"),
    ("spotify", "Spotify"),
    ("youtube premium", "YouTube Premium"),
    ("youtube", "YouTube Premium"),
    ("amazon prime", "Amazon Prime"),
    ("prime video", "Amazon Prime"),
    ("hotstar", "Disney+ Hotstar"),
    ("disney", "Disney+ Hotstar"),
    ("zee5", "ZEE5"),
    ("sonyliv", "SonyLIV"),
    ("apple music", "Apple Music"),
    ("apple tv", "Apple TV+"),
    ("microsoft 365", "Microsoft 365"),
    ("office 365", "Microsoft 365"),
    ("google one", "Google One"),
    ("adobe", "Adobe Creative Cloud"),
    ("dropbox", "Dropbox"),
    ("slack", "Slack"),
    ("notion", "Notion"),
    ("github", "GitHub"),
    ("icloud", "iCloud+"),
    ("chatgpt", "ChatGPT Plus"),
)

CATEGORY_ALIASES_FOR_QUESTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("GROCERIES", ("groceries", "grocery", "grocery spending")),
    ("FOOD_DINING", ("food & dining", "food and dining", "food dining", "dining out", "dining", "restaurants", "eating out")),
    ("SHOPPING", ("shopping",)),
    ("TRANSPORT", ("transport", "transportation")),
    ("RENT", ("rent",)),
    ("UTILITIES", ("utilities", "utility bills", "utility bill")),
    ("HEALTHCARE", ("healthcare", "health care", "medical expenses")),
    ("ENTERTAINMENT", ("entertainment",)),
    ("EDUCATION", ("education",)),
    ("FITNESS", ("fitness",)),
    ("MISCELLANEOUS", ("miscellaneous",)),
)


def _contains_phrase(q: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", q) is not None


def _detect_merchant(q: str) -> str | None:
    # Longest aliases first so "amazon order" wins over "amazon".
    for alias, merchant in sorted(MERCHANT_ALIASES, key=lambda item: (-len(item[0]), item[0])):
        if _contains_phrase(q, alias):
            return merchant
    return None


def _detect_service(q: str) -> str | None:
    for alias, service in sorted(SERVICE_ALIASES, key=lambda item: (-len(item[0]), item[0])):
        if _contains_phrase(q, alias):
            return service
    return None


def _detect_category(q: str) -> str | None:
    for category, aliases in CATEGORY_ALIASES_FOR_QUESTIONS:
        for alias in aliases:
            if _contains_phrase(q, alias):
                return category
    return None


def _wants_income(q: str) -> bool:
    patterns = (
        r"\btotal income\b",
        r"\bincome total\b",
        r"\btotal earnings\b",
        r"\bmonthly income\b",
        r"\bwhat is my income\b",
        r"\bhow much (?:is|was) my income\b",
        r"\bhow much did i earn in total\b",
        r"\bhow much do i earn\b",
        r"\bhow much income (?:did i|do i|have i) (?:earn|receive|received|make|made|have)\b",
        r"\btotal money did i (?:earn|make|receive)\b",
    )
    return any(re.search(p, q) for p in patterns)


def _wants_expenses(q: str) -> bool:
    patterns = (
        r"\btotal expenses?\b",
        r"\bexpenses total\b",
        r"\btotal spending\b",
        r"\btotal spend\b",
        r"\bspent in total\b",
        r"\bspend in total\b",
        r"\bspent overall\b",
        r"\btotal amount did i spend\b",
        r"\btotal money did i spend\b",
        r"\bhow much did i spend overall\b",
        r"\bhow much did i spend in total\b",
        r"\bwhat (?:are|were) my (?:total )?expenses\b",
        r"\bhow much (?:are|were) my (?:total )?expenses\b",
    )
    return any(re.search(p, q) for p in patterns)


def _detect_summary_fields(q: str) -> list[str]:
    # Incidental "... of total expenses/income" mentions belong to ratio/share
    # questions, not to a request for the absolute totals.
    scoped = re.sub(
        r"(?:percentage|percent|share|%)\s+of\s+(?:my\s+)?total\s+(?:income|expenses?)",
        " ",
        q,
    )
    fields: list[str] = []
    if _wants_income(scoped):
        fields.append("total_income")
    if _wants_expenses(scoped):
        fields.append("total_expenses")
    if re.search(
        r"\b(?:net savings?|net saving|total savings?|how much did i save|how much have i saved|"
        r"how much are my savings|savings amount|saved in total)\b",
        q,
    ):
        fields.append("net_savings")
    if re.search(
        r"\b(?:savings? ratio|savings? rate|percentage of income did i save|"
        r"percent of income did i save|how much of my income did i save)\b",
        q,
    ):
        fields.append("savings_ratio")
    if re.search(r"\bhow many (?:total )?transactions\b", q) and not re.search(
        r"\b(?:income|expense)\s+transactions\b", q
    ):
        fields.append("transaction_count")
    if re.search(r"\bhow many income (?:transactions|entries)\b", q):
        fields.append("income_transaction_count")
    if re.search(r"\bhow many expense (?:transactions|entries)\b", q):
        fields.append("expense_transaction_count")
    if re.search(r"\baverage (?:monthly )?(?:expense|expenses|spending|spend)\b", q):
        fields.append("average_expense")
    if re.search(r"\baverage (?:monthly )?income\b", q):
        fields.append("average_income")
    if re.search(r"\b(?:largest|biggest|highest) expense\b|\bmost expensive transaction\b", q):
        fields.append("largest_expense")
    if re.search(r"\b(?:largest|biggest|highest) income\b|\blargest credit\b", q):
        fields.append("largest_income")
    return fields


def _wants_highest_category(q: str) -> bool:
    patterns = (
        r"\bhighest (?:spending )?category\b",
        r"\bbiggest (?:spending )?category\b",
        r"\blargest (?:spending )?category\b",
        r"\btop (?:spending )?category\b",
        r"\bmost spent category\b",
        r"\bwhich category (?:did i|do i|have i) (?:spend|spent) (?:the )?most\b",
        r"\bwhere did (?:most of )?my money go\b",
        r"\bwhere is most of my money going\b",
        r"\bwhat category did i spend (?:the )?most on\b",
    )
    return any(re.search(p, q) for p in patterns)


def _wants_category_breakdown(q: str) -> bool:
    patterns = (
        r"\bcategory breakdown\b",
        r"\bbreakdown by category\b",
        r"\bspending by category\b",
        r"\bspending breakdown\b",
        r"\bcategory[- ]wise\b",
        r"\ball (?:the )?categories\b",
        r"\bcategory totals?\b",
        r"\bwhich categories did i spend\b",
        r"\bcategories did i spend\b",
        r"\bhow much did i spend (?:in|on) each category\b",
        r"\bexpenses by category\b",
    )
    return any(re.search(p, q) for p in patterns)


def _wants_recommendations(q: str) -> bool:
    patterns = (
        r"\brecommend",
        r"\bsaving tips?\b",
        r"\bmoney[- ]saving tips?\b",
        r"\btips to save\b",
        r"\bhow can i save\b",
        r"\bways to save\b",
        r"\bsavings? (?:suggestions?|advice)\b",
        r"\b(?:3|three) (?:practical )?(?:saving )?(?:tips|recommendations|suggestions)\b",
        r"\bwhat should i do to save\b",
    )
    return any(re.search(p, q) for p in patterns)


def _wants_full_analysis(q: str) -> bool:
    phrases = (
        "financial analysis",
        "financial breakdown",
        "complete analysis",
        "full analysis",
        "analyze my finances",
        "analyse my finances",
        "financial health report",
        "financial overview",
        "financial summary",
        "summary of my finances",
        "overview of my finances",
        "how are my finances",
        "where did my money go",
        "spending review",
        "financial checkup",
        "financial check-up",
        "comprehensive analysis",
    )
    if any(phrase in q for phrase in phrases):
        return True
    return False


def _subscription_answer(summary: dict[str, Any], q: str) -> str:
    services = summary["services"]
    service_text = ", ".join(
        f"{item['service_name']} {format_inr(item['monthly_amount'])}/month"
        f" ({item['occurrence_count']} occurrence{'s' if item['occurrence_count'] != 1 else ''})"
        for item in services
    )
    if not services:
        return (
            "No active subscriptions were found in your stored transactions. "
            "Total subscription spending is ₹0/month and confirmed subscription waste is ₹0/month."
        )
    count = summary["count"]
    parts = [
        f"Total subscription spending is {format_inr(summary['total_subscription_spending'])}/month "
        f"across {count} active subscription{'s' if count != 1 else ''}: {service_text}.",
        f"Confirmed subscription waste is {format_inr(summary['confirmed_waste'])}/month "
        "(based on duplicate or extra same-month subscription charges).",
        f"Subscriptions are {summary['share_of_expenses_percent']}% of total expenses.",
    ]
    if any(word in q for word in ("cancel", "waste", "unnecessary", "worth it", "keep", "drop")):
        parts.append(
            "Recurring subscriptions are not automatically waste because bank statements "
            "do not show usage; review each service before cancelling, and treat only "
            "confirmed duplicate charges as waste."
        )
    else:
        parts.append(
            "Recurring subscriptions are not automatically waste; confirmed waste only "
            "counts duplicate/extra same-month charges in the stored transactions."
        )
    return " ".join(parts)


def _single_subscription_answer(service: dict[str, Any], q: str) -> str:
    if not service.get("found"):
        return _subscription_answer(service["summary"], q)
    name = service["service_name"]
    monthly = format_inr(service["monthly_amount"])
    occurrences = service["occurrence_count"]
    text = (
        f"{name} costs {monthly}/month from {occurrences} stored "
        f"charge{'s' if occurrences != 1 else ''}."
    )
    if "waste" in q or "cancel" in q or "unnecessary" in q or "worth it" in q:
        if service["confirmed_waste"] > 0:
            text += (
                f" Confirmed subscription waste is {format_inr(service['confirmed_waste'])}/month; "
                "duplicate same-month charges should be reviewed for cancellation or a refund."
            )
        else:
            text += (
                " Confirmed subscription waste is ₹0/month, so it is not automatically waste; "
                "review whether you actually use it before cancelling."
            )
    text += (
        f" Total subscription spending is {format_inr(service['total_subscription_spending'])}/month "
        f"across {service['subscription_count']} subscription"
        f"{'s' if service['subscription_count'] != 1 else ''}, and confirmed subscription waste is "
        f"{format_inr(service['confirmed_waste'])}/month."
    )
    return text


def _format_breakdown(breakdown: dict[str, Any]) -> str:
    items = breakdown["categories"]
    if not items:
        return "No spending categories were found in your stored transactions."
    rendered = ", ".join(
        f"{item['label']} {format_inr(item['amount'])} ({item['share_percent']}%)"
        for item in items
    )
    return (
        f"Expense breakdown across {len(items)} categories: {rendered}. "
        f"Total expenses are {format_inr(breakdown['total_expenses'])}."
    )


def _format_highest(highest: dict[str, Any]) -> str:
    if not highest.get("found"):
        return "No expenses were found in your stored transactions."
    return (
        f"Your highest spending category is {highest['label']} at {format_inr(highest['amount'])}, "
        f"which is {highest['share_percent']}% of total expenses "
        f"({format_inr(highest['total_expenses'])})."
    )


def _format_category(category: dict[str, Any], q: str) -> str:
    if not category.get("found"):
        return f"I could not find that category. {category.get('error', '')}".strip()
    label = category["label"]
    amount = format_inr(category["amount"])
    count = category["count"]
    share = category["share_percent"]
    if "how many" in q or "count" in q:
        return (
            f"You had {count} {label} transaction{'s' if count != 1 else ''} totaling {amount} "
            f"({share}% of total expenses)."
        )
    return (
        f"You spent {amount} on {label} across {count} transaction{'s' if count != 1 else ''} "
        f"({share}% of total expenses)."
    )


def _summary_lines(summary: dict[str, Any], fields: list[str]) -> list[str]:
    lines: list[str] = []
    for field in fields:
        if field == "total_income":
            lines.append(
                f"Your total income is {format_inr(summary['total_income'])} across "
                f"{summary['income_transaction_count']} income "
                f"transaction{'s' if summary['income_transaction_count'] != 1 else ''}."
            )
        elif field == "total_expenses":
            lines.append(
                f"Your total expenses are {format_inr(summary['total_expenses'])} across "
                f"{summary['expense_transaction_count']} expense "
                f"transaction{'s' if summary['expense_transaction_count'] != 1 else ''}."
            )
        elif field == "net_savings":
            lines.append(f"Your net savings are {format_inr(summary['net_savings'])}.")
        elif field == "savings_ratio":
            lines.append(
                f"Your savings ratio is {format_percent_ratio(summary['savings_ratio'])} of income."
            )
        elif field == "transaction_count":
            lines.append(f"You have {summary['transaction_count']} stored transactions in total.")
        elif field == "income_transaction_count":
            lines.append(
                f"You have {summary['income_transaction_count']} income "
                f"transaction{'s' if summary['income_transaction_count'] != 1 else ''}."
            )
        elif field == "expense_transaction_count":
            lines.append(
                f"You have {summary['expense_transaction_count']} expense "
                f"transaction{'s' if summary['expense_transaction_count'] != 1 else ''}."
            )
        elif field == "average_expense":
            lines.append(
                f"Your average expense is {format_inr(summary['average_expense'])} across "
                f"{summary['expense_transaction_count']} expense "
                f"transaction{'s' if summary['expense_transaction_count'] != 1 else ''}."
            )
        elif field == "average_income":
            lines.append(
                f"Your average income is {format_inr(summary['average_income'])} across "
                f"{summary['income_transaction_count']} income "
                f"transaction{'s' if summary['income_transaction_count'] != 1 else ''}."
            )
        elif field == "largest_expense":
            item = summary.get("largest_expense")
            if item:
                lines.append(
                    f"Your largest expense is {format_inr(item['amount'])} for "
                    f"'{item['description']}' on {item['date']} ({item['category_label']})."
                )
            else:
                lines.append("No expenses were found in your stored transactions.")
        elif field == "largest_income":
            item = summary.get("largest_income")
            if item:
                lines.append(
                    f"Your largest income is {format_inr(item['amount'])} from "
                    f"'{item['description']}' on {item['date']}."
                )
            else:
                lines.append("No income transactions were found in your stored transactions.")
    return lines


def _recommendations(
    summary: dict[str, Any],
    breakdown: dict[str, Any],
    subscriptions: dict[str, Any],
) -> list[str]:
    recommendations: list[str] = []
    categories = {item["category"]: item for item in breakdown["categories"]}

    waste = subscriptions["confirmed_waste"]
    if waste > 0:
        recommendations.append(
            f"Review confirmed duplicate subscription waste worth {format_inr(waste)}/month "
            "and cancel or dispute the extra same-month charges."
        )
    else:
        service_bits = ", ".join(
            f"{item['service_name']} ({format_inr(item['monthly_amount'])}/month)"
            for item in subscriptions["services"]
        )
        if service_bits:
            recommendations.append(
                f"Review subscriptions by actual usage rather than assuming recurring means waste: "
                f"total subscription spending is "
                f"{format_inr(subscriptions['total_subscription_spending'])}/month "
                f"({subscriptions['share_of_expenses_percent']}% of expenses) with "
                f"{format_inr(waste)}/month confirmed waste; check {service_bits} before renewing."
            )
        else:
            recommendations.append(
                "No active subscriptions were detected; keep redirecting any recurring "
                "charges you do not use into savings."
            )

    discretionary_order = (
        "SHOPPING",
        "FOOD_DINING",
        "ENTERTAINMENT",
        "FITNESS",
        "SUBSCRIPTIONS",
        "MISCELLANEOUS",
    )
    target = next(
        (
            categories[category]
            for category in discretionary_order
            if category in categories and categories[category]["amount"] > 0
        ),
        None,
    )
    if target:
        cut_amount = round(target["amount"] * 0.20)
        recommendations.append(
            f"Set a monthly cap on {target['label']} ({format_inr(target['amount'])}, "
            f"{target['share_percent']}% of total expenses); trimming it by 20% would free "
            f"about {format_inr(cut_amount)}/month."
        )
    elif categories:
        essential = max(categories.values(), key=lambda item: item["amount"])
        recommendations.append(
            f"Your largest category is {essential['label']} at {format_inr(essential['amount'])}; "
            "review fixed costs there for any negotiable or avoidable portion."
        )
    else:
        recommendations.append(
            "Track expenses consistently so category-level saving opportunities can be identified."
        )

    income = summary["total_income"]
    net_savings = summary["net_savings"]
    if income > 0 and summary["savings_ratio"] < 0.25:
        target_savings = income * 0.25
        gap = round(target_savings - net_savings)
        recommendations.append(
            f"Automate saving at the start of the month to raise your savings ratio from "
            f"{format_percent_ratio(summary['savings_ratio'])} toward 25%, which needs about "
            f"{format_inr(gap)} more per month based on your {format_inr(income)} income."
        )
    elif net_savings > 0:
        recommendations.append(
            f"Protect your {format_percent_ratio(summary['savings_ratio'])} savings ratio by "
            f"automating the current {format_inr(net_savings)} monthly net savings."
        )
    else:
        recommendations.append(
            f"Your expenses exceed income by {format_inr(abs(net_savings))}; focus first on "
            "essential-category budgeting and pause non-essential spending until cash flow is positive."
        )

    return recommendations[:3]


def _full_analysis_answer(
    q: str,
    calls: list[dict[str, Any]],
    results: dict[str, Any],
    tools: TransactionTools,
) -> dict[str, Any]:
    summary = _call(calls, results, "summary", "get_summary", {}, tools.get_summary)
    highest = _call(
        calls, results, "highest_category", "get_highest_spending_category", {}, tools.get_highest_spending_category
    )
    breakdown = _call(calls, results, "category_breakdown", "category_breakdown", {}, tools.category_breakdown)
    subscriptions = _call(calls, results, "subscriptions", "get_subscriptions", {}, tools.get_subscriptions)

    parts = [
        "Financial analysis from your stored transactions:",
        *(_summary_lines(summary, [
            "total_income",
            "total_expenses",
            "net_savings",
            "savings_ratio",
        ])),
        _format_highest(highest),
        _format_breakdown(breakdown),
        _subscription_answer(subscriptions, q),
    ]
    recommendations = _recommendations(summary, breakdown, subscriptions)
    parts.append(
        "Three practical saving recommendations: "
        + " ".join(f"({index}) {text}" for index, text in enumerate(recommendations, start=1))
    )

    service_name = _detect_service(q)
    if service_name and any(word in q for word in ("cancel", "should i", "keep", "waste", "unnecessary")):
        service = _call(
            calls,
            results,
            "service",
            "get_subscription",
            {"service_name": service_name},
            tools.get_subscription,
        )
        if service.get("found"):
            parts.append(
                f"Specifically for {service['service_name']}: it costs "
                f"{format_inr(service['monthly_amount'])}/month and its confirmed waste is "
                f"{format_inr(service['confirmed_waste'])}/month; recurring subscriptions are not "
                "automatically waste, so cancel only if you do not use it."
            )
    return {"answer": " ".join(parts), "handled": True}


def _filter_answer(
    result: dict[str, Any],
    q: str,
    *,
    merchant: str | None,
    start_date: str | None,
    end_date: str | None,
    min_amount: float | None,
    max_amount: float | None,
    tx_type: str | None,
) -> str:
    count = result["count"]
    total = format_inr(result["total_amount"])
    average = format_inr(result["average_amount"])
    verb = "earned" if tx_type == "INCOME" else "spent"
    noun = "transaction" if count == 1 else "transactions"

    if merchant:
        scope = f"matching {merchant}"
    elif start_date and end_date and start_date == end_date:
        scope = f"on {start_date}"
    elif start_date and end_date:
        scope = f"between {start_date} and {end_date}"
    elif start_date:
        scope = f"from {start_date}"
    elif end_date:
        scope = f"through {end_date}"
    elif min_amount is not None and max_amount is not None:
        scope = f"between {format_inr(min_amount)} and {format_inr(max_amount)}"
    elif min_amount is not None:
        scope = f"over {format_inr(min_amount)}"
    elif max_amount is not None:
        scope = f"under {format_inr(max_amount)}"
    else:
        scope = "matching your filters"

    if tx_type == "INCOME" and not merchant:
        lead = f"You received income of {total} across {count} {noun} {scope} (average {average})."
    elif tx_type is None:
        lead = f"You had {count} {noun} {scope}, totaling {total} (average {average})."
    else:
        lead = f"You {verb} {total} across {count} {noun} {scope} (average {average})."

    if count and (merchant or "which" in q or "list" in q or count <= 3):
        details = "; ".join(
            f"{item['date']} {item['description']} {format_inr(item['amount'])}"
            for item in result["transactions"][:10]
        )
        if details:
            lead += f" Details: {details}."
    return lead


def _top_answer(result: dict[str, Any], q: str) -> str:
    items = result["transactions"]
    noun = "income" if result["type"] == "INCOME" else "expense"
    if not items:
        return f"No {noun} transactions were found in your stored transactions."
    label = f"top {len(items)} {noun}{'s' if len(items) != 1 else ''}"
    lines = "; ".join(
        f"{index}. {item['description']} — {format_inr(item['amount'])} ({item['date']}, {item['category_label']})"
        for index, item in enumerate(items, start=1)
    )
    return f"Your {label} are: {lines}. Combined total: {format_inr(result['total_amount'])}."


def answer_question(question: str, transactions: list[Transaction]) -> dict[str, Any]:
    q = normalize_text(question)
    if not q:
        return {"answer": "Please ask a question about your transactions.", "handled": False, "tool_calls": []}

    tools = TransactionTools(transactions)
    calls: list[dict[str, Any]] = []
    results: dict[str, Any] = {}

    dates = _iso_dates(q)
    start_date = min(dates) if len(dates) >= 2 else (dates[0] if dates else None)
    end_date = max(dates) if len(dates) >= 2 else (dates[0] if dates else None)
    min_amount, max_amount = _extract_threshold(q)
    merchant = _detect_merchant(q)
    service_name = _detect_service(q)
    category_name = _detect_category(q)
    summary_fields = _detect_summary_fields(q)
    highest_category = _wants_highest_category(q)
    category_breakdown = _wants_category_breakdown(q)
    recommends = _wants_recommendations(q)
    subscription_mentioned = bool(
        re.search(r"\b(?:subscriptions?|recurring (?:payments?|charges?)|autopay)\b", q)
    )
    cancellation_question = any(word in q for word in ("cancel", "should i", "worth it", "keep", "unnecessary"))
    service_question = bool(
        service_name
        and (
            cancellation_question
            or subscription_mentioned
            or any(word in q for word in ("cost", "costs", "charge", "charges", "how much", "price", "monthly"))
        )
    )
    full_analysis = (
        _wants_full_analysis(q)
        or recommends
        or len(summary_fields) >= 3
        or (
            len(summary_fields) >= 2
            and bool(highest_category or category_breakdown or subscription_mentioned or category_name)
        )
        or (
            service_question
            and bool(summary_fields or highest_category or category_breakdown or category_name)
        )
    )

    # 1. Composite analysis requests
    if full_analysis:
        result = _full_analysis_answer(q, calls, results, tools)
        result.update({"tool_calls": calls, "mode": "local-tool-calling"})
        return result

    # 2. Top-N lists (explicit limit, "top expenses", or plural "largest expenses")
    if (
        re.search(r"\b(?:top|largest|biggest|highest)\s+\d+\b", q)
        or re.search(r"\btop\s+(?:expenses?|transactions?|spending|purchases?|income)\b", q)
        or re.search(r"\b(?:largest|biggest|highest)\s+(?:expenses|transactions|purchases)\b", q)
    ):
        limit = _extract_limit(q)
        tx_type = "INCOME" if re.search(r"\b(?:income|credit|credits|salary)\b", q) else "EXPENSE"
        top = _call(
            calls,
            results,
            "top",
            "get_top_transactions",
            {"limit": limit, "tx_type": tx_type},
            tools.get_top_transactions,
        )
        return {
            "answer": _top_answer(top, q),
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    # 3. Specific subscription service questions
    if service_question:
        service = _call(
            calls,
            results,
            "service",
            "get_subscription",
            {"service_name": service_name},
            tools.get_subscription,
        )
        if service.get("found"):
            return {
                "answer": _single_subscription_answer(service, q),
                "handled": True,
                "tool_calls": calls,
                "mode": "local-tool-calling",
            }

    # 4. Generic subscription summary
    if subscription_mentioned:
        subscriptions = _call(
            calls, results, "subscriptions", "get_subscriptions", {}, tools.get_subscriptions
        )
        return {
            "answer": _subscription_answer(subscriptions, q),
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    # 5. Category-level questions
    if highest_category:
        highest = _call(
            calls,
            results,
            "highest_category",
            "get_highest_spending_category",
            {},
            tools.get_highest_spending_category,
        )
        answer = _format_highest(highest)
        # A combined question can also request core totals alongside the top category.
        if summary_fields:
            summary = _call(calls, results, "summary", "get_summary", {}, tools.get_summary)
            answer = " ".join(_summary_lines(summary, summary_fields) + [answer])
        return {
            "answer": answer,
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    if category_breakdown:
        breakdown = _call(
            calls, results, "category_breakdown", "category_breakdown", {}, tools.category_breakdown
        )
        return {
            "answer": _format_breakdown(breakdown),
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    # Merchant/date/threshold filters take precedence over incidental category
    # words inside descriptive merchant names (e.g., "restaurant dinner").
    has_filter_signal = bool(
        dates
        or min_amount is not None
        or max_amount is not None
        or (
            merchant
            and re.search(
                r"\b(?:spend|spent|spending|pay|paid|payment|cost|costs|charge|charged|"
                r"earn|earned|receive|received|transaction|transactions|how many|how much)\b",
                q,
            )
        )
        or (
            merchant
            and re.search(r"\bfrom\s+(?:salary|freelance|my job|upi transfer|a friend)\b", q)
        )
    )

    if category_name and not (merchant and (dates or min_amount is not None or max_amount is not None)):
        # If a specific merchant phrase such as "restaurant dinner" is present,
        # answer that transaction rather than the whole category.
        if not merchant:
            category = _call(
                calls,
                results,
                "category",
                "spending_by_category",
                {"category": category_name},
                tools.spending_by_category,
            )
            return {
                "answer": _format_category(category, q),
                "handled": True,
                "tool_calls": calls,
                "mode": "local-tool-calling",
            }

    # 6. Transaction filtering: merchant, date range, amount threshold, count
    if has_filter_signal:
        q_for_type = q
        if merchant in ("salary", "freelance", "upi transfer") or re.search(
            r"\b(?:earn|earned|earnings|income|receive|received|credit|credited)\b", q_for_type
        ):
            tx_type: str | None = "INCOME"
        elif min_amount is not None or max_amount is not None:
            # Amount-threshold questions ask about spending unless income is explicit.
            tx_type = "EXPENSE"
        elif re.search(r"\b(?:spend|spent|spending|expense|expenses|pay|paid|debit|debited)\b", q_for_type) or merchant:
            tx_type = "EXPENSE"
        else:
            tx_type = None

        arguments = {
            "merchant": merchant,
            "category": None,
            "tx_type": tx_type,
            "start_date": start_date,
            "end_date": end_date,
            "min_amount": min_amount,
            "max_amount": max_amount,
        }
        result = _call(
            calls,
            results,
            "transactions",
            "filter_transactions",
            arguments,
            tools.filter_transactions,
        )
        answer = _filter_answer(
            result,
            q,
            merchant=merchant,
            start_date=start_date,
            end_date=end_date,
            min_amount=min_amount,
            max_amount=max_amount,
            tx_type=tx_type,
        )
        return {
            "answer": answer,
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    # 7. Core summary fields (one or two fields, or combined with optional extras)
    if summary_fields:
        summary = _call(calls, results, "summary", "get_summary", {}, tools.get_summary)
        lines = _summary_lines(summary, summary_fields)
        # Defensive: if "where did my money go" was not treated as full analysis.
        return {
            "answer": " ".join(lines),
            "handled": True,
            "tool_calls": calls,
            "mode": "local-tool-calling",
        }

    # 8. Clearly unsupported question: let callers decide whether to fall back.
    return {
        "answer": (
            "I can answer questions about your stored income, expenses, savings, categories, "
            "merchants, date ranges, amount filters, top transactions, and subscriptions."
        ),
        "handled": False,
        "tool_calls": calls,
        "mode": "local-tool-calling",
    }
