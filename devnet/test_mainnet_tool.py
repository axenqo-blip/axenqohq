"""Tests for mainnet_deploy.py against a local LiteSVM chain. Synthetic wallets only, no network, no real key.

    python -I -B devnet/test_mainnet_tool.py
"""
import base64, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mainnet_deploy as tool  # noqa: E402
from plan import s, Pubkey, system  # noqa: E402

OK = 0


def world(balance=2_000_000_000, genesis=None):
    vm = s.LiteSVM()
    vm.set_sigverify(False)
    vm.set_transaction_history(0)
    deployer, multisig, stranger = (s.Keypair().pubkey() for _ in range(3))
    vm.set_account(deployer, s.Account(balance, b'', system))
    vm.set_account(stranger, s.Account(1_000_000_000, b'', system))

    def rpc(method, *params):
        if method == 'getGenesisHash':
            return genesis or tool.CFG['genesis']
        if method == 'getMinimumBalanceForRentExemption':
            return vm.minimum_balance_for_rent_exemption(params[0])
        if method == 'getBalance':
            return {'value': vm.get_balance(Pubkey.from_string(params[0]))}
        if method == 'getLatestBlockhash':
            return {'value': {'blockhash': str(vm.latest_blockhash())}}
        if method == 'getAccountInfo':
            a = vm.get_account(Pubkey.from_string(params[0]))
            return {'value': a and dict(owner=str(a.owner), executable=a.executable, data=[base64.b64encode(a.data).decode()], lamports=a.lamports)}
        if method == 'simulateTransaction':
            r = vm.simulate_transaction(s.Transaction.from_bytes(base64.b64decode(params[0])))
            return {'value': {'err': str(r)[:300] if isinstance(r, s.FailedTransactionMetadata) else None}}
        raise ValueError(method)
    tool.rpc = rpc
    return vm, deployer, multisig, stranger


def ask(deployer, actor=None, **extra):
    return tool.prepare(dict(deployer=str(deployer), actor=str(actor or deployer), **extra))


def send(vm, data):
    r = vm.send_transaction(s.Transaction.from_bytes(base64.b64decode(data['tx'])))
    assert isinstance(r, s.TransactionMetadata), str(r)[:400]
    vm.warp_to_slot(vm.get_clock().slot + 2)


def deploy_all(vm, deployer, stop_after=None):
    for i in range(12):
        d = ask(deployer)
        if 'tx' not in d:
            return d
        if stop_after is not None and i == stop_after:
            return d
        send(vm, d)
    raise AssertionError('deployment never finished')


def expect_error(fn, fragment):
    try:
        fn()
    except ValueError as e:
        assert fragment in str(e), f'wrong error: {e}'
        return
    raise AssertionError(f'accepted, expected error containing {fragment!r}')


def authority_of(vm, pid):
    data = Pubkey.find_program_address([bytes(pid)], tool.loader)[0]
    raw = bytes(vm.get_account(data).data)
    return Pubkey.from_bytes(raw[13:45]) if raw[12] == 1 else None


def case(name):
    def wrap(fn):
        global OK
        fn()
        OK += 1
        print('PASS', name)
        return fn
    return wrap


# A network is mandatory and the binary is pinned.
try:
    tool.configure('')
    raise AssertionError('no network was accepted')
except SystemExit:
    OK += 1
    print('PASS refuses to run without an explicit network')
tool.configure('devnet')
assert tool.digest == tool.PINNED_SHA256


@case('full deploy, then the program matches the pinned bytes and the deployer still holds authority')
def _():
    vm, deployer, *_ = world()
    d = deploy_all(vm, deployer)
    assert d['deployed'] and d['choose_authority'] and d['upgrade_authority'] == str(deployer), d
    assert 'config' not in d, 'must not print final config while the deployer still holds the authority'


@case('resumes in the middle of an upload (buffer already half written)')
def _():
    vm, deployer, *_ = world()
    d = deploy_all(vm, deployer, stop_after=3)
    assert d['label'].startswith('4/5'), d['label']
    send(vm, d)
    d = ask(deployer)
    assert d['label'].startswith('5/5'), d['label']


@case('refuses when the deployer cannot cover the rent, and says how much is needed')
def _():
    vm, deployer, *_ = world(balance=5_000_000)
    expect_error(lambda: ask(deployer), 'needs about')


@case('refuses a cluster whose genesis hash is wrong')
def _():
    vm, deployer, *_ = world(genesis='5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d')  # mainnet genesis while configured for devnet
    expect_error(lambda: ask(deployer), 'not the expected cluster')


@case('refuses a different wallet as actor, and a non-wallet deployer')
def _():
    vm, deployer, multisig, stranger = world()
    expect_error(lambda: ask(deployer, actor=stranger), 'Connect the deployer')
    pda = Pubkey.find_program_address([b'x'], tool.loader)[0]
    expect_error(lambda: ask(pda), 'wallet address')


@case('authority handover: needs the typed confirmation, then moves to the multisig, then prints the final config')
def _():
    vm, deployer, multisig, stranger = world()
    deploy_all(vm, deployer)
    expect_error(lambda: ask(deployer, authority=str(multisig)), 'cannot be undone')
    expect_error(lambda: ask(deployer, authority=str(multisig), confirm='wrong'), 'cannot be undone')
    d = ask(deployer, authority=str(multisig), confirm=str(multisig)[-6:])
    assert 'permanent' in d['label'] and 'tx' in d
    send(vm, d)
    pid = Pubkey.from_string(d['program'])
    assert authority_of(vm, pid) == multisig
    final = ask(deployer)
    assert 'tx' not in final and final['config']['AXENQO_MAINNET_UPGRADE_AUTHORITY'] == str(multisig), final
    assert final['config']['AXENQO_MAINNET_PROGRAM_SHA256'] == tool.PINNED_SHA256
    # the old authority can no longer change anything
    again = ask(deployer, authority=str(stranger), confirm=str(stranger)[-6:])
    assert 'tx' not in again


@case('immutable: needs the word IMMUTABLE, then nobody holds an authority and it cannot be changed back')
def _():
    vm, deployer, multisig, stranger = world()
    deploy_all(vm, deployer)
    expect_error(lambda: ask(deployer, authority='none', confirm='none'), 'IMMUTABLE')
    d = ask(deployer, authority='none', confirm='IMMUTABLE')
    send(vm, d)
    pid = Pubkey.from_string(d['program'])
    assert authority_of(vm, pid) is None
    final = ask(deployer)
    assert final['config']['AXENQO_MAINNET_UPGRADE_AUTHORITY'] == 'none' and 'tx' not in final
    # a forged attempt to set a new authority on-chain is rejected by the loader itself
    data = Pubkey.find_program_address([bytes(pid)], tool.loader)[0]
    tx = s.Transaction.new_unsigned(s.Message.new_with_blockhash([tool.set_authority(data, deployer, multisig)], deployer, vm.latest_blockhash()))
    assert not isinstance(vm.send_transaction(tx), s.TransactionMetadata), 'an immutable program accepted a new authority'


@case('bad authority choices are refused: deployer itself, system program, loader, garbage')
def _():
    vm, deployer, *_ = world()
    deploy_all(vm, deployer)
    for bad in (str(deployer), str(system), str(tool.loader), 'not-an-address'):
        try:
            ask(deployer, authority=bad, confirm='x')
        except ValueError:
            continue
        raise AssertionError(f'accepted authority {bad}')


@case('tampered program bytes on chain are detected and nothing further is offered')
def _():
    vm, deployer, *_ = world()
    deploy_all(vm, deployer)
    pid = Pubkey.find_program_address([bytes(Pubkey.from_string(ask(deployer)['program']))], tool.loader)[0]
    acc = vm.get_account(pid)
    raw = bytearray(bytes(acc.data))
    raw[45 + 100] ^= 1
    vm.set_account(pid, s.Account(acc.lamports, bytes(raw), acc.owner, acc.executable, acc.rent_epoch))
    expect_error(lambda: ask(deployer), 'differ from the pinned binary')


print(f'\n{OK} passed')
