# Deploying AXENQO on Railway

One service, one volume, one custom domain. The server uses only the Python standard library and a SQLite file, so it needs a host that keeps a disk between restarts and runs a single instance. Do not add replicas: the database and the rate limiter live in one process.

Nothing secret belongs in this repository. Every value below is set in the Railway dashboard (Variables), never in a file.

## 1. Create the service
1. In Railway choose **New project → Deploy from GitHub repo** and select this repository. Railway builds the `Dockerfile` and reads `railway.json` (health check on `/health`).
2. Open the service → **Settings → Volumes → Add volume**, mount path `/data`. Keep the service at one replica.

## 2. Variables
Set these on the service (**Variables**). Public values come from `.env.mainnet.example`.

| Variable | Value |
|---|---|
| `AXENQO_NETWORK` | `mainnet` |
| `AXENQO_DATA_DIR` | `/data` (the volume mount path) |
| `AXENQO_ORIGIN` | `https://your-domain.example` (exactly the public address, no trailing slash) |
| `AXENQO_MAINNET_PROGRAM` | the deployed program id |
| `AXENQO_MAINNET_PROGRAM_SHA256` | sha256 of `devnet/axenqo.so` |
| `AXENQO_MAINNET_UPGRADE_AUTHORITY` | the current upgrade authority address, or `none` once the program is immutable |
| `AXENQO_MAINNET_AUDIT_REF` | a true statement about the audit status |
| `AXENQO_MAINNET_RPC` | your authenticated https mainnet RPC URL (**secret**) |
| `AXENQO_MAX_OPEN_VAULTS` | start small, for example `5` |
| `DEEPSEEK_API_KEY` | optional, enables live AI deliveries (**secret**); omit for Preview mode |

The image already sets `AXENQO_HOST=0.0.0.0`, `AXENQO_TRUST_PROXY=1` (client address from Railway's `X-Real-IP`, original host from `X-Forwarded-Host`) and `AXENQO_NO_BROWSER=1`. Railway supplies `PORT`.

Do **not** set `AXENQO_MAINNET_LOCAL_TEST`: it is for the owner's machine only and the server refuses to combine it with a network-facing address.

On start the server checks the RPC genesis hash, the program bytes (sha256) and the upgrade authority against these values. If anything differs it exits and prints what to fix in the deploy log.

## 3. Custom domain
1. **Settings → Networking → Custom domain**, enter your domain (for example `app.example.com`).
2. Add the DNS record Railway shows (a CNAME for a subdomain) at your domain registrar.
3. Wait for the certificate (the status turns to ready), then set `AXENQO_ORIGIN` to `https://` plus that domain and redeploy.

## 4. First run checklist
- Deploy log shows the server address and no "will not start" lines.
- `https://your-domain.example/health` returns `{"ok": true}`.
- The home page loads and the footer says escrow settles on Solana mainnet.
- Connect a wallet, run one owner-funded vault (fund, release) before inviting anyone.
- Keep `AXENQO_MAX_OPEN_VAULTS` low until the receipts reconcile.

## 5. Operations
- **Pause new funding** without a restart: set `AXENQO_PAUSE_FUNDING=1` and redeploy, or create an empty file named `PAUSE_FUNDING` in `/data`. Release, refund and reclaim keep working.
- **Backups:** the volume holds `workspace-mainnet.sqlite`. Take regular copies (Railway volume backups where your plan offers them, or `railway volume files` / `scp` over `railway ssh`). Test a restore once.
- **Redeploys** with a volume cause a short downtime (Railway allows only one active deployment per volume).
- **Rollback:** redeploy the previous deployment from the Railway dashboard. The program on chain does not change.
- Rotate the RPC key and the AI key from their providers if they are ever exposed, then update the Variables.
