from __future__ import annotations

import http.client
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from fintwin_ai.data import (  # noqa: E402
    load_transactions_csv,
    transaction_from_mapping,
    transactions_from_mappings,
)
from fintwin_ai.router import answer_question  # noqa: E402
from fintwin_ai.server import create_server  # noqa: E402
from fintwin_ai.tools import TransactionTools, format_inr  # noqa: E402

CSV_PATH = SERVICE_DIR / "data" / "bank_statement_nov_2026.csv"
QUESTIONS_PATH = SERVICE_DIR / "benchmark" / "questions.json"


class DataParsingTests(unittest.TestCase):
    def test_enriched_csv_is_parsed_with_categories_and_subscriptions(self) -> None:
        transactions = load_transactions_csv(CSV_PATH)
        self.assertEqual(len(transactions), 30)
        incomes = [tx for tx in transactions if tx.transaction_type == "INCOME"]
        expenses = [tx for tx in transactions if tx.transaction_type == "EXPENSE"]
        self.assertEqual(len(incomes), 3)
        self.assertEqual(len(expenses), 27)
        self.assertAlmostEqual(sum(tx.abs_amount for tx in incomes), 49700.0)
        self.assertAlmostEqual(sum(tx.abs_amount for tx in expenses), 39060.0)
        netflix = next(tx for tx in transactions if "Netflix" in tx.description)
        youtube = next(tx for tx in transactions if "YouTube" in tx.description)
        self.assertEqual(netflix.category, "SUBSCRIPTIONS")
        self.assertEqual(youtube.category, "SUBSCRIPTIONS")
        self.assertTrue(netflix.subscription)
        self.assertTrue(youtube.subscription)

    def test_signed_amounts_and_unsigned_keyword_detection(self) -> None:
        signed = transactions_from_mappings(
            [
                {"date": "2026-11-01", "description": "Salary credited", "amount": "42000"},
                {"date": "2026-11-02", "description": "BigBasket groceries", "amount": "-1850"},
                {"date": "2026-11-03", "description": "Rent paid", "amount": "(12000)"},
            ]
        )
        by_description = {tx.description: tx for tx in signed}
        self.assertEqual(by_description["Salary credited"].transaction_type, "INCOME")
        self.assertEqual(by_description["BigBasket groceries"].transaction_type, "EXPENSE")
        self.assertEqual(by_description["BigBasket groceries"].category, "GROCERIES")
        self.assertEqual(by_description["Rent paid"].transaction_type, "EXPENSE")
        self.assertEqual(by_description["Rent paid"].amount, 12000.0)
        self.assertEqual(by_description["Rent paid"].category, "RENT")

    def test_unknown_dates_and_missing_descriptions_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            transaction_from_mapping({"date": "not-a-date", "description": "X", "amount": -10})
        with self.assertRaises(ValueError):
            transaction_from_mapping({"date": "2026-11-01", "description": "", "amount": -10})


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tools = TransactionTools(load_transactions_csv(CSV_PATH))

    def test_summary_matches_sample_statement(self) -> None:
        summary = self.tools.get_summary()
        self.assertEqual(summary["total_income"], 49700.0)
        self.assertEqual(summary["total_expenses"], 39060.0)
        self.assertEqual(summary["net_savings"], 10640.0)
        self.assertEqual(summary["savings_ratio_percent"], 21)
        self.assertEqual(summary["transaction_count"], 30)
        self.assertEqual(summary["average_expense"], 1446.67)
        self.assertEqual(summary["largest_expense"]["description"], "Monthly rent")
        self.assertEqual(summary["largest_income"]["description"], "Monthly salary")

    def test_category_breakdown_and_filtering(self) -> None:
        breakdown = self.tools.category_breakdown()
        categories = {item["category"]: item for item in breakdown["categories"]}
        self.assertEqual(categories["RENT"]["amount"], 12000.0)
        self.assertEqual(categories["RENT"]["share_percent"], 31)
        self.assertEqual(categories["GROCERIES"]["amount"], 5865.0)
        self.assertEqual(categories["GROCERIES"]["count"], 3)
        self.assertEqual(categories["SUBSCRIPTIONS"]["amount"], 798.0)

        pharmacy = self.tools.filter_transactions(merchant="pharmacy", tx_type="EXPENSE")
        self.assertEqual(pharmacy["count"], 2)
        self.assertEqual(pharmacy["total_amount"], 705.0)

        over_2000 = self.tools.filter_transactions(tx_type="EXPENSE", min_amount=2000)
        self.assertEqual(over_2000["count"], 4)
        self.assertEqual(over_2000["total_amount"], 19839.0)

        salary = self.tools.filter_transactions(merchant="salary", tx_type="INCOME")
        self.assertEqual(salary["count"], 1)
        self.assertEqual(salary["total_amount"], 42000.0)

    def test_subscription_spending_is_separate_from_confirmed_waste(self) -> None:
        subscriptions = self.tools.get_subscriptions()
        self.assertEqual(subscriptions["total_subscription_spending"], 798.0)
        self.assertEqual(subscriptions["confirmed_waste"], 0.0)
        self.assertEqual(subscriptions["count"], 2)

        duplicate_rows = [
            {"date": "2026-11-04", "description": "Netflix subscription", "amount": 649, "type": "Debit"},
            {"date": "2026-11-27", "description": "Netflix subscription", "amount": 649, "type": "Debit"},
            {"date": "2026-11-18", "description": "YouTube Premium", "amount": 149, "type": "Debit"},
        ]
        duplicate_tools = TransactionTools(transactions_from_mappings(duplicate_rows))
        duplicate_summary = duplicate_tools.get_subscriptions()
        # Average monthly amount per service still totals 798; the extra same-month
        # Netflix charge is the only confirmed waste (649).
        self.assertEqual(duplicate_summary["total_subscription_spending"], 798.0)
        self.assertEqual(duplicate_summary["confirmed_waste"], 649.0)

    def test_money_format_uses_indian_grouping_and_half_up_rounding(self) -> None:
        self.assertEqual(format_inr(49700), "₹49,700")
        self.assertEqual(format_inr(1234567), "₹12,34,567")
        self.assertEqual(format_inr(352.5), "₹353")


class RouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transactions = load_transactions_csv(CSV_PATH)

    def test_full_analysis_answers_every_checklist_item_from_data(self) -> None:
        result = answer_question(
            "Give me a full financial analysis with total income, total expenses, net savings, "
            "savings ratio, highest category, subscription breakdown, and 3 saving recommendations.",
            self.transactions,
        )
        self.assertTrue(result["handled"])
        answer = result["answer"]
        for fact in (
            "₹49,700",
            "₹39,060",
            "₹10,640",
            "21%",
            "Rent",
            "₹12,000",
            "31%",
            "₹798/month",
            "₹0/month",
            "Netflix",
            "YouTube Premium",
            "Three practical saving recommendations",
            "(1)",
            "(2)",
            "(3)",
        ):
            self.assertIn(fact, answer)
        tool_names = [call["tool"] for call in result["tool_calls"]]
        self.assertEqual(
            tool_names,
            ["get_summary", "get_highest_spending_category", "category_breakdown", "get_subscriptions"],
        )

    def test_netflix_cancellation_does_not_call_recurring_subscriptions_waste(self) -> None:
        result = answer_question("Should I cancel Netflix?", self.transactions)
        self.assertTrue(result["handled"])
        answer = result["answer"]
        self.assertIn("₹649/month", answer)
        self.assertIn("not automatically waste", answer)
        self.assertIn("₹0/month", answer)
        self.assertEqual([call["tool"] for call in result["tool_calls"]], ["get_subscription"])

    def test_merchant_and_date_filters_use_stored_transactions(self) -> None:
        merchant = answer_question("How much did I spend at BigBasket?", self.transactions)
        self.assertIn("₹1,850", merchant["answer"])
        self.assertIn("2026-11-02", merchant["answer"])

        period = answer_question(
            "How much did I spend between 2026-11-01 and 2026-11-10?", self.transactions
        )
        self.assertIn("₹8,323", period["answer"])
        self.assertIn("9 transactions", period["answer"])

        threshold = answer_question("How many transactions were over ₹2000?", self.transactions)
        self.assertIn("₹19,839", threshold["answer"])
        self.assertIn("4 transactions", threshold["answer"])

    def test_compound_metrics_plus_cancellation_question_answers_every_part(self) -> None:
        result = answer_question(
            "What are my total income, total expenses, and highest spending category? "
            "Also should I cancel Netflix?",
            self.transactions,
        )
        self.assertTrue(result["handled"])
        answer = result["answer"]
        for fact in (
            "₹49,700",
            "₹39,060",
            "Rent",
            "₹12,000",
            "31%",
            "Netflix",
            "₹649/month",
            "not automatically waste",
        ):
            self.assertIn(fact, answer)
        self.assertIn("Three practical saving recommendations", answer)

    def test_unknown_question_is_left_for_caller_fallback(self) -> None:
        result = answer_question("Tell me a joke about penguins.", self.transactions)
        self.assertFalse(result["handled"])
        self.assertEqual(result["tool_calls"], [])

    def test_every_known_answer_benchmark_question_passes(self) -> None:
        questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(questions), 50)
        self.assertLessEqual(len(questions), 100)
        failures = []
        for item in questions:
            result = answer_question(item["question"], self.transactions)
            answer = result["answer"].lower()
            missing = [check for check in item["must_include"] if check.lower() not in answer]
            if not result["handled"] or missing:
                failures.append((item["id"], item["question"], missing))
        self.assertEqual(failures, [])


class HttpServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.transactions = load_transactions_csv(CSV_PATH)
        cls.server = create_server("127.0.0.1", 0, cls.transactions)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request_json(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_health_endpoint(self) -> None:
        status, payload = self.request_json("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["default_transaction_count"], 30)

    def test_ask_endpoint_returns_answer_tools_latency_and_zero_cost_usage(self) -> None:
        status, payload = self.request_json(
            "POST",
            "/ask",
            {
                "question": "What is my total income?",
                "transactions": [tx.to_dict() for tx in self.transactions],
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["handled"])
        self.assertIn("₹49,700", payload["answer"])
        self.assertEqual(payload["tool_calls"][0]["tool"], "get_summary")
        self.assertGreaterEqual(payload["latency_ms"], 0)
        self.assertEqual(payload["usage"]["cost_usd"], 0.0)
        self.assertEqual(payload["usage"]["input_tokens"], 0)
        self.assertEqual(payload["transaction_count"], 30)

    def test_ask_endpoint_uses_default_dataset_when_transactions_omitted(self) -> None:
        status, payload = self.request_json("POST", "/ask", {"question": "What is my total subscription spending?"})
        self.assertEqual(status, 200)
        self.assertIn("₹798/month", payload["answer"])

    def test_ask_endpoint_accepts_chunked_request_body(self) -> None:
        # Java's RestClient can send a chunked request body when no Content-Length
        # header is set; the stdlib server must decode that transparently.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            body_chunks = [
                b'{"question":"What is my total income?",',
                b'"transactions":[{"date":"2026-11-01","description":"Salary","amount":42000,"type":"INCOME","category":"INCOME","subscription":false}]}',
            ]
            connection.request(
                "POST",
                "/ask",
                body=iter(body_chunks),
                headers={"Content-Type": "application/json"},
                encode_chunked=True,
            )
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
        finally:
            connection.close()
        self.assertEqual(response.status, 200)
        self.assertTrue(payload["handled"])
        self.assertIn("₹42,000", payload["answer"])

    def test_invalid_requests_return_json_errors(self) -> None:
        status, payload = self.request_json("POST", "/ask", {"question": " "})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "question_required")

        status, payload = self.request_json(
            "POST",
            "/ask",
            {"question": "Hi", "transactions": [{"date": "bad-date", "description": "X", "amount": 1}]},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "invalid_transactions")

        status, payload = self.request_json("GET", "/does-not-exist")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "not_found")


if __name__ == "__main__":
    unittest.main()
