#!/usr/bin/env python3
"""Run FinTwin's local tool-calling service against the known-answer set.

Example:
    python3 benchmark/run_benchmark.py

The benchmark starts the real stdlib HTTP server on an ephemeral localhost port,
sends each question through POST /ask with the 30 stored transactions, checks
every required fact in the returned answer, and records end-to-end latency and
reported model cost.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import threading
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCHMARK_DIR = Path(__file__).resolve().parent
SERVICE_DIR = BENCHMARK_DIR.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from fintwin_ai.data import load_transactions_csv  # noqa: E402
from fintwin_ai.server import create_server  # noqa: E402

DEFAULT_CSV = SERVICE_DIR / "data" / "bank_statement_nov_2026.csv"
DEFAULT_QUESTIONS = BENCHMARK_DIR / "questions.json"
DEFAULT_RESULTS = BENCHMARK_DIR / "results.json"
DEFAULT_REPORT = BENCHMARK_DIR / "BENCHMARK_REPORT.md"


def percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * p
    lower = int(rank)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = rank - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def latency_summary(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "mean_ms": round(statistics.fmean(ordered), 3) if ordered else 0.0,
        "median_ms": round(percentile(ordered, 0.50), 3) if ordered else 0.0,
        "p95_ms": round(percentile(ordered, 0.95), 3) if ordered else 0.0,
        "p99_ms": round(percentile(ordered, 0.99), 3) if ordered else 0.0,
        "max_ms": round(max(ordered), 3) if ordered else 0.0,
        "min_ms": round(min(ordered), 3) if ordered else 0.0,
    }


def post_question(port: int, payload: dict[str, Any], timeout: float = 10.0) -> tuple[dict[str, Any], float]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/ask",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter_ns()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000.0
    return json.loads(raw.decode("utf-8")), elapsed_ms


def missing_checks(answer: str, checks: list[str]) -> list[str]:
    lowered = answer.lower()
    return [check for check in checks if check.lower() not in lowered]


def write_report(
    report_path: Path,
    *,
    questions: list[dict[str, Any]],
    per_question: list[dict[str, Any]],
    summary: dict[str, Any],
    attempts: int,
    warmup: int,
) -> None:
    lines: list[str] = []
    lines.append("# FinTwin AI Service Benchmark Report")
    lines.append("")
    lines.append(f"Generated: {summary['generated_at_utc']}  ")
    lines.append(f"Service mode: `{summary['mode']}` (Python standard-library HTTP server, deterministic tools, no LLM calls)  ")
    lines.append(f"Dataset: [{DEFAULT_CSV.name}](../data/{DEFAULT_CSV.name}) — {summary['transaction_count']} transactions  ")
    lines.append(f"Known-answer questions: [{DEFAULT_QUESTIONS.name}]({DEFAULT_QUESTIONS.name}) — {summary['question_count']} questions  ")
    lines.append(f"Latency sampling: {attempts} measured passes over all questions ({warmup} warm-up requests excluded)  ")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    accuracy = summary["accuracy"]
    lines.append(f"- **Known-answer accuracy:** **{summary['passed']}/{summary['question_count']} ({accuracy * 100:.2f}%)** — handled=true and every required known-answer fact present.")
    lines.append(f"- **Fact checks matched:** {summary['facts_matched']}/{summary['facts_total']} ({summary['fact_accuracy'] * 100:.2f}%)")
    lines.append(f"- **Latency (end-to-end local HTTP, mean / median / p95 / p99):** {summary['client_latency']['mean_ms']} ms / {summary['client_latency']['median_ms']} ms / {summary['client_latency']['p95_ms']} ms / {summary['client_latency']['p99_ms']} ms")
    lines.append(f"- **Server processing latency (mean / median / p95 / p99):** {summary['server_latency']['mean_ms']} ms / {summary['server_latency']['median_ms']} ms / {summary['server_latency']['p95_ms']} ms / {summary['server_latency']['p99_ms']} ms")
    lines.append(f"- **Measured cost:** **${summary['cost_usd_total']:.6f} total**, ${summary['cost_usd_per_question']:.8f} per question ({summary['external_api_calls']} paid external API calls, {summary['total_tokens']} model tokens)")
    lines.append(f"- **Error / fallback count:** {summary['failed']} failures, handled=false count {summary['unhandled_count']}")
    lines.append("")
    lines.append("### How cost was measured")
    lines.append("")
    lines.append("The service runs entirely on deterministic Python tools over the supplied transaction list. It makes no external LLM or embedding calls, so its measured billed cost is $0.000000 and token usage is zero. (`/ask` returns `usage.cost_usd = 0.0` for every request, including `cost_basis`.) A hosted-LLM mode was not configured or benchmarked; its token pricing would need to be measured separately.")
    lines.append("")
    lines.append("### Accuracy by category")
    lines.append("")
    lines.append("| Category | Correct | Total | Accuracy |")
    lines.append("|---|---:|---:|---:|")
    for category, counts in summary["by_category"].items():
        pct = counts["passed"] / counts["total"] * 100 if counts["total"] else 0.0
        lines.append(f"| {category} | {counts['passed']} | {counts['total']} | {pct:.1f}% |")
    lines.append("")
    lines.append("### Latency detail")
    lines.append("")
    lines.append("| Measurement | Min | Mean | Median | P95 | P99 | Max |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for label, key in [("Client end-to-end HTTP", "client_latency"), ("Server processing", "server_latency")]:
        stats = summary[key]
        lines.append(
            f"| {label} (ms) | {stats['min_ms']} | {stats['mean_ms']} | {stats['median_ms']} | "
            f"{stats['p95_ms']} | {stats['p99_ms']} | {stats['max_ms']} |"
        )
    lines.append("")
    lines.append("Latency was measured on the local machine over loopback HTTP (new connection per request, JSON encode/decode and server work included, client-side wall clock). Server latency is the service's own measured processing time. Cloud network latency and cold starts are not included.")
    lines.append("")
    lines.append("### Scope and limitations")
    lines.append("")
    lines.append("- This is a deterministic, auditable tool-calling evaluation on one 30-transaction sample statement; the 95 questions cover the supported intents and were independently computed from the raw CSV by `build_questions.py`.")
    lines.append("- A question is marked correct only when the service reports `handled=true` and every required fact for that question is present in the answer. Free-form questions outside the supported intents return `handled=false` so FinTwin can fall back to its existing LLM/fallback path.")
    lines.append("- The measured cost is $0 because this mode makes no paid LLM or embedding calls. An optional hosted-LLM mode, if added later, would have separate token-based cost and different latency/accuracy characteristics not captured here.")
    lines.append("- Results reflect HTTP loopback latency on the benchmark machine; deployed cloud latency includes additional network, cold-start, and platform overhead.")
    lines.append("")
    lines.append("### Per-question results (accuracy pass)")
    lines.append("")
    lines.append("| ID | Category | Question | Result | Client latency (ms) | Tools called |")
    lines.append("|---|---|---|---|---:|---|")
    for item in per_question:
        result = "PASS" if item["correct"] else "FAIL"
        tools = ", ".join(item["tools"]) if item["tools"] else "—"
        question = item["question"].replace("|", "\\|")
        lines.append(
            f"| {item['id']} | {item['category']} | {question} | {result} | {item['client_latency_ms']:.3f} | {tools} |"
        )
    if summary["failures"]:
        lines.append("")
        lines.append("### Failures")
        lines.append("")
        for failure in summary["failures"]:
            lines.append(f"- **{failure['id']}** `{failure['question']}`: missing `{failure['missing_checks']}`; actual answer: {failure['answer']}")
    lines.append("")
    lines.append("## Reproduce")
    lines.append("")
    lines.append("```bash")
    lines.append("cd fintwin-ai-service")
    lines.append("python3 benchmark/run_benchmark.py")
    lines.append("python3 -m unittest discover -s tests -v")
    lines.append("```")
    lines.append("")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--transactions", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--attempts", type=int, default=3, help="Measured latency passes over all questions")
    parser.add_argument("--warmup", type=int, default=5, help="Warm-up requests before measuring")
    args = parser.parse_args()

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    transactions = load_transactions_csv(args.transactions)
    tx_payload = [tx.to_dict() for tx in transactions]

    server = create_server("127.0.0.1", 0, transactions)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # Warm up the HTTP server and interpreter paths.
        warmup_questions = [
            "What is my total income?",
            "How much did I spend on groceries?",
            "What is my total subscription spending?",
            "Should I cancel Netflix?",
            "What are my top 5 expenses?",
        ]
        for index in range(args.warmup):
            payload = {"question": warmup_questions[index % len(warmup_questions)], "transactions": tx_payload}
            post_question(port, payload)

        per_question: list[dict[str, Any]] = []
        all_client_latencies: list[float] = []
        all_server_latencies: list[float] = []
        total_attempts = 0
        total_cost = 0.0
        total_input_tokens = 0
        total_output_tokens = 0
        external_api_calls = 0
        unhandled_count = 0

        # First pass is the accuracy pass; every pass contributes latency samples.
        for attempt in range(args.attempts):
            for question in questions:
                payload = {"question": question["question"], "transactions": tx_payload}
                response, client_latency_ms = post_question(port, payload)
                total_attempts += 1
                all_client_latencies.append(client_latency_ms)
                server_latency_ms = float(response.get("latency_ms", 0.0))
                all_server_latencies.append(server_latency_ms)

                usage = response.get("usage") or {}
                total_cost += float(usage.get("cost_usd", 0.0) or 0.0)
                total_input_tokens += int(usage.get("input_tokens", 0) or 0)
                total_output_tokens += int(usage.get("output_tokens", 0) or 0)
                external_api_calls += int(usage.get("external_api_calls", 0) or 0)

                if attempt != 0:
                    continue

                answer = str(response.get("answer") or "")
                checks = list(question.get("must_include") or [])
                missing = missing_checks(answer, checks)
                handled = bool(response.get("handled"))
                if not handled:
                    unhandled_count += 1
                correct = handled and not missing
                tools = [call.get("tool", "") for call in (response.get("tool_calls") or [])]
                per_question.append(
                    {
                        "id": question["id"],
                        "category": question["category"],
                        "question": question["question"],
                        "expected_answer": question["expected_answer"],
                        "must_include": checks,
                        "missing_checks": missing,
                        "handled": handled,
                        "correct": correct,
                        "client_latency_ms": round(client_latency_ms, 3),
                        "server_latency_ms": round(server_latency_ms, 3),
                        "tools": tools,
                        "answer": answer,
                        "usage": usage,
                    }
                )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    passed = sum(1 for item in per_question if item["correct"])
    failed = len(per_question) - passed
    facts_total = sum(len(item["must_include"]) for item in per_question)
    facts_matched = facts_total - sum(len(item["missing_checks"]) for item in per_question)
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    for item in per_question:
        by_category[item["category"]]["total"] += 1
        if item["correct"]:
            by_category[item["category"]]["passed"] += 1

    failures = [
        {
            "id": item["id"],
            "question": item["question"],
            "missing_checks": item["missing_checks"],
            "answer": item["answer"],
        }
        for item in per_question
        if not item["correct"]
    ]

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "service": "fintwin-ai-service",
        "mode": "local-tool-calling",
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "transaction_count": len(transactions),
        "question_count": len(questions),
        "attempts": args.attempts,
        "warmup_requests": args.warmup,
        "total_measured_requests": total_attempts,
        "passed": passed,
        "failed": failed,
        "unhandled_count": unhandled_count,
        "accuracy": round(passed / len(questions), 6) if questions else 0.0,
        "facts_total": facts_total,
        "facts_matched": facts_matched,
        "fact_accuracy": round(facts_matched / facts_total, 6) if facts_total else 0.0,
        "by_category": dict(by_category),
        "client_latency": latency_summary(all_client_latencies),
        "server_latency": latency_summary(all_server_latencies),
        "cost_usd_total": round(total_cost, 8),
        "cost_usd_per_question": round(total_cost / len(questions), 10) if questions else 0.0,
        "cost_usd_per_request_all_passes": round(total_cost / total_attempts, 10) if total_attempts else 0.0,
        "input_tokens_total": total_input_tokens,
        "output_tokens_total": total_output_tokens,
        "total_tokens": total_input_tokens + total_output_tokens,
        "external_api_calls": external_api_calls,
        "cost_basis": "local deterministic tool-calling; no paid LLM or embedding calls",
        "failures": failures,
    }

    output = {
        "summary": summary,
        "questions": [
            {
                "id": item["id"],
                "category": item["category"],
                "question": item["question"],
                "expected_answer": item["expected_answer"],
                "must_include": item["must_include"],
                "missing_checks": item["missing_checks"],
                "handled": item["handled"],
                "correct": item["correct"],
                "client_latency_ms": item["client_latency_ms"],
                "server_latency_ms": item["server_latency_ms"],
                "tools": item["tools"],
                "answer": item["answer"],
            }
            for item in per_question
        ],
    }
    args.results.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report(
        args.report,
        questions=questions,
        per_question=per_question,
        summary=summary,
        attempts=args.attempts,
        warmup=args.warmup,
    )

    print(f"Accuracy: {passed}/{len(questions)} ({summary['accuracy'] * 100:.2f}%)")
    print(f"Fact checks: {facts_matched}/{facts_total} ({summary['fact_accuracy'] * 100:.2f}%)")
    print(
        "Client latency ms: "
        f"mean={summary['client_latency']['mean_ms']} median={summary['client_latency']['median_ms']} "
        f"p95={summary['client_latency']['p95_ms']} p99={summary['client_latency']['p99_ms']}"
    )
    print(
        "Server latency ms: "
        f"mean={summary['server_latency']['mean_ms']} median={summary['server_latency']['median_ms']} "
        f"p95={summary['server_latency']['p95_ms']} p99={summary['server_latency']['p99_ms']}"
    )
    print(
        f"Cost: ${summary['cost_usd_total']:.6f} total, "
        f"${summary['cost_usd_per_question']:.8f}/question, "
        f"external_api_calls={summary['external_api_calls']}"
    )
    print(f"Wrote {args.results} and {args.report}")
    if failures:
        print("Failures:")
        for failure in failures:
            print(
                f"  {failure['id']} {failure['question']} missing={failure['missing_checks']} "
                f"answer={failure['answer']!r}"
            )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
