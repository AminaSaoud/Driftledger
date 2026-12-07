# Installation and usage

Run all commands from the repository root, because `config.yaml` is resolved relative to the current directory.

## Prerequisites

| Tool | Needed for |
|---|---|
| Python (3.12 recommended) | everything |
| Docker and Docker Compose | Besu, IPFS, contract compilation |
| Node.js and npm | web portal only |
| MetaMask | portal login |

## 1. Python environment

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux / macOS
pip install -r requirements.txt
```

`requirements.txt` is a full freeze produced on Windows. On Linux or macOS, remove the `pywin32` line first. The file is UTF-16 encoded.

## 2. Simulation only

```bash
python -m experiments.centralized_baseline    # centralised baseline
python experiments/run_single.py --scenario A
```

## 3. Blockchain and IPFS (optional)

```bash
python blockchain/besu/setup_network.py       # once, with Docker running
cd blockchain/besu
docker compose up -d
cd ../..
```

| Service | Address |
|---|---|
| Besu RPC (node1 to node4) | ports 8545 to 8548 |
| IPFS API | `127.0.0.1:5001` |
| IPFS gateway | `127.0.0.1:8090` |

Then enable the options in `config.yaml`:

```yaml
blockchain:
  enabled: true
ipfs:
  enabled: true     # independent of the blockchain
```

`setup_network.py` options: `--block-period N` (seconds per block, default 1) and `--force` (regenerates keys and **resets the chain**).

After editing `DriftLedger.sol`, recompile with `python blockchain/compile.py`.

## 4. Web portal

Terminal 1, API:

```bash
python -m uvicorn api.main:app --port 8001
```

Terminal 2, frontend:

```bash
npm --prefix web install
npm --prefix web run dev
```

Open `http://localhost:5173`. Use `DRIFTLEDGER_API_URL` to change the API address.

Run `setup_network.py` first: it creates the roles and the session secret. Import **only these test keys** into MetaMask:

| Role | Key |
|---|---|
| Coordinator | `DRIFTLEDGER_PRIVATE_KEY` in `blockchain/besu/.env` |
| Organisation K | `blockchain/besu/network/clients/client_K.key` |
| Auditor | `blockchain/besu/network/auditor/auditor.key` |

## 5. Tests

```bash
python -m pytest
python -m pytest tests/test_partition.py::test_iid_balanced   # single test
npm --prefix web run build                                    # TypeScript check
```

Tests that depend on Besu or IPFS are skipped when those services are unavailable.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `WinError 1450`, "quorum non atteint" | Not enough memory for Ray workers. Free RAM and relaunch. |
| Containers `Exited` after a Docker restart | Run `docker compose up -d` again. |
| "Invalid block header: timestamp" | Temporary message while QBFT resyncs. |
| Dirichlet partition error | Each client needs at least 500 rows: raise `max_rows` or use `partition: iid`. |
| Port 8001 or 5173 in use | Change the API port and `DRIFTLEDGER_API_URL`, or free port 5173. |
| Ledger unavailable (503) | Node stopped, or chain erased by `docker compose down -v`. |

> `docker compose down -v` erases the chain **and** the IPFS store.
