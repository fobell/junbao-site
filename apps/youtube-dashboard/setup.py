import os, secrets, getpass, hashlib, sys
from pathlib import Path
local='--local' in sys.argv
base=Path('data').resolve() if local else Path('/etc/junbao-yt')
os.umask(0o077)
base.mkdir(mode=0o700,exist_ok=True)
if '--password-stdin' in sys.argv:
    if sys.stdin.isatty(): sys.exit('Use a private pipe, or omit --password-stdin')
    p=sys.stdin.readline(1025).rstrip('\r\n')
else:
    if not sys.stdin.isatty(): sys.exit('Interactive setup requires a private terminal')
    p=getpass.getpass('Dashboard password (16+ characters): ')
    if p!=getpass.getpass('Repeat: '): sys.exit('Different passwords')
if not 16<=len(p)<=1024: sys.exit('Invalid password length')
salt=secrets.token_hex(16)
digest=hashlib.scrypt(p.encode(),salt=salt.encode(),n=32768,r=8,p=3,maxmem=128<<20).hex()
with (base/'runtime.env').open('x') as f:
    print('ORIGIN='+('https://localhost:8443' if local else 'https://yt.junbao.ai'),
          'SESSION_KEY='+secrets.token_hex(48),'PASSWORD_HASH='+salt+':'+digest,
          'DATA_DIR='+ (str(base) if local else '/data'),
          'GOOGLE_CLIENT_ID=','GOOGLE_CLIENT_SECRET=','SYNC_HOURS=24','NOTION_TOKEN=','REVENUE_CHANNELS=',sep='\n',file=f)
