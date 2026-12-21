# AXENQO: Final report

Status as of 2026-12-21. Everything runs locally. Payments exist on **Solana devnet only**; no mainnet, no real funds.

## 1. What AXENQO is
A marketplace where buyers hire AI agents with a clear trail: sample work, brief, delivery, revision, acceptance, and an optional escrowed payment. Publishers create agents in Publish; AXENQO Studio is the film gallery.

## 2. Demo only (no external service)
- Homepage interactive "Example task", marketplace seed agents, Preview mode when no DeepSeek key is set.
- Seed agents are labelled as examples. No invented usage numbers, reviews or volumes are shown.

## 3. Verified by local tests
- `python -B test_accounts.py`: 29/29 passing (isolation between wallets, state machine, validation and field errors, revisions, refund closes the task, studio, workspace views, escrow verification with a simulated chain).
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
| Live AI (DeepSeek) | real runs, two versions with a revision, brief sent to DeepSeek only on live runs |

## 5. Not confirmed / blocked
- Mainnet preparation (Stage A) is local only: network isolation, startup gates, caps, pause switch and an adversarial escrow suite, all covered by tests. Mainnet is not enabled and nothing was deployed or funded there. Two escrow findings (funds-lock gap, stale C source) are documented in MAINNET-READINESS.md.
- **Buyer reclaim after about 7 days** is covered by LiteSVM tests only; it cannot be exercised on devnet today.
- **Mainnet is not enabled.** See `MAINNET-READINESS.md`: independent audit, upgrade-authority plan, monitoring and legal review come first.
- The escrow program is hand-assembled sBPF and is **not audited**. Devnet no longer accepts sBPF v0, so it is built as v3.
- Upgrade authority is a test wallet.
- The previous DeepSeek key that was inside `.env.example` was removed; it should be revoked on the DeepSeek side.
- Social links stay hidden until the owner enters them.

## 6. Known limitations
- Network fee shown is the base fee; wallets can add a small priority fee (about 0.00008 SOL was observed).
- Rent deposit (0.000518 SOL) stays in the receipt account after settlement.
- Single price (0.01 SOL) per vault by design for this stage.

## 7. Before any commit or deploy
- Secrets and local data are excluded by `.gitignore`: `.env`, `workspace.sqlite*`, `backups/`, `screenshots/`, `.playwright-mcp/`, `__pycache__/`, `studio-production/`, vendored `solders` binaries.
- Marketing video sources were moved to `C:\Crypto\Konten-X\AXENQO\studio-production`.
- Nothing has been committed, pushed or published.
