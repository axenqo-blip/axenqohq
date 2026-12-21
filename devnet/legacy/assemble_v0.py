"""AXENQO devnet escrow. Deterministic sBPF v0 assembly and ELF writer.
Fixed ABI: 73-byte vault, system wallet signer, system wallet recipient
(or alias of signer for expired claims), canonical Clock. No CPI.
"""
import struct
from pathlib import Path
from struct import pack,unpack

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
same(6,40,9,10417)
# SHA256(buyer, task seed, program) must equal vault address.
stack_slice(-48,7,8)
stack_slice(-32,9,10385)
stack_slice(-16,9,10417)
ptr(1,10,-48)
emit(0xb7,2,0,0,3)
ptr(3,10,-80)
label('hash_call')
emit(0x85,0,0,0,-1)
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

    names=b'\0.text\0.shstrtab\0.dynamic\0.dynsym\0.dynstr\0.rel.dyn\0'
    strings=b'\0sol_sha256\0'
    start=64+3*56
    end=start+len(binary)
    dynsym=end+112
    dynstr=dynsym+48
    relocation=dynstr+16
    dynamic=b''.join(pack('<QQ',k,v) for k,v in [(6,dynsym),(11,24),(5,dynstr),(17,relocation),(18,16),(19,16),(0,0)])
    symbols=bytes(24)+pack('<IBBHQQ',1,18,0,0,0,0)
    rel=pack('<QQ',start+8*labels['hash_call'],(1<<32)+10)
    stringtab=relocation+16
    sections=(stringtab+len(names)+7)&~7
    header=pack('<16sHHIQQQIHHHHHH',b'\x7fELF\x02\x01\x01',3,247,1,start,64,sections,0,64,56,3,64,7,6)
    def segment(t,f,x,n):return pack('<IIQQQQQQ',t,f,x,x,x,n,n,8)
    header+=segment(1,5,start,len(binary))+segment(1,4,dynsym,stringtab-dynsym)+segment(2,6,end,len(dynamic))
    def section(name,t,f,x,n,link=0,size=0):
        return pack('<IIQQQQIIQQ',names.index(name),t,f,x if f else 0,x,n,link,0,1 if t==3 else 8,size)
    result=header+binary+dynamic+symbols+strings.ljust(16,b'\0')+rel+names
    return (result.ljust(sections+64,b'\0')+section(b'.text',1,6,start,len(binary))
        +section(b'.dynamic',6,3,end,112,4,16)
        +section(b'.dynsym',11,2,dynsym,48,4,24)+section(b'.dynstr',3,2,dynstr,len(strings))
        +section(b'.rel.dyn',9,2,relocation,16,3,16)+section(b'.shstrtab',3,0,stringtab,len(names)))
if __name__=='__main__':Path(__file__).with_name('axenqo.so').write_bytes(build())
