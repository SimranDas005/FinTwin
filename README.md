# FinTwin

FinTwin is a financial analytics platform that helps users upload transaction data, understand spending behavior, detect recurring subscriptions, and review actionable dashboard insights.

The repository contains two runnable applications:

- `fintwin-insights`: a React + Vite frontend dashboard
- `fintwin-backend`: a Spring Boot API service

## What FinTwin Does

- Upload and analyze bank statement CSV files
- Categorize transactions and visualize spending patterns
- Detect recurring subscription payments
- Surface financial health and habit metrics
- Provide authentication-backed user flows for dashboard access

## Tech Stack

- Frontend: React, TypeScript, Vite, Tailwind CSS, shadcn/ui, Recharts, Chart.js
- Backend: Java 17, Spring Boot 3.2, Spring Security, Spring Data JPA, JWT, Apache Commons CSV
- Local Database: H2 for development, with MySQL-ready configuration retained in the backend codebase

## Repository Structure

```text
FINTWIN/
├── fintwin-insights/        # Frontend dashboard
└── fintwin-backend/         # Spring Boot backend
```

## Running Locally

### 1. Start the backend

```bash
cd fintwin-backend/fintwin-backend
mvn spring-boot:run
```

The backend runs on `http://localhost:8080`.

The app is configured to use an in-memory H2 database by default for local development, so no external database is required to start it.

### 2. Start the frontend

```bash
cd fintwin-insights
npm install
npm run dev
```

The frontend runs on `http://localhost:5173`.

## Environment Notes

- Backend API base: `http://localhost:8080/api`
- Frontend proxies API requests to the backend during development
- H2 console is enabled at `http://localhost:8080/h2-console`
- AI assistant: `POST /api/ai/chat` calls an OpenAI-compatible Chat Completions API. Configure:
  - `OPENAI_API_KEY` (required to enable LLM replies)
  - `OPENAI_MODEL` (optional, defaults to `gpt-4o-mini`)
  - `OPENAI_BASE_URL` (optional, defaults to `https://api.openai.com/v1`)
  - `OPENAI_TIMEOUT_SECONDS` (optional, defaults to `20`)
  - `OPENAI_MAX_TOKENS` (optional, defaults to `1400`)
  The AI prompt requires the model to answer every distinct question in a multi-part request and to include the full financial checklist (income, expenses, net savings, savings ratio, highest spending category with amount and percentage, subscription breakdown, and three personalized recommendations) when financial analysis is requested. If the configured provider returns an error (for example HTTP 429 rate limiting) or a truncated reply, the backend returns a complete data-grounded fallback computed from the user's actual stored transactions and dashboard totals. If `OPENAI_API_KEY` is not set, the chat widget uses its own built-in data-grounded fallback.
- Subscription analytics separate **total subscription spending** (all detected recurring subscriptions) from **confirmed subscription waste** (extra duplicate charges for the same service in the same calendar month). Active recurring subscriptions are not automatically treated as waste because bank statements do not contain usage data.

## Core User Flow

1. Register or log in
2. Upload a transaction CSV
3. Review categorized spend data and subscription patterns
4. Explore dashboard insights and financial metrics

## CSV Upload Formats

- **Signed statement**: `date,description,amount` — positive amounts are income, negative amounts are expenses. Expenses are auto-categorized (Groceries, Food & Dining, Shopping, Transport, Rent, Utilities, Healthcare, Entertainment, Education, Subscriptions, Fitness, etc.) and subscription services are detected automatically.
- **Bank export**: `Date,Description,Category,Type,Amount_INR,Balance_INR` — `Type` (`Credit`/`Debit`) determines income vs expense and the optional `Category` column is mapped to FinTwin categories.
- Separate `Debit`/`Credit` (withdrawal/deposit) columns and common date formats are also supported.
- Valid rows are appended to your transaction history; exact duplicate rows are skipped. Invalid rows are reported in the upload response.

## Sample Data

The repository includes sample CSV files for local testing and UI exploration:

- `fintwin-insights/public/dummy_bank_statement.csv`
- `fintwin-insights/public/dummy_bank_statement_v2.csv`
- `fintwin-backend/fintwin-backend/src/main/resources/sample_transactions.csv`

## Dummy Files To Try

Use the CSV examples below to test the upload flow right away. Save each block as a `.csv` file, then upload it in the dashboard.

### 1. Starter statement

`sample-bank-statement.csv`

```csv
date,description,amount
2026-06-01,Salary Credit,65000
2026-06-02,Netflix,199
2026-06-03,Swiggy,420
2026-06-04,Uber,180
2026-06-05,Amazon,1240
2026-06-06,Spotify,119
2026-06-07,Movie Ticket,350
2026-06-08,Coffee Day,160
```

### 2. Subscription-heavy statement

`sample-subscriptions.csv`

```csv
date,description,amount
2026-06-01,UPI Netflix,199
2026-06-02,UPI Spotify,149
2026-06-03,UPI Prime Video,179
2026-06-04,UPI Gym Membership,999
2026-06-05,UPI Mobile Recharge,299
2026-06-06,UPI Swiggy,512
2026-06-07,UPI Zomato,438
2026-06-08,UPI YouTube Premium,129
```

### 3. Existing repo files you can also use

- `fintwin-insights/public/dummy_bank_statement.csv`
- `fintwin-insights/public/dummy_bank_statement_v2.csv`
- `fintwin-backend/fintwin-backend/src/main/resources/sample_transactions.csv`

These files are already present in the repository and are ready to be downloaded and uploaded through the UI.

## Backend Highlights

- JWT-based authentication
- CSV transaction upload and parsing
- Analytics and dashboard endpoints
- H2-backed local development setup
- Email service wiring with safe defaults for local startup

## Frontend Highlights

- Clean dashboard layout with sidebar and navigation
- Upload flows for transaction data
- Analytics cards and visual summaries
- Subscription and insights views
- Responsive Vite application setup

## API Overview

Common endpoints exposed by the backend include:

- `POST /api/auth/register`
- `POST /api/auth/login`
- `POST /api/transactions/upload`
- `GET /api/transactions`
- `GET /api/analytics/subscriptions`
- `GET /api/analytics/habit-score`
- `GET /api/analytics/credit-score`
- `GET /api/dashboard/overview`
- `POST /api/ai/chat` (authenticated LLM-backed financial assistant)

## Troubleshooting

- If the backend does not start, confirm that port `8080` is free.
- If you want to inspect the local database, open the H2 console at `/h2-console`.
- If the frontend cannot reach the API, verify that the backend is running on `http://localhost:8080`.

## Contributing

This project is structured to be easy to extend. Good next additions would be better analytics models, persisted user data, production-grade secrets management, and deployment automation.

## License

No license file is included yet. Add one before public distribution if needed.
