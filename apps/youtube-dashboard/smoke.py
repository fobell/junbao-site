"""Optional local Chromium smoke test using synthetic data and disposable TLS."""
import sys, urllib.parse
from http.client import HTTPSConnection
import server as s
import tempfile, subprocess, threading, secrets, os, ssl, hashlib
from pathlib import Path
from contextlib import closing
with tempfile.TemporaryDirectory() as tmp:
    s.file=Path(tmp)/'test.db'
    s.init()
    s.key=secrets.token_bytes(48)
    pw=secrets.token_hex(24)
    os.environ['PASSWORD_HASH']='s:'+hashlib.scrypt(pw.encode(),salt=b's',n=32768,r=8,p=3,maxmem=128<<20).hex()
    http=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
    s.origin='https://127.0.0.1:'+str(http.server_port)
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',tmp+'/key','-out',tmp+'/cert'],check=True,stderr=subprocess.DEVNULL)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp+'/cert',tmp+'/key')
    http.socket=ctx.wrap_socket(http.socket,server_side=True)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    with closing(s.db()) as c,c:
        for i,k in enumerate(s.names):
            c.execute('INSERT INTO channel VALUES(?,?,?,?,?,?)',(k,k,'mock',s.json.dumps(dict(subscriberCount=330+i,videoCount=1,viewCount=2900)),int(s.time.time()),''))
            c.execute('INSERT INTO video VALUES(?,?,?)',(k,k,s.json.dumps(dict(title='Test <b>video</b>',date='2026-01-01',duration='PT1M',state='public',views=2900))))
            for j in range(1,29):
                for v in ['',k]:
                    c.execute('INSERT INTO daily VALUES(?,?,?,?,?)',(k,v,str(s.today()-s.timedelta(days=j)),['VIDEO_ON_DEMAND','SHORTS'][i],s.json.dumps([100+j,60,30,50,4,1,None])))
    tls=ssl.create_default_context(cafile=tmp+'/cert')
    tls.check_hostname=False  # exact disposable test cert is trusted only here
    conn=HTTPSConnection(*http.server_address,context=tls)
    conn.request('POST','/login',urllib.parse.urlencode(dict(password=pw)),{'Origin':s.origin})
    response=conn.getresponse()
    cookie=response.getheader('Set-Cookie').split(';')[0]
    response.read()
    conn.request('GET','/api/data',headers={'Cookie':cookie})
    res=conn.getresponse()
    assert res.status==200
    subprocess.run(['node','test_ui.cjs'],input=res.read(),check=True)
    conn.close()
    print('TLS and login OK')
    if '--headless-api' in sys.argv:
        http.shutdown()
        http.server_close()
        sys.exit(0)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pl:
        b=pl.chromium.launch(executable_path='/usr/bin/chromium')
        for width in [1366,390]:
            p=b.new_page(ignore_https_errors=True,viewport={'width':width,'height':900},color_scheme='dark' if width<400 else 'light')
            errors=[]
            p.on('pageerror',lambda e: errors.append(str(e)))
            p.goto(s.origin)
            p.fill('input',pw)
            p.click('button')
            p.wait_for_selector('tbody tr',timeout=5000)
            assert p.locator('tbody tr').count()==2
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.select_option('#kind','SHORTS')
            assert p.locator('tbody tr').count()==1
            p.select_option('#channel',s.names[0])
            assert p.locator('tbody tr').count()==0
            p.select_option('#kind','')
            p.select_option('#range','7')
            assert '728' in p.inner_text('#cards')
            assert not errors,errors
            print(width,'OK')
        b.close()
    http.shutdown()
    http.server_close()
