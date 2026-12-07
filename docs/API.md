# API reference

Local base URL: `http://127.0.0.1:8001`. FastAPI interactive documentation should be available at `/docs`.

## Authentication

1. `GET /api/auth/challenge?address=0x…` returns a single-use message.
2. Sign it with MetaMask (`personal_sign`).
3. `POST /api/auth/verify` (`address`, `signature`) returns a JWT.
4. Send `Authorization: Bearer <token>`.

Most read routes accept `?run=<name>`; the default is the most recently modified run.

## Public routes

`GET /api/health`, `GET /api/auth/challenge`, `POST /api/auth/verify`

## Any authenticated user

| Method | Route |
|---|---|
| GET | `/api/auth/me`, `/api/runs`, `/api/global/metrics` |
| GET | `/api/models`, `/api/models/{round}/file` |
| GET | `/api/alerts/causes`, `/api/chain/status`, `/api/ledger`, `/api/trace?round=` |
| POST | `/api/verify`, `/api/verify/tamper` (organisations: global model or their own) |
| GET | `/api/events?token=` (SSE stream) |

## Organisation

| Method | Route |
|---|---|
| GET | `/api/org/status`, `/api/org/metrics`, `/api/org/contributions` |
| GET | `/api/org/alerts`, `/api/org/alerts/{id}` |
| POST | `/api/org/alerts/{id}/acknowledge`, `/qualify`, `/comments`, `/resolve` |
| GET, POST | `/api/org/deployment` |

## Auditor and coordinator

`POST /api/verify/all`, `GET /api/reports/ledger.csv`, `GET /api/overhead`

## Coordinator

| Method | Route (prefix `/api/coord`) |
|---|---|
| GET | `/overview`, `/alerts`, `/audit`, `/infrastructure` |
| GET | `/rounds`, `/decisions`, `/organisations`, `/organisations/{cid}/metrics`, `/simulation` |
| POST | `/rounds/open`, `/rounds/mode`, `/rounds/quorum`, `/rounds/stop` |
| POST | `/decisions/override`, `/decisions/override/{org}/cancel` |
| GET, PUT | `/policy` |
| POST | `/versions/{round}/publish`, `/versions/{round}/withdraw`, `/versions/{round}/annotate` |
| POST | `/organisations/{org}/status`, `/simulation/start`, `/simulation/stop` |
