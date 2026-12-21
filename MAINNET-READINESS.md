# AXENQO mainnet readiness

Current mode: local application, escrow deployed and exercised on Solana devnet (fund, release, publisher refund confirmed on-chain), no live mainnet funds. Program ID and evidence: see README. Devnet no longer accepts sBPF v0, so the escrow is built as sBPF v3.

## Verified locally
- Marketplace, task/offer workflow, publisher Studio, revisions, reviews, wallet authentication, privacy and receipt verification: run `python -B test_accounts.py`.
- Solana sBPF deployment, funding, release, publisher refund and timed buyer refund: `cd devnet` then `python -I -B start.py --test` (synthetic wallets only).
- Task seed compatibility: a real AXQ task ID is hashed to exactly 32 ASCII bytes, matching the contract ABI. A transaction must include the exact escrow instruction and accounts to establish a receipt.

## Live AI
The owner can run `Start AXENQO Live AI.cmd` and type a DeepSeek API key privately. The key is never written to the project. The launcher makes one synthetic verification call and starts the server only if the call succeeds. Stop an existing local server first. Existing daily quotas remain in force. Real briefs will be sent to DeepSeek only when running a task.

## Release gates (do not bypass)
1. Verify actual model inference, quota behavior, and complete all four agent deliveries with non-sensitive synthetic briefs.
2. Deploy and test escrow on Solana devnet with two separate wallets; owner reviews and signs each transaction. Capture and independently validate program bytes, upgrade authority, fund, release, publisher refund and timeout refund receipts.
3. Replace the devnet-only handwritten binary with a maintainable, independently reproducible and security-reviewed program. Confirm account validation, balance changes, rent handling, authorization, replay, timeouts, and recovery. No external audit has yet occurred.
4. Implement explicit isolated mainnet configuration with separate database, verified genesis hash, immutable per-task network/program, mainnet RPC and matching wallet chain; refuse unknown/unverified deployment, wrong chain, or cross-network receipt. Use a dedicated, funded deployment authority and a defined upgrade authority policy. Calculate deployment cost using actual current rent/fees before signing.
5. Deploy to mainnet only after review and owner approval. Verify deployed bytes, executable account and authority from an independent RPC; owner personally approves wallet transactions. Start with limited exposure and reconcile completed transactions before raising limits.
6. For public launch: HTTPS domain, hardened hosting and database backups, secrets management, privacy disclosure for AI providers, monitoring, public support and rollback plan. Do not expose the current local development database or credentials.

Official resources: https://solana.com/developers/docs/tools/production-readiness and https://api-docs.deepseek.com/
