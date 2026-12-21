"""Wallet sign-in: one-use nonce challenges, ed25519 signature check in Node, hashed server-side sessions."""
import base64
import hashlib
import secrets
import subprocess
import time
from http.cookies import SimpleCookie

ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
SESSION_SECONDS = 43200
CHALLENGE_SECONDS = 180


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def address(raw):
    num = int.from_bytes(raw, 'big')
    result = ''
    while num:
        num, rem = divmod(num, 58)
        result = ALPHABET[rem] + result
    return '1' * (len(raw) - len(raw.lstrip(bytes([0])))) + result


def decode_address(text):
    """Base58 -> 32 bytes, or ValueError."""
    num = 0
    for ch in text:
        i = ALPHABET.find(ch)
        if i < 0:
            raise ValueError('Invalid address.')
        num = num * 58 + i
    raw = num.to_bytes((num.bit_length() + 7) // 8, 'big')
    raw = bytes(len(text) - len(text.lstrip('1'))) + raw
    if len(raw) != 32:
        raise ValueError('Invalid address.')
    return raw


def session_token(headers):
    cookie = SimpleCookie()
    cookie.load(headers.get('Cookie', ''))
    return cookie['session'].value if 'session' in cookie else ''


def identity(conn, headers):
    token = session_token(headers)
    if token:
        row = conn.execute('select address from sessions where token=? and expires>?', (digest(token), time.time())).fetchone()
        if row:
            return row[0]
    return ''


def challenge(conn, p, origin):
    try:
        raw = base64.b64decode(p['key'], validate=True)
    except Exception:
        raise ValueError('Invalid wallet public key.')
    if len(raw) != 32:
        raise ValueError('Invalid wallet public key.')
    addr = address(raw)
    nonce = secrets.token_urlsafe(24)
    message = f'Sign in to AXENQO at {origin}\nWallet: {addr}\nNonce: {nonce}'
    conn.execute('delete from challenges where expires<?', (time.time(),))
    conn.execute('delete from sessions where expires<?', (time.time(),))
    conn.execute('insert into challenges values(?,?,?)', (message, addr, int(time.time() + CHALLENGE_SECONDS)))
    return message


VERIFY = """const c=require('node:crypto');const [k,m,s]=process.argv.slice(1);const key=c.createPublicKey({key:Buffer.concat([Buffer.from('302a300506032b6570032100','hex'),Buffer.from(k,'base64')]),format:'der',type:'spki'});process.exit(c.verify(null,Buffer.from(m,'base64'),key,Buffer.from(s,'base64'))?0:1)"""


def login(conn, p):
    message = p['message']
    try:
        raw = base64.b64decode(p['key'], validate=True)
        signature = base64.b64decode(p['signature'], validate=True)
    except Exception:
        raise ValueError('Wallet signature could not be verified.')
    # The nonce is consumed before the signature is checked, so a message can never be replayed.
    row = conn.execute('delete from challenges where token=? and address=? and expires>? returning address', (message, address(raw), time.time())).fetchone()
    if not row:
        raise ValueError('Sign-in expired. Try again.')
    ok = len(signature) == 64 and not subprocess.run(
        ['node', '-e', VERIFY, '--', p['key'], base64.b64encode(message.encode()).decode(), p['signature']], timeout=5, capture_output=True).returncode
    if not ok:
        raise ValueError('Wallet signature could not be verified.')
    token = secrets.token_urlsafe(32)
    conn.execute('insert into sessions values(?,?,?)', (digest(token), row[0], int(time.time() + SESSION_SECONDS)))
    return token
