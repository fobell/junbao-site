import os, secrets, getpass, hashlib, sys
from pathlib import Path
local='--local' in sys.argv
base=Path('data').resolve() if local else Path('/etc/junbao-yt')
os.umask(0o077)
base.mkdir(exist_ok=True)
p=getpass.getpass('Dashboard password (16+ characters): ')
if len(p)<16 or p!=getpass.getpass('Repeat: '): sys.exit('Invalid or different password')
salt=secrets.token_hex(16)
digest=hashlib.scrypt(p.encode(),salt=salt.encode(),n=32768,r=8,p=3,maxmem=128<<20).hex()
with (base/'runtime.env').open('x') as f:
    print('ORIGIN='+('https://localhost:8443' if local else 'https://yt.junbao.ai'),
          'SESSION_KEY='+secrets.token_hex(48),'PASSWORD_HASH='+salt+':'+digest,
          'DATA_DIR='+ (str(base) if local else '/data'),
          'GOOGLE_CLIENT_ID=','GOOGLE_CLIENT_SECRET=','SYNC_HOURS=3','NOTION_TOKEN=','REVENUE_CHANNELS=',sep='\n',file=f)
