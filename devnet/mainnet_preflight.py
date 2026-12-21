"""Read-only mainnet preflight. Sends only public JSON-RPC reads: no keys, no transactions, no user data.

    python -I -B devnet/mainnet_preflight.py [program.so] [rpc-url]

It answers: is this really mainnet, which sBPF versions can be deployed there today, what do the escrow accounts cost
(rent is read from the cluster, never hard-coded), and what a program deployment needs in the deployer wallet.
"""
import base64
import hashlib
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

args = [a for a in sys.argv[1:]]
BINARY = Path(next((a for a in args if a.endswith(".so")), Path(__file__).with_name("axenqo.so")))
RPC = next((a for a in args if a.startswith("https://")), "https://api.mainnet-beta.solana.com")
MAINNET_GENESIS = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"
FEATURES = {
    "enable_sbpf_v3_deployment_and_execution": "5cC3foj77CWun58pC51ebHFUWavHWKarWyR5UUik7dnC",
    "disable_sbpf_v0_v1_v2_deployment (SIMD-0500)": "B8JJXCy5amZyWG9r7EnUYLwzXSXTxG7GZ1qZ1qggo83g",
}
CHUNK = 980  # bytes written per loader transaction, matching devnet/plan.py


def rpc(method, *params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}).encode()
    with urlopen(Request(RPC, body, {"Content-Type": "application/json"}), timeout=20) as r:
        out = json.load(r)
    if "error" in out:
        raise RuntimeError(out["error"])
    return out["result"]


def sol(lamports):
    return f"{lamports / 1e9:.6f} SOL"


def feature_state(address):
    info = rpc("getAccountInfo", address, {"encoding": "base64"})["value"]
    if info is None:
        return "not present (not scheduled)"
    data = base64.b64decode(info["data"][0])
    if data and data[0] == 1:
        return f"ACTIVE since slot {int.from_bytes(data[1:9], 'little')}"
    return "pending (account exists, not yet activated)"


def main():
    program = BINARY.read_bytes()
    print("RPC: " + RPC.split("?")[0])  # never print a query string: it can hold an API key
    genesis = rpc("getGenesisHash")
    print(f"Genesis hash: {genesis}  ->  {'MAINNET confirmed' if genesis == MAINNET_GENESIS else 'NOT mainnet'}")
    if genesis != MAINNET_GENESIS:
        sys.exit("Stopping: this endpoint is not Solana mainnet.")
    print(f"Slot: {rpc('getSlot')}\n")
    print("Program formats the cluster accepts today:")
    for name, addr in FEATURES.items():
        print(f"  {name}: {feature_state(addr)}")
    print(f"\nProgram: {BINARY.name}, {len(program)} bytes, sha256 {hashlib.sha256(program).hexdigest()}")
    rent = lambda n: rpc("getMinimumBalanceForRentExemption", n)
    vault_rent = rent(73)
    print(f"\nPer escrow task (read from the cluster):")
    print(f"  Receipt/vault account (73 bytes) rent deposit: {vault_rent} lamports = {sol(vault_rent)}  (stays in the receipt account after settlement)")
    print(f"  Reward held per vault:                         10,000,000 lamports = {sol(10_000_000)}")
    print(f"  Buyer funds at least:                          {sol(10_000_000 + vault_rent)} plus the network fee")
    n = len(program)
    buffer_rent, program_rent, data_rent = rent(n + 37), rent(36), rent(n + 45)
    writes = -(-n // CHUNK)
    txs = 1 + writes + 1
    fees = txs * 5000
    print(f"\nProgram deployment ({txs} transactions of up to {CHUNK} bytes):")
    print(f"  Permanent rent: program account {sol(program_rent)} + program data {sol(data_rent)} = {sol(program_rent + data_rent)}")
    print(f"  Temporary rent for the upload buffer (returned at deploy): {sol(buffer_rent)}")
    print(f"  Base fees (5000 lamports per signature): about {sol(fees)}, plus any priority fee")
    print(f"  The deployer wallet needs about {sol(buffer_rent + program_rent + data_rent + fees)} at the peak; {sol(program_rent + data_rent + fees)} is kept in the end.")
    print("\nNote: these are reads at this moment. Rent and fees can change; this script must be re-run right before a real deployment.")


if __name__ == "__main__":
    main()
