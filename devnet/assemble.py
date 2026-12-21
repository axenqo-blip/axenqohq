"""AXENQO devnet escrow. Deterministic sBPF v3 assembly and ELF writer.
The instruction stream and escrow rules are unchanged from the v0 build kept in legacy/.
v3 differences: static syscall (call imm = murmur3 hash of the name, no relocation), a minimal strict ELF
(header + one executable program header, e_flags=3, bytecode at 0x1_0000_0000).
Fixed ABI: 73-byte vault, system wallet signer, system wallet recipient
(or alias of signer for expired claims), canonical Clock. No CPI.
"""
import struct
from pathlib import Path
from struct import pack,unpack

def murmur3_32(data,seed=0):
    c1,c2,m=0xcc9e2d51,0x1b873593,0xffffffff
    h=seed;n=len(data);body=n-n%4
    for i in range(0,body,4):
        k=int.from_bytes(data[i:i+4],'little')
        k=(k*c1)&m;k=((k<<15)|(k>>17))&m;k=(k*c2)&m
        h^=k;h=((h<<13)|(h>>19))&m;h=(h*5+0xe6546b64)&m
    tail=data[body:];k=0
    for j,b in enumerate(tail):k|=b<<(8*j)
    if tail:
        k=(k*c1)&m;k=((k<<15)|(k>>17))&m;k=(k*c2)&m;h^=k
    h^=n;h^=h>>16;h=(h*0x85ebca6b)&m;h^=h>>13;h=(h*0xc2b2ae35)&m;h^=h>>16
    return h
SOL_SHA256=murmur3_32(b'sol_sha256')
assert SOL_SHA256==0x11f49d86
SOL_GET_RENT=murmur3_32(b'sol_get_rent_sysvar')
SOL_GET_RENT-=(1<<32)*(SOL_GET_RENT>>31)  # imm is a signed 32-bit field
code=[]
labels={}
def label(name):labels[name]=len(code)
def emit(op,dst=0,src=0,off=0,imm=0):code.append((op,dst,src,off,imm))
def move(dst,src):emit(0xbf,dst,src)
def add(reg,n):emit(7,reg,0,0,n)
def read(dst,base,off,size=8):emit({1:0x71,8:0x79}[size],dst,base,off)
def write(base,off,src,size=8):emit({1:0x73,8:0x7b}[size],base,src,off)
def fail_if_ne(reg,n):emit(0x55,reg,0,'fail',n)
def expect(base,off,n,size=8):
    read(0,base,off,size)
    fail_if_ne(0,n)
def same(a,x,b,y):
    for i in range(0,32,8):
        read(0,a,x+i)
        read(2,b,y+i)
        emit(0x5d,0,2,'fail')
def copy(a,x,b,y):
    for i in range(0,32,8):
        read(0,a,x+i)
        write(b,y+i,0)
def ptr(r,b,n):
    move(r,b)
    add(r,n)
def stack_slice(offset,base,delta):
    ptr(0,base,delta)
    write(10,offset,0)
    emit(0xb7,0,0,0,32)
    write(10,offset+8,0)
# The following offsets use Solana's aligned loader serialization.
expect(1,0,4)
ptr(6,1,8)
expect(6,0,255,1)
expect(6,2,1,1)
expect(6,80,73)
ptr(7,6,10416)
expect(7,0,255,1)
expect(7,1,1,1)
expect(7,80,0)
ptr(8,7,10336)
read(0,8,0,1)
emit(0x15,0,0,'alias',1)
fail_if_ne(0,255)
expect(8,80,0)
ptr(9,8,10336)
emit(5,0,0,'clock')
label('alias')
ptr(9,8,8)
move(8,7)
label('clock')
expect(9,0,255,1)
expect(9,80,40)
clock=bytes([6,167,213,23,24,199,116,201,40,86,99,152,105,29,94,182,139,94,184,163,155,75,109,92,115,85,91,33,0,0,0,0])
for i in range(0,32,8):
    low,high=unpack('<ii',clock[i:i+8])
    emit(0x18,2,0,0,low)
    emit(0,0,0,0,high)
    read(0,9,8+i)
    emit(0x5d,0,2,'fail')
# Clock followed by instruction length, instruction data and program ID.
read(0,6,72)
emit(0xa5,0,0,'fail',10000000)
read(0,9,10376)
emit(0x15,0,0,'settle',1)
fail_if_ne(0,33)
expect(9,10384,0,1)
expect(6,88,0,1)
emit(0x1d,7,8,'fail')
# Init must be funded with reward + the cluster's rent exemption for 73 bytes, read from the Rent sysvar (never hard-coded:
# it is 517575 on devnet and mainnet, 1398960 in LiteSVM). Otherwise release and refunds would fail on rent and lock the funds.
# required = (128 + 73) * lamports_per_byte * threshold (1.0 or 2.0, anything else is refused) + reward
ptr(1,10,-120)
emit(0x85,0,0,0,SOL_GET_RENT)
fail_if_ne(0,0)
read(2,10,-120)
emit(0x25,2,0,'fail',1000000000)
move(3,2);emit(0x67,3,0,0,7)
move(4,2);emit(0x67,4,0,0,6)
move(5,2);emit(0x67,5,0,0,3)
emit(0x0f,2,3);emit(0x0f,2,4);emit(0x0f,2,5)
read(0,10,-112)
emit(0x18,3,0,0,0);emit(0,0,0,0,0x3FF00000)
emit(0x1d,0,3,'rentdone')
emit(0x18,3,0,0,0);emit(0,0,0,0,0x40000000)
emit(0x5d,0,3,'fail')
emit(0x0f,2,2)
label('rentdone')
add(2,10000000)
read(0,6,72)
emit(0xad,0,2,'fail')
same(6,40,9,10417)
# SHA256(buyer, task seed, program) must equal vault address.
stack_slice(-48,7,8)
stack_slice(-32,9,10385)
stack_slice(-16,9,10417)
ptr(1,10,-48)
emit(0xb7,2,0,0,3)
ptr(3,10,-80)
emit(0x85,0,0,0,SOL_SHA256)
fail_if_ne(0,0)
same(6,8,10,-80)
emit(0xb7,0,0,0,1)
write(6,88,0,1)
copy(7,8,6,89)
copy(8,8,6,121)
read(0,9,88)
write(6,153,0)
emit(5,0,0,'success')
label('settle')
same(6,40,9,10385)
expect(6,88,1,1)
expect(8,2,1,1)
read(0,9,10384,1)
emit(0x15,0,0,'refund',2)
fail_if_ne(0,1)
same(6,89,7,8)
same(6,121,8,8)
emit(0xb7,4,0,0,2)
emit(5,0,0,'pay')
label('refund')
same(6,89,8,8)
emit(0x1d,7,8,'timeout')
same(6,121,7,8)
emit(5,0,0,'return')
label('timeout')
read(0,6,153)
add(0,1512000)
read(2,9,88)
emit(0xad,2,0,'fail')
label('return')
emit(0xb7,4,0,0,3)
label('pay')
read(0,8,72)
move(2,0)
add(0,10000000)
emit(0xad,0,2,'fail')
write(8,72,0)
read(0,6,72)
add(0,-10000000)
write(6,72,0)
write(6,88,4,1)
label('success')
emit(0xb7,0)
emit(0x95)
label('fail')
emit(0xb7,0,0,0,1)
emit(0x95)

def build():
    binary=b''.join(pack('<BBhi',op,dst+(src<<4),labels[off]-i-1 if isinstance(off,str) else off,imm) for i,(op,dst,src,off,imm) in enumerate(code))
    base=1<<32  # MM_BYTECODE_START
    header=pack('<16sHHIQQQIHHHHHH',b'\x7fELF\x02\x01\x01'+bytes(9),3,247,1,base,64,0,3,64,56,1,64,0,0)
    segment=pack('<IIQQQQQQ',1,1,64+56,base,base,len(binary),len(binary),8)  # PT_LOAD, PF_X
    return header+segment+binary
if __name__=='__main__':Path(__file__).with_name('axenqo.so').write_bytes(build())
