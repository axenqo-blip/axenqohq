# Changelog

## 2026-12-21

### Mainnet
- Escrow program deployed on Solana mainnet; bytes verified from two independent RPC endpoints (identical to `devnet/axenqo.so`).
- Real-funds tests on mainnet: fund and release, and fund and publisher refund, verified on-chain from two RPC endpoints.
- Mainnet deploy tool with a mandatory network flag, pinned binary hash, resumable uploads, byte verification and an authority handover step.
- Startup gates: program id, program hash, upgrade authority, audit statement, https RPC, https origin and a vault limit must all hold.
- Read-only RPC relay (`/api/rpc`) so the endpoint key stays on the server; mainnet content-security policy allows the page's own origin only.
- Local-test mode for owner rehearsals on loopback.

### Escrow program
- Init now requires reward plus rent, read from the Rent sysvar (fixes a funds-lock gap). Adversarial suite: 33 cases.
- Previous binary kept in `devnet/legacy/`.

### Application
- Network-aware copy for devnet and mainnet, Terms of use and privacy notes.
- Site copy polished; AI engine presented as AXENQO AI.
- Hosting support: listen address, proxy headers, health check, Dockerfile and deployment guide.

## Earlier
- Initial marketplace, Studio, tasks, revisions, reviews, wallet sign-in and devnet escrow.
