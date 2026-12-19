"""Optional local Chromium smoke test using synthetic data and disposable TLS."""
import sys, urllib.parse, shutil, base64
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
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1,DNS:localhost','-keyout',tmp+'/key','-out',tmp+'/cert'],check=True,stderr=subprocess.DEVNULL)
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
                    c.execute('INSERT INTO daily VALUES(?,?,?,?,?)',(k,v,str(s.today()-s.timedelta(days=j+2)),['videoOnDemand','shorts'][i],s.json.dumps([100+j,60,30,50,4,1,None])))
    assert s.save_earn(s.names[0],s.names[0],'2025-01-02','1234')
    tls=ssl.create_default_context(cafile=tmp+'/cert')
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
        pub=subprocess.check_output(['openssl','x509','-in',tmp+'/cert','-pubkey','-noout'])
        der=subprocess.check_output(['openssl','pkey','-pubin','-outform','der'],input=pub)
        pin=base64.b64encode(hashlib.sha256(der).digest()).decode()
        executable=shutil.which('chromium')
        opts={'executable_path':executable} if executable else ({'channel':'chrome'} if sys.platform=='darwin' else {})
        b=pl.chromium.launch(**opts,args=['--ignore-certificate-errors-spki-list='+pin])
        for width in [1366,390,320]:
            p=b.new_page(viewport={'width':width,'height':900},color_scheme='dark' if width<400 else 'light')
            errors=[]
            p.on('pageerror',lambda e: errors.append(str(e)))
            for page in ('/about','/privacy','/terms'):
                assert p.goto(s.origin+page).status==200
                assert p.locator('main h1').is_visible()
                assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert p.evaluate("getComputedStyle(document.body).maxWidth!=='none'")
                assert not p.locator('script,form').count()
            assert not p.context.cookies()
            p.goto(s.origin)
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.fill('input',pw)
            p.click('button')
            p.wait_for_selector('tbody tr',timeout=5000)
            assert p.locator('tbody tr').count()==2
            assert p.locator('header a[href="/privacy"]').is_visible()
            accounts=p.locator('#accounts article')
            assert '1,234 / 4,000 小时' in accounts.first.inner_text()
            assert '截至 2025-01-02' in accounts.first.inner_text()
            assert '估算' not in p.inner_text('#accounts')
            assert accounts.first.locator('a').get_attribute('href').endswith('/'+s.names[0]+'/monetization/overview')
            if width==1366: assert '待核对' in accounts.last.inner_text()
            accounts.last.locator('[data-earn]').click()
            assert p.locator('#earnDialog').is_visible()
            assert p.inner_text('#earnChannel')=='@'+s.names[1]
            assert p.evaluate('document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth')
            p.fill('input[name=asOf]','2025-01-03')
            p.fill('input[name=hours]','256')
            assert p.evaluate("""() => {
                const luminance = css => {
                    const rgb = css.match(/[0-9]+/g).slice(0,3).map(x=>x/255)
                    const [r,g,b] = rgb.map(x=>x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4)
                    return .05 + .2126*r + .7152*g + .0722*b
                }
                return [...document.querySelectorAll('article, td, th, a, small, select, button, time, .meter b, dialog p, dialog label, dialog input:not([type=hidden])')].every(el=>{
                    let bg=el
                    while(bg.parentElement && getComputedStyle(bg).backgroundColor==='rgba(0, 0, 0, 0)') bg=bg.parentElement
                    const ratio=luminance(getComputedStyle(el).color)/luminance(getComputedStyle(bg).backgroundColor)
                    return Math.max(ratio,1/ratio) >= 4.5
                })
            }""")
            p.click('#earnSave')
            p.wait_for_selector('#earnDialog',state='hidden')
            p.wait_for_selector('#accounts time[datetime="2025-01-03"]')
            assert '256 / 4,000 小时' in accounts.last.inner_text()
            assert '1,234 / 4,000 小时' in accounts.first.inner_text()
            accounts.first.locator('[data-earn]').click()
            assert p.input_value('input[name=hours]')=='1234'
            p.click('#earnCancel')
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.select_option('#kind','SHORTS')
            assert p.locator('tbody tr').count()==1
            p.select_option('#channel',s.names[0])
            assert p.locator('tbody tr').count()==0
            p.select_option('#kind','')
            p.select_option('#range','7')
            assert '728' in p.inner_text('#cards')
            assert '1,234 / 4,000 小时' in p.inner_text('#accounts')
            assert '256 / 4,000 小时' not in p.inner_text('#accounts')
            p.click('form[action="/logout"] button')
            p.wait_for_url(s.origin+'/login')
            assert p.evaluate("fetch('/api/data').then(x=>x.status)")==401
            assert not errors,errors
            print(width,'OK')
        b.close()
    http.shutdown()
    http.server_close()
