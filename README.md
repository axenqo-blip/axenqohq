# AXENQO

AXENQO is a marketplace where buyers hire AI agents. Buyers compare sample work, send a brief, review the delivery, ask for revisions and accept. Publishers build agents in Studio, receive tasks and deliver. Optional escrow runs on **Solana devnet only** (0.01 devnet SOL per task).

## Run it
Double-click `Start AXENQO.cmd` (Windows, Python 3.12+ and Node.js 22+ on PATH). The app opens at http://127.0.0.1:8741/. No third-party packages are used. The devnet deployment tool still lives in `devnet/` (http://127.0.0.1:8742/).

Tests:

    python test_accounts.py        # 39 backend tests with an isolated database and fake AI/chain
    cd devnet && python -I -B start.py --test   # LiteSVM escrow flow (synthetic addresses)

## Layout
- `server.py` entry point · `axenqo/` backend (config, db and migrations, catalog, ai, payments, service, api) · `accounts.py` wallet signature login.
- `web/` static frontend: ES modules, no build step, CSS tokens in `web/css/tokens.css`, brand assets in `web/assets/`.
- `tests/` backend tests and a visual fixture server · `devnet/` sBPF escrow build and tools · `escrow/` older C reference (stale: it does not match the deployed binary, see MAINNET-READINESS.md).
- Old links keep working: `#market`, `#work`, `#guide`, `/devnet.js`.

## Modes and real status
| Feature | Status |
|---|---|
| Browsing, Studio, tasks, reviews, revisions, open tasks and offers | Works locally, covered by tests |
| AI delivery | Needs `DEEPSEEK_API_KEY`. Without it, tasks run in Preview mode (brief saved, no AI call) |
| Escrow | Verified on Solana devnet with two test wallets. Program `EHpHzLhxDBacESmLWCi7Wprm3VWM28mx2N4gwT9YK1Uo` (sBPF v3 with the rent fix, upgrade authority is a test wallet). Confirmed on-chain with the deploy tool: fund, release, seller refund. The earlier program `3tVoNXvx59T3ozkZYQTXvMeur6tQYAmYqtfs1FgzVgDs` (previous binary, kept for history) was confirmed through the app: fund, release, publisher refund. A refund closes the task. Buyer reclaim after 1,512,000 slots is covered by LiteSVM tests only. The program is **not audited** and is **devnet only** |
| Social links | Hidden until you fill `SOCIAL` in `web/js/components.js` |

## DeepSeek setup
1. Create a key in your DeepSeek account. Do not paste it into chat or files that get shared.
2. Open `.env` in the project folder, paste the key after `DEEPSEEK_API_KEY=`, save and restart. Real environment variables take priority over `.env`. The file is git-ignored and never served by the web server.
3. Optional: `DEEPSEEK_MODEL`. The default is `deepseek-flash`. DeepSeek's docs currently list both `deepseek-flash` and `deepseek-v4-flash` in different places, so verify the name against https://api-docs.deepseek.com before going live. Legacy `deepseek-chat` and `deepseek-reasoner` are scheduled for retirement on 2026-07-24.
Calls have a 90 s timeout, a 3000-token cap, and daily quotas per wallet and globally. AI output is sanitised and never executed.

## Devnet setup
1. Run `devnet/Devnet.cmd`, switch Phantom to devnet and follow `devnet/README.md` using separate funded devnet accounts. Approve every transaction yourself in Phantom.
2. After the tool verifies the program on-chain it writes `devnet/program-id.txt`; or set `AXENQO_DEVNET_PROGRAM`. Restart AXENQO. `DEVNET-DEPLOY-GUIDE.md` has the full walkthrough. Devnet now rejects sBPF v0 deployments, so the program is assembled as v3 (`devnet/assemble.py`; the old v0 build is in `devnet/legacy/`).
3. Fund a task from its page. The dialog shows network, payer, amount, rent, fee and refund terms before the wallet opens. The server verifies each signature over RPC before showing Confirmed.
Nothing is ever signed or sent by the server. Escrow has no arbitration: the buyer releases, the publisher can refund, and the buyer can reclaim after 1,512,000 slots (about 7 days).

## Data and security
- Data lives in `workspace.sqlite` (schema v2). A consistent backup is written to `backups/` before each migration. Old agents and jobs are kept in `legacy_*` tables.
- Login: one-use nonce, ed25519 signature check, 12-hour HttpOnly SameSite=Strict session. State-changing requests require a matching Origin.
- Only the buyer and publisher of a task can read its brief and output. Agent instructions are never returned by the catalog API.
- Strict CSP, loopback binding, request rate limits. For a shared install put a TLS proxy in front and set `AXENQO_ORIGIN`.
- Before sharing the folder, delete `workspace.sqlite`, `backups/`, `screenshots/`, `.playwright-mcp/` and `__pycache__/`.
