"""Load the pinned Windows LiteSVM extension for local devnet testing."""
from pathlib import Path
import sys, hashlib, json, urllib.request, zipfile, io, runpy
root=Path(__file__).resolve().parent
expected='f36db7b43088866081b5d37ff62668551e30dd136b9ee58a5fb524fcd828082d'
def validate(data):
    if hashlib.sha256(data).hexdigest()!=expected: raise RuntimeError('Unexpected Solders checksum')
    return data
wheel=root/'solders.whl'
if not wheel.exists():
    with urllib.request.urlopen('https://pypi.org/pypi/solders/0.29.0/json',timeout=20) as response:
        files=json.load(response)['urls']
    url=next(f['url'] for f in files if f['digests']['sha256']==expected and f['url'].startswith('https://files.pythonhosted.org/'))
    with urllib.request.urlopen(url,timeout=90) as response:wheel.write_bytes(validate(response.read()))
with zipfile.ZipFile(io.BytesIO(validate(wheel.read_bytes()))) as archive:
    module=archive.read('solders/solders.pyd')
extension=root/'solders.pyd'
if not extension.exists() or extension.read_bytes()!=module:extension.write_bytes(module)
sys.path.insert(0,str(root))
from assemble import build
if (root/'axenqo.so').read_bytes()!=build():raise RuntimeError('Unexpected devnet binary')
runpy.run_path(str(root/('test_flow.py' if '--test' in sys.argv else 'deploy.py')),run_name='__main__')
