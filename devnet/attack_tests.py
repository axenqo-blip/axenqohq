"""Adversarial tests for the AXENQO escrow program (ABI v1).

The suite is program-agnostic: it loads any compiled escrow binary into a local LiteSVM and tries to break it.
It never touches a network or a real key; every wallet is a throwaway in-memory key.

    python -I -B devnet/attack_tests.py                      # test devnet/axenqo.so
    python -I -B devnet/attack_tests.py path/to/escrow.so    # test another build (for example the Rust rewrite)
    python -I -B devnet/attack_tests.py --strict path.so     # also require the hardening items (see HARDENING)

ABI (kept stable so the server and wallet code do not change):
  accounts : [vault (writable), actor (signer, writable), recipient (writable for settlement), clock sysvar]
  data     : [0] + 32-byte task seed  -> initialise a funded vault (same transaction as CreateAccountWithSeed)
             [1]                      -> release the reward to the seller (buyer signs)
             [2]                      -> refund the reward to the buyer (seller any time, buyer after the timeout)
  state    : 73 bytes = status(1) | buyer(32) | seller(32) | creation slot(8, little endian)
  status   : 0 empty, 1 funded, 2 released, 3 refunded (a settled vault keeps its rent as the receipt)
"""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import solders as s  # noqa: E402  (the pinned LiteSVM build in this folder)

Pubkey, Meta = s.Pubkey, s.AccountMeta
SYSTEM = Pubkey.default()
CLOCK = Pubkey.from_string("SysvarC1ock11111111111111111111111111111111")
REWARD = 10_000_000
TIMEOUT = 1_512_000
SIZE = 73
U64_MAX = 2**64 - 1

args = [a for a in sys.argv[1:] if not a.startswith("--")]
STRICT = "--strict" in sys.argv
BINARY = Path(args[0]) if args else HERE / "axenqo.so"

results = []  # (name, status, note) with status PASS / FAIL / GAP


class World:
    """A fresh chain with a buyer, a seller and a stranger, each holding 2 SOL."""

    def __init__(self):
        self.vm = s.LiteSVM()
        self.vm.set_sigverify(False)
        self.vm.set_transaction_history(0)
        self.pid = Pubkey.new_unique()
        self.vm.add_program(self.pid, BINARY.read_bytes())
        self.buyer, self.seller, self.stranger = (Pubkey.new_unique() for _ in range(3))
        for who in (self.buyer, self.seller, self.stranger):
            self.vm.set_account(who, s.Account(2_000_000_000, b"", SYSTEM))
        self.rent = self.vm.minimum_balance_for_rent_exemption(SIZE)
        self.n = 0

    def seed(self, label="t"):
        self.n += 1
        return hashlib.sha256(f"{label}{self.n}".encode()).hexdigest()[:32]

    def send(self, payer, ixs):
        tx = s.Transaction.new_unsigned(s.Message.new_with_blockhash(ixs, payer, self.vm.latest_blockhash()))
        return self.vm.send_transaction(tx)

    def ok(self, r):
        return isinstance(r, s.TransactionMetadata)

    def ix(self, data, vault, actor, recipient, *, actor_signer=True, vault_writable=True, recipient_writable=True, clock=CLOCK, extra=()):
        metas = [Meta(vault, False, vault_writable), Meta(actor, actor_signer, True), Meta(recipient, False, recipient_writable), Meta(clock, False, False), *extra]
        return s.Instruction(self.pid, data, metas)

    def fund(self, buyer=None, seller=None, seed=None, lamports=None, space=SIZE, owner=None, init=True):
        """CreateAccountWithSeed plus Init in one transaction, exactly as the app builds it."""
        buyer, seller = buyer or self.buyer, seller or self.seller
        seed = seed or self.seed()
        owner = owner or self.pid
        vault = Pubkey.create_with_seed(buyer, seed, owner)
        create = s.create_account_with_seed(dict(from_pubkey=buyer, to_pubkey=vault, base=buyer, seed=seed, lamports=REWARD + self.rent if lamports is None else lamports, space=space, owner=owner))
        ixs = [create] + ([self.ix(bytes([0]) + seed.encode(), vault, buyer, seller)] if init else [])
        return vault, seed, self.send(buyer, ixs)

    def funded(self):
        vault, seed, r = self.fund()
        assert self.ok(r), f"setup failed: {str(r)[:300]}"
        return vault

    def snapshot(self):
        keys = [self.buyer, self.seller, self.stranger]
        return {str(k): self.vm.get_balance(k) for k in keys}

    def state(self, vault):
        a = self.vm.get_account(vault)
        return bytes(a.data) if a else b""


def case(name, hardening=False):
    def wrap(fn):
        try:
            fn(World())
            results.append((name, "PASS", ""))
        except AssertionError as e:
            status = "FAIL" if (STRICT or not hardening) else "GAP"
            results.append((name, status, str(e)[:240]))
        except Exception as e:  # a crash in the harness is a failure, never a pass
            results.append((name, "FAIL", f"harness error: {type(e).__name__}: {str(e)[:200]}"))
        return fn
    return wrap


def rejected(w, r, why):
    """A rejection only counts when an instruction failed. Any other error (bad blockhash, missing account, fee) is a harness mistake."""
    assert not w.ok(r), f"accepted: {why}"
    text = str(r)
    assert "InstructionError" in text, f"failed for a non-program reason ({why}): {text[:160]}"


def accepted(w, r, why):
    assert w.ok(r), f"rejected: {why}: {str(r)[:240]}"


# ---------------------------------------------------------------- initialisation attacks
@case("init: honest funding succeeds and stores buyer, seller and slot")
def _(w):
    vault, seed, r = w.fund()
    accepted(w, r, "honest init")
    st = w.state(vault)
    assert st[0] == 1 and st[1:33] == bytes(w.buyer) and st[33:65] == bytes(w.seller), "state not recorded"
    assert w.vm.get_balance(vault) == REWARD + w.rent, "unexpected vault balance"


@case("init: a seed that does not match the vault address is rejected")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, w.pid)
    create = s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=w.pid))
    bad = w.ix(bytes([0]) + w.seed("other").encode(), vault, w.buyer, w.seller)
    rejected(w, w.send(w.buyer, [create, bad]), "seed/address mismatch")


@case("init: an attacker cannot initialise a vault derived from another buyer")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, w.pid)
    w.send(w.buyer, [s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=w.pid))])
    rejected(w, w.send(w.stranger, [w.ix(bytes([0]) + seed.encode(), vault, w.stranger, w.seller)]), "stranger initialised the buyer's vault")
    assert w.state(vault)[0] == 0, "vault state changed"


@case("init: running Init a second time on a funded vault is rejected")
def _(w):
    vault = w.funded()
    seed = w.seed()  # any seed: the guard on state must stop it first
    rejected(w, w.send(w.buyer, [w.ix(bytes([0]) + seed.encode(), vault, w.buyer, w.seller)]), "re-initialisation")


@case("init: buyer and seller must be different wallets")
def _(w):
    vault, seed, r = w.fund(seller=w.buyer)
    rejected(w, r, "buyer == seller")


@case("init: a vault not owned by the program is rejected")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, SYSTEM)
    create = s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=SYSTEM))
    rejected(w, w.send(w.buyer, [create, w.ix(bytes([0]) + seed.encode(), vault, w.buyer, w.seller)]), "foreign-owned vault")


@case("init: wrong vault size is rejected (72 and 74 bytes)")
def _(w):
    for size in (72, 74, 0, 1):
        _, _, r = w.fund(space=size, lamports=REWARD + w.vm.minimum_balance_for_rent_exemption(size))
        rejected(w, r, f"vault of {size} bytes")


@case("init: a forged clock account is rejected")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, w.pid)
    create = s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=w.pid))
    fake = Pubkey.new_unique()
    w.vm.set_account(fake, s.Account(1_000_000, (0).to_bytes(8, "little") * 5, SYSTEM))
    rejected(w, w.send(w.buyer, [create, w.ix(bytes([0]) + seed.encode(), vault, w.buyer, w.seller, clock=fake)]), "fake clock")


@case("init: the actor must sign")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, w.pid)
    w.send(w.buyer, [s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=w.pid))])
    # The stranger pays the fee and names the buyer as actor without the buyer's signature.
    rejected(w, w.send(w.stranger, [w.ix(bytes([0]) + seed.encode(), vault, w.buyer, w.seller, actor_signer=False)]), "unsigned actor")
    assert w.state(vault)[0] == 0, "vault was initialised without the buyer's signature"


@case("init: malformed instruction data is rejected (empty, short, long, unknown tag)")
def _(w):
    vault = w.funded()
    for data in (b"", b"\x00", b"\x00" + b"a" * 31, b"\x00" + b"a" * 33, b"\x03", b"\xff", b"\x01\x01", b"\x02" + b"a"):
        r = w.send(w.buyer, [w.ix(data, vault, w.buyer, w.seller)])
        rejected(w, r, f"data {data[:6]!r}")


@case("init: the vault, actor and recipient must be three distinct accounts")
def _(w):
    seed = w.seed()
    vault = Pubkey.create_with_seed(w.buyer, seed, w.pid)
    create = s.create_account_with_seed(dict(from_pubkey=w.buyer, to_pubkey=vault, base=w.buyer, seed=seed, lamports=REWARD + w.rent, space=SIZE, owner=w.pid))
    rejected(w, w.send(w.buyer, [create, w.ix(bytes([0]) + seed.encode(), vault, w.buyer, vault)]), "recipient == vault")


@case("init: HARDENING an underfunded vault (no reward deposited) is rejected", hardening=True)
def _(w):
    _, _, r = w.fund(lamports=w.rent)  # rent only, reward missing
    rejected(w, r, "vault holds less than reward + rent, yet Init succeeded")


@case("init: HARDENING a vault that cannot cover the reward by 1 lamport is rejected", hardening=True)
def _(w):
    _, _, r = w.fund(lamports=REWARD + w.rent - 1)
    rejected(w, r, "vault is 1 lamport short of reward + rent")


@case("init: HARDENING the rent floor follows the cluster Rent sysvar (mainnet values, exact boundary)", hardening=True)
def _(w):
    for rent in (s.Rent(2575, 1.0, 50), s.Rent(3480, 2.0, 50)):  # 517575 on devnet/mainnet today; the older formula
        w2 = World()
        w2.vm.set_rent(rent)
        floor = w2.vm.minimum_balance_for_rent_exemption(SIZE)
        w2.rent = floor
        _, _, r = w2.fund(lamports=REWARD + floor - 1)
        rejected(w2, r, f"1 lamport under reward + {floor} rent")
        w3 = World()
        w3.vm.set_rent(rent)
        _, _, r = w3.fund(lamports=REWARD + floor)
        accepted(w3, r, f"exactly reward + {floor} rent")


@case("init: HARDENING an unknown rent threshold is refused (fails closed)", hardening=True)
def _(w):
    w.vm.set_rent(s.Rent(3480, 1.5, 50))
    _, _, r = w.fund(lamports=REWARD + 10 * w.vm.minimum_balance_for_rent_exemption(SIZE))
    rejected(w, r, "unsupported exemption threshold accepted")


# ---------------------------------------------------------------- release attacks
@case("release: the buyer releases to the seller and balances are exact")
def _(w):
    vault = w.funded()
    before = w.snapshot()
    r = w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)])
    accepted(w, r, "honest release")
    after = w.snapshot()
    assert after[str(w.seller)] - before[str(w.seller)] == REWARD, "seller did not receive exactly the reward"
    assert w.vm.get_balance(vault) == w.rent, "vault must keep exactly its rent as the receipt"
    assert w.state(vault)[0] == 2, "vault not marked settled"


@case("release: the seller cannot release to themselves")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.seller, [w.ix(b"\x01", vault, w.seller, w.seller)]), "seller self-release")
    rejected(w, w.send(w.seller, [w.ix(b"\x01", vault, w.seller, w.buyer)]), "seller release to buyer")


@case("release: a stranger cannot release, even to the seller")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.stranger, [w.ix(b"\x01", vault, w.stranger, w.seller)]), "stranger release to seller")
    rejected(w, w.send(w.stranger, [w.ix(b"\x01", vault, w.stranger, w.stranger)]), "stranger release to self")


@case("release: the buyer cannot redirect the payment to another wallet")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.stranger)]), "release to stranger")
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.buyer)]), "release to buyer")


@case("release: the buyer must sign")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.stranger, [w.ix(b"\x01", vault, w.buyer, w.seller, actor_signer=False)]), "buyer key without signature")


@case("release: the vault and recipient must be writable")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller, vault_writable=False)]), "read-only vault")
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller, recipient_writable=False)]), "read-only recipient")


@case("release: a second release or a refund after release is rejected (no double pay)")
def _(w):
    vault = w.funded()
    accepted(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "first release")
    before = w.snapshot()
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "second release")
    rejected(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.buyer)]), "seller refund after release")
    w.vm.warp_to_slot(w.vm.get_clock().slot + TIMEOUT + 5)
    rejected(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.buyer)]), "buyer reclaim after release")
    assert w.vm.get_balance(vault) == w.rent and w.state(vault)[0] == 2, "vault changed after the first settlement"


@case("release: a payout that would overflow the recipient balance is rejected")
def _(w):
    vault = w.funded()
    w.vm.set_account(w.seller, s.Account(U64_MAX - REWARD + 1, b"", SYSTEM))
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "lamport overflow")


@case("release: an extra account cannot change who is paid")
def _(w):
    vault = w.funded()
    r = w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.stranger, extra=[Meta(w.seller, False, True)])])
    rejected(w, r, "extra seller account accepted instead of the recipient")


# ---------------------------------------------------------------- refund attacks
@case("refund: the seller can refund the buyer at any time")
def _(w):
    vault = w.funded()
    before = w.snapshot()
    accepted(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.buyer)]), "seller refund")
    after = w.snapshot()
    assert after[str(w.buyer)] - before[str(w.buyer)] == REWARD, "buyer did not get exactly the reward back"
    assert w.vm.get_balance(vault) == w.rent and w.state(vault)[0] == 3, "vault must keep its rent and be marked refunded (3)"


@case("refund: the seller cannot send the refund to themselves or a stranger")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.seller)]), "seller refund to self")
    rejected(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.stranger)]), "seller refund to stranger")


@case("refund: a stranger can never refund, before or after the timeout")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.stranger, [w.ix(b"\x02", vault, w.stranger, w.buyer)]), "stranger refund early")
    w.vm.warp_to_slot(w.vm.get_clock().slot + TIMEOUT + 5)
    rejected(w, w.send(w.stranger, [w.ix(b"\x02", vault, w.stranger, w.buyer)]), "stranger refund late")
    rejected(w, w.send(w.stranger, [w.ix(b"\x02", vault, w.stranger, w.stranger)]), "stranger refund to self late")


@case("refund: the buyer cannot reclaim before the timeout (including one slot early)")
def _(w):
    vault = w.funded()
    rejected(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.buyer)]), "buyer reclaim immediately")
    created = int.from_bytes(w.state(vault)[65:73], "little")
    w.vm.warp_to_slot(created + TIMEOUT - 1)
    rejected(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.buyer)]), "buyer reclaim 1 slot early")


@case("refund: the buyer can reclaim exactly at the timeout, and only to themselves")
def _(w):
    vault = w.funded()
    created = int.from_bytes(w.state(vault)[65:73], "little")
    w.vm.warp_to_slot(created + TIMEOUT)
    rejected(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.seller)]), "buyer reclaim paid to seller")
    rejected(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.stranger)]), "buyer reclaim paid to stranger")
    before = w.snapshot()
    accepted(w, w.send(w.buyer, [w.ix(b"\x02", vault, w.buyer, w.buyer)]), "buyer reclaim at timeout")
    after = w.snapshot()
    assert after[str(w.buyer)] - before[str(w.buyer)] == REWARD - 5000, "buyer should net the reward minus the base fee"


@case("refund: a refunded vault cannot be released or refunded again")
def _(w):
    vault = w.funded()
    accepted(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.buyer)]), "refund")
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "release after refund")
    rejected(w, w.send(w.seller, [w.ix(b"\x02", vault, w.seller, w.buyer)]), "second refund")


@case("settlement: a settled vault cannot be re-initialised to fund a second payout")
def _(w):
    vault, seed, r = w.fund()
    accepted(w, r, "fund")
    accepted(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "release")
    rejected(w, w.send(w.buyer, [w.ix(bytes([0]) + seed.encode(), vault, w.buyer, w.seller)]), "re-init after settlement")
    assert w.state(vault)[0] == 2, "settled marker was overwritten"


@case("isolation: settling one vault never touches another buyer's vault")
def _(w):
    a = w.funded()
    other_buyer = Pubkey.new_unique()
    w.vm.set_account(other_buyer, s.Account(2_000_000_000, b"", SYSTEM))
    b, _, r = w.fund(buyer=other_buyer)
    accepted(w, r, "second buyer funds")
    before_b = w.vm.get_balance(b)
    accepted(w, w.send(w.buyer, [w.ix(b"\x01", a, w.buyer, w.seller)]), "release A")
    assert w.vm.get_balance(b) == before_b and w.state(b)[0] == 1, "vault B changed"
    rejected(w, w.send(w.buyer, [w.ix(b"\x01", b, w.buyer, w.seller)]), "buyer A releasing buyer B's vault")


@case("conservation: total lamports are unchanged by any successful settlement (fees aside)")
def _(w):
    vault = w.funded()
    keys = [w.buyer, w.seller, w.stranger, vault]
    total = lambda: sum(w.vm.get_balance(k) for k in keys)
    t0 = total()
    accepted(w, w.send(w.buyer, [w.ix(b"\x01", vault, w.buyer, w.seller)]), "release")
    assert t0 - total() == 5000, f"lamports leaked or minted: delta {t0 - total()} (expected the 5000 base fee)"


def main():
    print(f"Escrow binary: {BINARY}  ({BINARY.stat().st_size} bytes, sha256 {hashlib.sha256(BINARY.read_bytes()).hexdigest()[:16]}…)")
    print(f"Mode: {'strict (hardening items are required)' if STRICT else 'standard (hardening items are reported as GAP)'}\n")
    for name, status, note in results:
        print(f"{status:<5} {name}" + (f"\n      {note}" if note else ""))
    counts = {k: sum(1 for r in results if r[1] == k) for k in ("PASS", "FAIL", "GAP")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['GAP']} hardening gaps, {len(results)} total")
    sys.exit(1 if counts["FAIL"] or (STRICT and counts["GAP"]) else 0)


if __name__ == "__main__":
    main()
