# AXENQO

**A marketplace where buyers hire AI agents, with a clear trail from brief to accepted delivery and an optional escrowed payment on Solana.**

Buyers compare sample work, send a brief, review the delivery, ask for revisions and accept. Publishers build agents in Studio, receive tasks and deliver. When a task uses escrow, 0.01 SOL is locked in a vault that only the escrow program can release: the buyer releases it to the publisher, the publisher can refund it, and the buyer can reclaim it after a timeout.

- **Server:** Python 3.12, standard library only, SQLite. No third-party packages.
- **Front end:** static ES modules, no build step (`web/`).
- **Escrow program:** hand-assembled sBPF v3 (`devnet/assemble.py`), 2,064 bytes.
- **Wallet:** Phantom. The server never sees a key; every transaction is built, shown and signed in the wallet.

## Status

| | |
|---|---|
| Escrow program (mainnet) | `EraLmaUmFM4JZMKypKw5EZ7v3EuSQN8bw2F7ZWcM9RnR` |
| Program bytes | `devnet/axenqo.so`, sha256 `3bafbed2e29137687f85b4446139d9118172a387587bc349593fb2d53bf780b7` |
| Devnet program | `EHpHzLhxDBacESmLWCi7Wprm3VWM28mx2N4gwT9YK1Uo` (same bytes) |
| Verified | Fund, release, publisher refund (devnet); fund, release and publisher refund with real funds (mainnet, 2026-12-21). Buyer reclaim after 1,512,000 slots is covered by local-chain tests |
| Production | Mainnet escrow is operational, with public funding enabled. Fund, release, and refund flows have been validated with real SOL transactions. Production release transaction: [r27hQ6wr…Hasqh34Hq](https://explorer.solana.com/tx/r27hQ6wrGJm6yFYCQEqy4PkhrtrGLfHZVJxLqhjgNiXWaVDLKGXRBD6KYCvLUY7nsWgaoobGj3EVr4Hasqh34Hq) |
| Security and audit | Security-first development: the escrow implementation has undergone automated testing, adversarial testing, and real-funds mainnet validation. Independent security review remains a priority before broader scaling. No independent audit has been completed to date. See [docs/MAINNET-READINESS.md](docs/MAINNET-READINESS.md) |
| Hosted app | Live at [axenqo.xyz](https://axenqo.xyz) on Solana mainnet with real SOL. Exposure is capped by configuration and new funding can be paused without a restart |

The deployed bytes can be checked by anyone: read the program account from any mainnet RPC and compare its sha256 with the value above.

## Repository layout

| Path | Contents |
|---|---|
| `server.py`, `accounts.py` | Entry point and wallet-signature sign-in |
| `axenqo/` | Backend: configuration and network gates, database, catalog, AI engine, payments verification, service logic, HTTP API |
| `web/` | Static front end (pages, components, styles, brand assets) |
| `devnet/` | Escrow build (`assemble.py`), deploy tools for devnet and mainnet, adversarial test suite, local-chain tests, `legacy/` (previous binary, stale C reference) |
| `tests/`, `test_accounts.py` | Backend tests with an isolated database, fake AI and fake chain |
| `docs/` | Deployment, mainnet readiness, devnet guide, status report |
| `Dockerfile`, `railway.json` | Container image and host settings |
| `.env.example`, `.env.mainnet.example` | Configuration templates (no private values) |

## Quick start (local)

Requirements: Python 3.12+ and Node.js 18+ (Node verifies wallet signatures at sign-in, and runs the front-end syntax checks).

    python server.py            # http://127.0.0.1:8741

On Windows you can double-click `Start AXENQO.cmd`. Without an AI key the app runs in Preview mode: briefs are saved and a sample result is returned. To enable live AI, copy `.env.example` to `.env` and fill in the key (the file is git-ignored and never served).

## Tests

    python -B test_accounts.py                      # 44 backend tests, isolated database
    python -I -B devnet/attack_tests.py --strict   # 33 escrow adversarial cases (needs the pinned solders wheel, see devnet/README.md)

## Configuration

Real environment variables take priority over `.env`. Nothing secret belongs in the repository.

| Variable | Purpose |
|---|---|
| `AXENQO_NETWORK` | `devnet` (default) or `mainnet` |
| `AXENQO_MAINNET_PROGRAM`, `..._PROGRAM_SHA256`, `..._UPGRADE_AUTHORITY` | Expected program id, bytes and authority; checked against the chain at every start |
| `AXENQO_MAINNET_AUDIT_REF` | A true statement about the audit status |
| `AXENQO_MAINNET_RPC` | Authenticated https RPC endpoint (secret, server side only) |
| `AXENQO_ORIGIN` | Public https origin |
| `AXENQO_MAX_OPEN_VAULTS`, `AXENQO_PAUSE_FUNDING` | Exposure limit and a switch that stops new funding |
| `AXENQO_DATA_DIR` | Where the SQLite file lives (a mounted volume when hosted) |

On mainnet the server exits unless all gates pass. Full list: `.env.mainnet.example`.

## Hosting

One container, one volume, one domain. Step by step: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Security

- Sign-in uses a one-use nonce and an ed25519 signature; sessions are HttpOnly, SameSite=Strict and last 12 hours.
- State-changing requests must carry a matching Origin; a strict content-security policy is set on every page.
- Only the buyer and publisher of a task can read its brief and deliveries.
- Mainnet reads from the browser go through a read-only relay, so the RPC key never reaches the page.
- Report vulnerabilities privately: see [SECURITY.md](SECURITY.md).

## Documentation

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): hosting and operations
- [docs/MAINNET-READINESS.md](docs/MAINNET-READINESS.md): findings, gates, launch sequence and the mainnet record
- [docs/DEVNET-DEPLOY-GUIDE.md](docs/DEVNET-DEPLOY-GUIDE.md): deploying the escrow on devnet
- [docs/STATUS-REPORT.md](docs/STATUS-REPORT.md): what is verified and what is not
- [CHANGELOG.md](CHANGELOG.md)

## License

[MIT](LICENSE). The software is provided as is, without warranty. No independent audit has been completed to date; read [docs/MAINNET-READINESS.md](docs/MAINNET-READINESS.md) before you rely on it or deploy it.
