"""Loopback-only devnet transaction builder. All signing stays in the connected wallet."""
from pathlib import Path
import sys, json, base64, hashlib
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parent))
from plan import *

base='http://127.0.0.1:8742'
root=Path(__file__).resolve().parent
program=(root/'axenqo.so').read_bytes()
digest=hashlib.sha256(program).hexdigest()
def rpc(method,*params):
    payload=json.dumps(dict(jsonrpc='2.0',method=method,params=params,id=1)).encode()
    with urlopen(Request('https://api.devnet.solana.com',payload,{'Content-Type':'application/json'}),timeout=15) as r:
        result=json.load(r)
    if 'error' in result:raise ValueError(str(result['error']))
    return result['result']

def account(key):
    result=rpc('getAccountInfo',str(key),{'commitment':'confirmed','encoding':'base64'})['value']
    if result:result['bytes']=base64.b64decode(result.pop('data')[0])
    return result
def check(ok,reason):
    if not ok:raise ValueError(reason)
def prepare(req):
    check(rpc('getGenesisHash')=='EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG','Unexpected cluster')
    buyer=Pubkey.from_string(req['buyer'])
    seller=Pubkey.from_string(req['seller'])
    actor=Pubkey.from_string(req['actor'])
    check(buyer!=seller and buyer.is_on_curve() and seller.is_on_curve(),'Choose two different wallets.')
    check(actor in (buyer,seller),'Connect buyer or seller.')
    rent=lambda n:rpc('getMinimumBalanceForRentExemption',n)
    pid,buffer,data,stages=deployment(buyer,program,digest[:18],rent)
    current=account(pid)
    result=dict(program=str(pid),sha256=digest,steps=len(stages))
    if not current:
        check(actor==buyer,'Connect the buyer for deployment.')
        buf=account(buffer)
        step=0
        if buf:
            check(buf['owner']==str(loader) and buf['bytes'][:37]==pack('<IB',1,1)+bytes(buyer),'Unexpected buffer authority')
            actual=buf['bytes'][37:]
            check(len(actual)==len(program),'Buffer size mismatch')
            step=len(stages)-1
            for offset in range(0,len(program),980):
                if actual[offset:offset+980]!=program[offset:offset+980]:
                    step=1+offset//980
                    break
        name,ixs=stages[step]
        result['label']=f'{step+1}/{len(stages)} · {name}'
    else:
        a=account(data)
        check(current['executable'] and current['owner']==str(loader) and current['bytes'][4:]==bytes(data) and a and a['bytes'][45:]==program and a['bytes'][12:45]==bytes([1])+bytes(buyer),'Deployed bytes or authority mismatch')
        result['deployed']=True
        result['vaults']=[]
        ixs=None
        for action in (1,2):
            seed=hashlib.sha256(bytes(seller)+bytes([action])+bytes(pid)).hexdigest()[:32]
            vault,new=create(buyer,seed,pid,73,10000000+rent(73))
            state=account(vault)
            if state:
                check(state['owner']==str(pid) and state['bytes'][1:65]==bytes(buyer)+bytes(seller),'Unexpected vault')
                status=state['bytes'][0]
                check(status in [1,action+1],'Unexpected settlement')
            else:status=0
            result['vaults'].append(dict(address=str(vault),status=['Empty','Funded','Released','Refunded'][status],lamports=state['lamports'] if state else 0))
            if status>1 or ixs is not None:continue
            target=seller if not status or action==1 else buyer
            signer=seller if status and action==2 else buyer
            if signer!=actor:
                result['label']='Connect the '+('seller' if signer==seller else 'buyer')+' to continue'
                ixs=[]
                continue
            payload=bytes([action]) if status else bytes([0])+seed.encode()
            instruction=s.Instruction(pid,payload,[meta(vault,False,True),meta(actor,True,True),meta(target,False,bool(status)),meta(clock,False,False)])
            ixs=[instruction] if status else [new,instruction]
            result['label']=('Release to seller' if action==1 else 'Refund buyer') if status else 'Fund test vault '+str(action)+' · 0.01 devnet SOL + rent'
        if ixs is None:
            result['label']='Release and refund verified'
            # Enable app escrow only after both real devnet settlement proofs complete.
            if __name__=='__main__' and (root.parent/'server.py').is_file():
                (root/'program-id.txt').write_text(str(pid),encoding='ascii')
        if not ixs:return result
    block=s.Hash.from_string(rpc('getLatestBlockhash',{'commitment':'confirmed'})['value']['blockhash'])
    tx=transaction(actor,ixs,block)
    wire=base64.b64encode(bytes(tx)).decode()
    simulation=rpc('simulateTransaction',wire,{'encoding':'base64','commitment':'confirmed','sigVerify':False})['value']
    check(not simulation['err'],'Simulation: '+str(simulation['err']))
    return dict(result,tx=wire)
class Handler(BaseHTTPRequestHandler):
    def reply(self,mime,body):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path!='/':return self.send_error(404)
        self.reply('text/html; charset=utf-8',(root/'devnet.html').read_bytes())
    def do_POST(self):
        if self.headers.get('Origin')!=base or self.path!='/prepare':return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            check(0<n<1024,'Invalid message')
            output=prepare(json.loads(self.rfile.read(n)))
        except Exception as err:output=dict(error=str(err))
        self.reply('application/json',json.dumps(output).encode())
if __name__=='__main__':
    print(base,flush=True)
    HTTPServer(('127.0.0.1',8742),Handler).serve_forever()

