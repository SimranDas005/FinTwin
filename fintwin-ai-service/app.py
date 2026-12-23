#!/usr/bin/env python3
"""Run FinTwin's local tool-calling AI service.

Usage:
    python app.py

Environment variables:
    PORT                 HTTP port (default: 8000 or Render's PORT)
    HOST                 Bind host (default: 0.0.0.0)
    FIN_TWIN_DATA_PATH   Optional CSV used when /ask omits `transactions`
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from fintwin_ai.data import load_transactions_csv  # noqa: E402
from fintwin_ai.server import create_server  # noqa: E402


def main() -> None:
    data_path = Path(os.environ.get("FIN_TWIN_DATA_PATH", SERVICE_ROOT / "data" / "bank_statement_nov_2026.csv"))
    transactions = load_transactions_csv(data_path) if data_path.exists() else []
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = create_server(host, port, transactions)
    print(
        f"FinTwin local tool-calling AI service listening on http://{host}:{port} "
        f"with {len(transactions)} default transactions",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
