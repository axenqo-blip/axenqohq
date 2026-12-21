"""AXENQO escrow deployment tool for a real cluster (mainnet) or a rehearsal on devnet.

    python -I -B devnet/start.py ...                       (devnet tests, unchanged)
    python -I -B devnet/mainnet_deploy.py --network devnet   rehearse the whole flow with free test SOL
    python -I -B devnet/mainnet_deploy.py --network mainnet  the real deployment (real SOL)

A network is always required: there is no default. The tool only builds unsigned transactions. Every signature happens in
the owner's wallet (Phantom); no key, seed phrase or password ever reaches this process. It listens on loopback only,
simulates each transaction before offering it, and writes no file. Environment: AXENQO_MAINNET_RPC (https) overrides the
public RPC endpoint.

Stages: upload and deploy the pinned program (5 transactions), verify the bytes and authority from the chain, then hand over
the upgrade authority to the owner's chosen policy (a multisig address, or none = immutable). The last step cannot be undone,
so it needs a typed confirmation.
"""
import base64, hashlib, json, os, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from struct import pack
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan import *  # noqa: E402,F403  (Pubkey, meta, loader, deployment, transaction, s, system)

root = Path(__file__).resolve().parent
program = (root / 'axenqo.so').read_bytes()
digest = hashlib.sha256(program).hexdigest()
# The exact bytes that were tested (attack suite 33/33 strict, devnet fund/release/refund). Changing the binary is a deliberate edit here.
PINNED_SHA256 = '3bafbed2e29137687f85b4446139d9118172a387587bc349593fb2d53bf780b7'
NETWORKS = {
    'devnet': dict(genesis='EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG', rpc='https://api.devnet.solana.com', chain='solana:devnet', cluster='?cluster=devnet', real=False),
    'mainnet': dict(genesis='5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d', rpc='https://api.mainnet-beta.solana.com', chain='solana:mainnet', cluster='', real=True),
}
CFG = {}  # filled by configure()
PORT = 8744
FEE_MARGIN = 3_000_000  # lamports kept above the computed need: fees, priority fee, rent drift between checks
BLOCKED = {str(system), str(loader), 'SysvarRent111111111111111111111111111111111', 'SysvarC1ock11111111111111111111111111111111'}


def configure(network, rpc_url=None):
    if network not in NETWORKS:
        raise SystemExit('Choose --network devnet or --network mainnet.')
    CFG.clear()
    CFG.update(NETWORKS[network], network=network)
    if rpc_url:
        if not rpc_url.startswith('https://'):
            raise SystemExit('The RPC endpoint must be https.')
        CFG['rpc'] = rpc_url
    if digest != PINNED_SHA256:
        raise SystemExit('devnet/axenqo.so does not match the pinned, tested binary. Refusing to deploy unreviewed bytes.')


def rpc(method, *params):
    payload = json.dumps(dict(jsonrpc='2.0', method=method, params=params, id=1)).encode()
    with urlopen(Request(CFG['rpc'], payload, {'Content-Type': 'application/json'}), timeout=20) as r:
        result = json.load(r)
    if 'error' in result:
        raise ValueError(str(result['error']))
    return result['result']


def account(key):
    result = rpc('getAccountInfo', str(key), {'commitment': 'confirmed', 'encoding': 'base64'})['value']
    if result:
        result['bytes'] = base64.b64decode(result.pop('data')[0])
    return result


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def set_authority(data_address, current, new):
    """BPFLoaderUpgradeable SetAuthority (tag 4). Without a new account the program becomes immutable."""
    metas = [meta(data_address, False, True), meta(current, True, False)] + ([meta(new, False, False)] if new else [])
    return s.Instruction(loader, pack('<I', 4), metas)


def needed_lamports(rent):
    """Everything the deployer pays up front: buffer, program account, program data, plus a margin. The buffer rent returns at deploy."""
    return rent(len(program) + 37) + rent(36) + rent(45 + len(program)) + FEE_MARGIN


def env_lines(pid, authority):
    return dict(AXENQO_MAINNET_PROGRAM=str(pid), AXENQO_MAINNET_PROGRAM_SHA256=digest, AXENQO_MAINNET_UPGRADE_AUTHORITY=authority)


def parse_target(req, deployer):
    """The owner's upgrade-authority choice. Returns (None, None) when not chosen yet, else (new_pubkey_or_None, expected_confirmation)."""
    raw = str(req.get('authority', '')).strip()
    if not raw:
        return None, None
    if raw.lower() == 'none':
        return 'none', 'IMMUTABLE'
    new = Pubkey.from_string(raw)
    check(str(new) not in BLOCKED and new != deployer, 'Choose a different upgrade authority address (a multisig you control).')
    return new, str(new)[-6:]


def prepare(req):
    check(rpc('getGenesisHash') == CFG['genesis'], 'This RPC endpoint is not the expected cluster. Stopping.')
    deployer = Pubkey.from_string(req['deployer'])
    actor = Pubkey.from_string(req['actor'])
    check(deployer.is_on_curve(), 'The deployer must be a wallet address.')
    check(actor == deployer, 'Connect the deployer wallet.')
    rent = lambda n: rpc('getMinimumBalanceForRentExemption', n)
    pid, buffer, data, stages = deployment(deployer, program, digest[:18], rent)
    result = dict(network=CFG['network'], program=str(pid), sha256=digest, steps=len(stages), real_funds=CFG['real'])
    current = account(pid)
    ixs = None
    if not current:
        balance = rpc('getBalance', str(deployer), {'commitment': 'confirmed'})['value']
        need = needed_lamports(rent)
        buf = account(buffer)
        step = 0
        if buf:
            check(buf['owner'] == str(loader) and buf['bytes'][:37] == pack('<IB', 1, 1) + bytes(deployer), 'Unexpected buffer authority')
            actual = buf['bytes'][37:]
            check(len(actual) == len(program), 'Buffer size mismatch')
            step = len(stages) - 1
            for offset in range(0, len(program), 980):
                if actual[offset:offset + 980] != program[offset:offset + 980]:
                    step = 1 + offset // 980
                    break
        else:
            check(balance >= need, f'The deployer holds {balance / 1e9:.6f} SOL but needs about {need / 1e9:.6f} SOL. Add funds first.')
        result['balance_sol'] = round(balance / 1e9, 6)
        result['needs_sol'] = round(need / 1e9, 6)
        name, ixs = stages[step]
        result['label'] = f'{step + 1}/{len(stages)} · {name}'
    else:
        a = account(data)
        check(current['executable'] and current['owner'] == str(loader) and current['bytes'][4:] == bytes(data) and a, 'Program account mismatch')
        check(a['bytes'][45:45 + len(program)] == program and not any(a['bytes'][45 + len(program):]), 'Deployed bytes differ from the pinned binary. Stop and investigate.')
        authority = a['bytes'][13:45] if a['bytes'][12] == 1 else None
        result['deployed'] = True
        result['upgrade_authority'] = str(Pubkey.from_bytes(authority)) if authority else 'none'
        if authority is None:
            result['label'] = 'Verified. The program is immutable: nobody can change it.'
            result['config'] = env_lines(pid, 'none')
        elif Pubkey.from_bytes(authority) != deployer:
            result['label'] = 'Verified. Upgrade authority has been handed over.'
            result['config'] = env_lines(pid, str(Pubkey.from_bytes(authority)))
        else:
            target, expected = parse_target(req, deployer)
            if target is None:
                result['label'] = 'Deployed and verified. Next: choose who may upgrade the program (below).'
                result['choose_authority'] = True
            else:
                check(req.get('confirm') == expected, f'Type {expected} in the confirmation box to continue. This step cannot be undone.')
                ixs = [set_authority(data, deployer, None if target == 'none' else target)]
                result['label'] = 'Make the program immutable (permanent)' if target == 'none' else f'Hand upgrade authority to {target} (permanent)'
        if ixs is None:
            return result
    block = s.Hash.from_string(rpc('getLatestBlockhash', {'commitment': 'confirmed'})['value']['blockhash'])
    wire = base64.b64encode(bytes(transaction(actor, ixs, block))).decode()
    simulation = rpc('simulateTransaction', wire, {'encoding': 'base64', 'commitment': 'confirmed', 'sigVerify': False})['value']
    check(not simulation['err'], 'Simulation: ' + str(simulation['err']))
    return dict(result, tx=wire)


class Handler(BaseHTTPRequestHandler):
    base = f'http://127.0.0.1:{PORT}'

    def reply(self, mime, body, code=200):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self' 'unsafe-inline' https://api.devnet.solana.com https://api.mainnet-beta.solana.com; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get('Host') == f'127.0.0.1:{PORT}'  # blocks DNS-rebinding

    def do_GET(self):
        if self.path != '/' or not self.host_ok():
            return self.send_error(404)
        page = (root / 'mainnet.html').read_text(encoding='utf-8')
        for key, value in dict(__NETWORK__=CFG['network'], __CHAIN__=CFG['chain'], __CLUSTER__=CFG['cluster'], __REAL__='1' if CFG['real'] else '0', __RPC__=CFG['rpc']).items():
            page = page.replace(key, value)
        self.reply('text/html; charset=utf-8', page.encode())

    def do_POST(self):
        if self.headers.get('Origin') != self.base or self.path != '/prepare' or not self.host_ok():
            return self.send_error(403)
        try:
            n = int(self.headers.get('Content-Length', 0))
            check(0 < n < 2048, 'Invalid message')
            out = prepare(json.loads(self.rfile.read(n)))
        except Exception as err:
            out = dict(error=str(err))
        self.reply('application/json', json.dumps(out).encode())

    def log_message(self, *a):
        pass


def main():
    argv = sys.argv[1:]
    network = argv[argv.index('--network') + 1] if '--network' in argv and argv.index('--network') + 1 < len(argv) else ''
    rpc_url = os.getenv('AXENQO_MAINNET_RPC', '').strip() if network == 'mainnet' else ''
    configure(network, rpc_url or None)
    print(f"AXENQO deploy tool · {CFG['network']} · {'REAL SOL' if CFG['real'] else 'test SOL'} · binary {digest[:12]}…")
    print(f'Open {Handler.base} in the browser that has your wallet. Stop with Ctrl+C. Nothing is signed or stored here.', flush=True)
    HTTPServer(('127.0.0.1', PORT), Handler).serve_forever()


if __name__ == '__main__':
    main()
