from plan import *
vm=s.LiteSVM()
vm.set_sigverify(False)
vm.set_transaction_history(0)
buyer,seller,third=[Pubkey.new_unique() for _ in range(3)]
for who in (buyer,seller,third):
    vm.set_account(who,s.Account(2000000000,b'',system))
rent=vm.minimum_balance_for_rent_exemption
def run(user,ixs,success=True):
    tx=transaction(user,ixs,vm.latest_blockhash())
    assert len(bytes(tx))<=1232
    r=vm.send_transaction(tx)
    assert isinstance(r,s.TransactionMetadata)==success,str(r)[:1500]
def test(program):
    pid,buffer,data,stages=deployment(buyer,program,'devnet01',rent)
    for name,ixs in stages:
        run(buyer,ixs)
    assert vm.get_account(pid).executable
    assert vm.get_account(data).data[45:]==program
    print('Loader deployment verified',len(stages),'transactions')
    vm.warp_to_slot(vm.get_clock().slot+2)
    reward=10000000
    for i in range(3):
        import hashlib
        task_id = "AXQ-TEST000" + str(i)
        seed = hashlib.sha256(task_id.encode()).hexdigest()[:32]
        vault,new=create(buyer,seed,pid,73,reward+rent(73))
        def ix(action,actor,destination):
            return s.Instruction(pid,bytes([action])+(seed.encode() if action==0 else b''),[meta(vault,False,True),meta(actor,True,True),meta(destination,False,action!=0),meta(clock,False,False)])
        run(buyer,[new,ix(0,buyer,seller)])
        assert vm.get_balance(vault)==reward+rent(73)
        run(third,[ix(1,third,seller)],False)
        run(buyer,[ix(1,buyer,third)],False)
        run(buyer,[ix(2,buyer,buyer)],False)
        user,target,action=[(buyer,seller,1),(seller,buyer,2),(buyer,buyer,2)][i]
        if i==2:vm.warp_to_slot(vm.get_clock().slot+1512001)
        before=vm.get_balance(target)
        run(user,[ix(action,user,target)])
        assert vm.get_balance(target)-before==reward-(5000 if target==user else 0)
        assert vm.get_balance(vault)==rent(73)
        run(user,[ix(action,user,target)],False)
        print(['Release','Seller refund','Timeout refund'][i], 'verified',reward)
if __name__=='__main__':test(Path('outputs/axenqo.so').read_bytes())
