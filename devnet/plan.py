from pathlib import Path
from struct import pack
import solders as s

Pubkey=s.Pubkey
meta=s.AccountMeta
loader=Pubkey.from_string('BPFLoaderUpgradeab1e11111111111111111111111')
clock=Pubkey.from_string('SysvarC1ock11111111111111111111111111111111')
rent_id=Pubkey.from_string('SysvarRent111111111111111111111111111111111')
system=Pubkey.default()
def create(user,seed,owner,size,amount):
    address=Pubkey.create_with_seed(user,seed,owner)
    ix=s.create_account_with_seed(dict(from_pubkey=user,to_pubkey=address,base=user,seed=seed,lamports=amount,space=size,owner=owner))
    return address,ix
def transaction(payer,ixs,blockhash):
    return s.Transaction.new_unsigned(s.Message.new_with_blockhash(ixs,payer,blockhash))
def deployment(user,program,tag,rent):
    buffer,allocate=create(user,'buffer'+tag,loader,len(program)+37,rent(len(program)+37))
    pid,new_program=create(user,'program'+tag,loader,36,rent(36))
    data,_=Pubkey.find_program_address([bytes(pid)],loader)
    authority=meta(user,True,True)
    storage=meta(buffer,False,True)
    init=s.Instruction(loader,pack('<I',0),[storage,authority])
    stages=[('Initialize buffer',[allocate,init])]
    for offset in range(0,len(program),980):
        chunk=program[offset:offset+980]
        write=s.Instruction(loader,pack('<IIQ',1,offset,len(chunk))+chunk,[storage,authority])
        stages.append((f'Write at {offset}',[write]))
    deploy=s.Instruction(loader,pack('<IQ',2,len(program)),[authority,meta(data,False,True),meta(pid,False,True),storage,meta(rent_id,False,False),meta(clock,False,False),meta(system,False,False),authority])
    stages.append(('Deploy program',[new_program,deploy]))
    return pid,buffer,data,stages
