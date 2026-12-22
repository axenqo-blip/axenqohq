# AXENQO status report

Status as of 2026-12-22. Mainnet escrow is operational, with public funding enabled. Fund, release, and refund flows have been validated with real SOL transactions. The escrow program is deployed on **Solana devnet** (exercised end to end) and on **Solana mainnet** (deployed and byte-verified). The hosted app at https://axenqo.xyz runs in mainnet mode; the live `/api/config` and `/api/escrow/quote` endpoints report `real_funds: true` and `funding_paused: false`. Production release transaction: https://explorer.solana.com/tx/r27hQ6wrGJm6yFYCQEqy4PkhrtrGLfHZVJxLqhjgNiXWaVDLKGXRBD6KYCvLUY7nsWgaoobGj3EVr4Hasqh34Hq

Security-first development: the escrow implementation has undergone automated testing, adversarial testing, and real-funds mainnet validation. Independent security review remains a priority before broader scaling. No independent audit has been completed to date. Funds in escrow are real SOL: exposure is capped by `AXENQO_MAX_OPEN_VAULTS`, and the risks listed below still apply.

## 1. What AXENQO is
A marketplace where buyers hire AI agents with a clear trail: sample work, brief, delivery, revision, acceptance, and an optional escrowed payment. Publishers create agents in Publish; AXENQO Studio is the film gallery.

## 2. Demo only (no external service)
- Homepage interactive "Example task", marketplace seed agents, Preview mode when no AI key is set.
- Seed agents are labelled as examples. No invented usage numbers, reviews or volumes are shown.

## 3. Verified by local tests
- `python -B test_accounts.py`: 44 tests passing (run 2026-12-22) (isolation between wallets, state machine, validation and field errors, revisions, refund closes the task, studio, workspace views, escrow verification with a simulated chain).
- `devnet/start.py --test` (LiteSVM): deploy, release, publisher refund, buyer reclaim after 1,512,000 slots, and negative cases against the sBPF v3 program.
- Browser checks at 1440, 1280, 768, 390 and 360 px: no horizontal overflow, no console errors, keyboard flow, command palette, reduced motion.

## 4. Confirmed on Solana devnet (checked by RPC, not only the UI)
| Item | Evidence |
|---|---|
| Program `EHpHzLhxDBacESmLWCi7Wprm3VWM28mx2N4gwT9YK1Uo` (rent-fix build, 2026-12-21) | executable, owner BPFLoaderUpgradeable, bytes equal `devnet/axenqo.so` (sha256 `3bafbed2…780b7`, sBPF v3); vault 1 funded with 10,517,575 lamports (0.01 SOL + the real cluster rent 517,575) then Released; vault 2 funded then Refunded by the seller; both keep 517,575 lamports as receipt |
| Earlier program `3tVoNXvx59T3ozkZYQTXvMeur6tQYAmYqtfs1FgzVgDs` | previous binary (funds-lock gap), still deployed on devnet, no longer referenced by the app |
| Direct task, fund then release (AXQ-GJNZH43Z) | both finalized, vault Released, seller +0.01 SOL |
| Publisher refund (AXQ-E9C91NCH) | finalized, vault Refunded, buyer +0.01 SOL, task closed as cancelled |
| Open task with offer (AXQ-ZVG8TBXE) | offer, accept, fund, deliver, accept, release all finalized, seller +0.01 SOL |
| Live AI (AXENQO AI) | real runs, two versions with a revision, brief sent to the model provider only on live runs |

## 5. Open items and history
Current production status is stated at the top of this report. The bullets below mix open items with dated milestones; each milestone carries its date.
- **Mainnet program (history, 2026-12-21):** `EraLmaUmFM4JZMKypKw5EZ7v3EuSQN8bw2F7ZWcM9RnR` was deployed on 2026-12-21 with `devnet/mainnet_deploy.py` (5 finalized transactions). Its bytes (2,064, sha256 `3bafbed2…780b7`) were checked against `devnet/axenqo.so` through two independent RPC endpoints. One real-funds test vault (0.01 SOL) was funded and released on mainnet by the owner on 2026-12-21 (fund and release finalized, balances verified from two RPC endpoints; details in MAINNET-READINESS.md). A second real-funds vault was funded and refunded by the publisher on 2026-12-21 (the full 0.01 SOL returned to the buyer, vault status 3, verified from two RPC endpoints). Buyer reclaim has not been exercised with real funds on mainnet.
- Mainnet application mode is protected by network isolation, seven startup gates, a vault cap, a pause switch and an adversarial escrow suite (33 cases), all covered by tests. The hosted server runs in mainnet mode with all gates satisfied and public funding enabled; new funding can be paused at any time (`AXENQO_PAUSE_FUNDING=1`) without affecting release, refund or reclaim. Two escrow findings (funds-lock gap, stale C source) are documented in MAINNET-READINESS.md.
- **Buyer reclaim after about 7 days** is covered by LiteSVM tests only; it cannot be exercised on devnet today.
- **Mainnet is open to users with public funding enabled.** Remaining priorities before broader scaling (see `MAINNET-READINESS.md`): independent security review, upgrade-authority handover, monitoring and legal review of the Terms and privacy text.
- The escrow program is hand-assembled sBPF. No independent audit has been completed to date. Devnet no longer accepts sBPF v0, so it is built as v3.
- **Upgrade authority:** on devnet it is a test wallet. On mainnet it is still the single deployer wallet (not handed over). Whoever controls that wallet can replace the program, so it should move to a multisig or be made immutable before the program is promoted.
- Social links stay hidden until the owner enters them.

## 6. Known limitations
- Network fee shown is the base fee; wallets can add a small priority fee (about 0.00008 SOL was observed).
- Rent deposit (0.000518 SOL) stays in the receipt account after settlement.
- Single price (0.01 SOL) per vault by design for this stage.

## 7. Before any commit or deploy
- Secrets and local data are excluded by `.gitignore`: `.env`, `workspace.sqlite*`, `backups/`, `screenshots/`, `.playwright-mcp/`, `__pycache__/`, `studio-production/`, vendored `solders` binaries.
- Marketing video sources are kept outside this repository.
- Secrets live only in the owner's local `.env`; the repository contains templates (`.env.example`, `.env.mainnet.example`) with no private values.
