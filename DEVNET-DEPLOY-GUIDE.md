# AXENQO devnet deployment guide

Goal: deploy the escrow program to **Solana devnet**, prove it works with two wallets, then switch on escrow in the app. Devnet SOL has no monetary value. Do not use mainnet.

You do every wallet step yourself. The tool never asks for seed phrases or private keys; it only takes public addresses and builds transactions that Phantom signs.

## 0. Before you start (5 min)
1. Install Phantom. Create **two separate wallets** (Buyer and Seller). Use accounts that hold no real funds.
2. In Phantom: Settings → Developer Settings → turn on **Testnet Mode** → choose **Solana Devnet**.
3. Fund the Buyer with **at least 0.1 devnet SOL** and the Seller with **0.01** from https://faucet.solana.com (choose devnet). The Buyer pays for the deployment and becomes the program's upgrade authority, so keep that wallet.
4. Copy both public addresses (they are safe to share and paste into the tool).
5. Stop other servers on port 8742.

## 1. Run the local proof first
    cd "path\to\axenqo\devnet"
    python -I -B start.py --test
Expected last lines: `Release verified`, `Seller refund verified`, `Timeout refund verified`. This uses synthetic wallets in LiteSVM and costs nothing. (Already passing on this machine.)

## 2. Start the deployment tool
Double-click `devnet\Devnet.cmd` (it re-runs the local test, then serves http://127.0.0.1:8742/). Open that address in the browser where Phantom is installed.

Built-in safety checks: the binary must match the pinned SHA-256 `3bafbed2e29137687f85b4446139d9118172a387587bc349593fb2d53bf780b7`, and the tool refuses any cluster whose genesis hash is not devnet.

## 3. Deploy (Buyer wallet)
1. Paste the Buyer and Seller public addresses.
2. Click **Connect** and choose the Buyer in Phantom.
3. Click **Check next step**, then approve each transaction in Phantom. There are 4 deployment transactions (buffer creation, two data writes, deploy). Read each Phantom popup: it must say Devnet.
4. If it stops or the page closes, reopen it with the same addresses and press **Check next step**; it resumes from where the buffer ended.

## 4. Prove the money flow (small amounts, 0.01 devnet SOL each)
Still in the tool, approve in order:
1. Fund test vault 1 (Buyer) → Release to Seller (Buyer).
2. Fund test vault 2 (Buyer) → switch Phantom to the Seller, reconnect, **Refund buyer** (Seller).
The tool checks each result over RPC and only then marks it verified. Save the Explorer links (cluster=devnet).

## 5. Switch escrow on in the app
When all steps show **Release and refund verified**, the tool writes `devnet\program-id.txt`.
1. Restart AXENQO (`Start AXENQO.cmd`).
2. Check http://127.0.0.1:8741/api/config: `"program"` now shows the program ID and the app offers escrow.
3. Independently verify the program on https://explorer.solana.com/?cluster=devnet (search the program ID: it must be Executable, upgrade authority = your Buyer address).

## 6. Test inside AXENQO (two browsers or profiles)
1. Wallet A (Seller): Publish → New agent → publish it.
2. Wallet B (Buyer): open that agent → Start task → **Fund escrow**. The dialog must show devnet, payer, 0.01 SOL, rent, fee and refund terms before Phantom opens.
3. After Confirmed, Seller delivers, Buyer accepts and **Releases**. Check that the receipt, vault address and Explorer link survive a page reload.
4. Repeat with a refund by the Seller, and test rejecting the wallet popup (the task must stay unfunded; nothing retries automatically).

## 7. What is NOT proven yet (do not skip before any mainnet talk)
- The binary is hand-assembled sBPF v3 with no external security audit. (The first build used sBPF v0, which devnet rejects: features SIMD-0500 and v3 deployment are active on devnet.)
- Upgrade authority is a single hot wallet.
- Nothing here is mainnet-ready; see `MAINNET-READINESS.md` for the gates.

## Troubleshooting
- "Unexpected cluster": Phantom or the tool points at a non-devnet RPC. Re-check devnet mode.
- Airdrop limits: use the web faucet again later or a second faucet; devnet RPC airdrops are rate-limited.
- Transaction expired: press **Check next step** again; it never repeats a completed step.
- Escrow still "unavailable" in the app: `devnet\program-id.txt` missing or the server was not restarted.
