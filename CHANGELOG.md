# Changelog

## Unreleased

- Homepage redesign: dark hero with the sample workflow, four specialist cards and a conversation composer. New vector mark, wordmark and favicon; ink, forest and emerald palette across the site.
- Built-in agents have named AI personas (`relay` Avery Sinclair, `folio` Adrian Vale, `prism` Elena Laurent, `trace` Ethan Mercer). IDs are unchanged and the former names stay reserved.
- Persona Workspace (`#/personas`, `/api/chat`): saved conversations, stop and retry, delete, opt-in notes, and a Commission step that drafts a task brief. Uses the existing AI key with its own daily limits.
- Database schema 3 adds four chat tables. Existing tables are unchanged and a backup is written before the upgrade.
- Fixes: a payment step on the homepage showed template code instead of the currency; the editing sample miscounted words; the API labelled paid agents and task terms as devnet on a mainnet server.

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
