import sys,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import deploy
from verify import *
from assemble import build
assert build()==deploy.program
def rpc(method,*params):
    if method=='getGenesisHash':return 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG'
    if method=='getMinimumBalanceForRentExemption':return rent(params[0])
    if method=='getLatestBlockhash':return {'value':{'blockhash':str(vm.latest_blockhash())}}
    if method=='getAccountInfo':
        a=vm.get_account(Pubkey.from_string(params[0]))
        return {'value':a and dict(owner=str(a.owner),executable=a.executable,data=[base64.b64encode(a.data).decode()],lamports=a.lamports)}
    if method=='simulateTransaction':
        result=vm.simulate_transaction(s.Transaction.from_bytes(base64.b64decode(params[0])))
        return {'value':{'err':str(result) if isinstance(result,s.FailedTransactionMetadata) else None}}
    raise ValueError(method)
deploy.rpc=rpc
actor=buyer
for step in range(12):
    data=deploy.prepare(dict(actor=str(actor),buyer=str(buyer),seller=str(seller)))
    print(data['label'])
    if 'seller to continue' in data['label'] and actor==buyer:
        actor=seller;continue
    if 'tx' not in data:break
    result=vm.send_transaction(s.Transaction.from_bytes(base64.b64decode(data['tx'])))
    assert isinstance(result,s.TransactionMetadata),str(result)
    vm.warp_to_slot(vm.get_clock().slot+2)
assert [a['status'] for a in data['vaults']]==['Released','Refunded']
test(build())
