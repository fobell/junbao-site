import base64, os, sys, sqlite3, json, time, threading, secrets, hmac, hashlib, ssl, csv, io, re, math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from contextlib import closing

os.umask(0o077)
env=os.getenv
origin=env('ORIGIN','')
names=['BoomToBankrupt','PlainlyCuriousLab']
fixed='UCluBaG-eV_W4ScnQauP_k_g'
client=env('GOOGLE_CLIENT_ID','')
secret=env('GOOGLE_CLIENT_SECRET','')
notion=env('NOTION_TOKEN','')
paid=env('REVENUE_CHANNELS','').split(',')
callback=origin+'/oauth/callback'
key=env('SESSION_KEY','').encode()
hours=int(env('SYNC_HOURS','3'))
file=Path(env('DATA_DIR','data'))/'yt.sqlite3'
lock=threading.Lock()
gate=threading.Lock()
sessions,states,tries={},{},[]
metrics='views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost'
def today():
    return datetime.now(ZoneInfo('America/Los_Angeles')).date()
def db():
    return sqlite3.connect(file,timeout=15)
def init():
    with closing(db()) as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS channel(k TEXT PRIMARY KEY,id TEXT,token TEXT,info TEXT,last INTEGER,error TEXT);
        CREATE TABLE IF NOT EXISTS video(k TEXT,id TEXT,info TEXT,PRIMARY KEY(k,id));
        CREATE TABLE IF NOT EXISTS history(k TEXT,t INTEGER,info TEXT,PRIMARY KEY(k,t));
        CREATE TABLE IF NOT EXISTS snap(k TEXT,id TEXT,t INTEGER,v INTEGER,PRIMARY KEY(k,id,t));
        CREATE TABLE IF NOT EXISTS daily(k TEXT,id TEXT,d TEXT,kind TEXT,stats TEXT,PRIMARY KEY(k,id,d,kind));
        CREATE TABLE IF NOT EXISTS asset(id TEXT PRIMARY KEY,issue TEXT,backup TEXT);
        CREATE TABLE IF NOT EXISTS studio(id TEXT PRIMARY KEY,period TEXT,impressions INTEGER,ctr REAL);
        CREATE TABLE IF NOT EXISTS status(k TEXT PRIMARY KEY,msg TEXT);
        ''')
def request(url,data=None,headers=None):
    with urlopen(Request(url,data,headers or {}),timeout=35) as r:
        return json.load(r)
def token(**params):
    return request('https://oauth2.googleapis.com/token',urlencode(dict(client_id=client,client_secret=secret,**params)).encode())
def google(access,path,**query):
    base='https://youtubeanalytics.googleapis.com/v2/' if path=='reports' else 'https://www.googleapis.com/youtube/v3/'
    return request(base+path+'?'+urlencode(query),headers={'Authorization':'Bearer '+access})
def bind(k,code):
    result=token(code=code,redirect_uri=callback,grant_type='authorization_code')
    a=result['access_token']
    mine=google(a,'channels',part='id',mine='true')['items']
    expected=fixed if k==names[0] else google(a,'channels',part='id',forHandle=k)['items'][0]['id']
    if len(mine)!=1 or mine[0]['id']!=expected or (k==names[1] and expected==fixed):
        raise ValueError()
    with closing(db()) as c,c:
        old=c.execute('SELECT id FROM channel WHERE k=?',(k,)).fetchone()
        if old and old[0]!=expected: raise ValueError()
        c.execute('INSERT INTO channel(k,id,token) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET token=excluded.token',(k,expected,result['refresh_token']))
def reports(a,vid,start,end,money=False):
    if start>end: return []
    q=dict(ids='channel==MINE',startDate=start,endDate=end,dimensions='day,creatorContentType',
           metrics='estimatedRevenue' if money else metrics,sort='day',maxResults=200,startIndex=1)
    if vid: q['filters']='video=='+vid
    rows=[]
    while True:
        batch=google(a,'reports',**q).get('rows',[])
        rows.extend(batch)
        if len(batch)<200: return rows
        q['startIndex']+=len(batch)
def sync(k,cid,refresh,last):
    a=token(refresh_token=refresh,grant_type='refresh_token')['access_token']
    ch=google(a,'channels',part='snippet,statistics,contentDetails',mine='true')['items'][0]
    if ch['id']!=cid: raise ValueError()
    pl=ch['contentDetails']['relatedPlaylists']['uploads']
    ids=[]
    page=''
    while True:
        batch=google(a,'playlistItems',part='contentDetails',playlistId=pl,maxResults=50,pageToken=page)
        ids.extend(x['contentDetails']['videoId'] for x in batch['items'])
        page=batch.get('nextPageToken')
        if not page: break
    videos={}
    for i in range(0,len(ids),50):
        for x in google(a,'videos',part='snippet,status,statistics,contentDetails',id=','.join(ids[i:i+50]))['items']:
            if x['snippet']['channelId']!=cid: continue
            st=x['status']
            videos[x['id']]=dict(title=x['snippet']['title'],date=st.get('publishAt') or x['snippet']['publishedAt'],
                duration=x['contentDetails']['duration'],state='定时' if st.get('publishAt') else st['privacyStatus'],
                views=int(x['statistics'].get('viewCount',0)),likes=x['statistics'].get('likeCount'),comments=x['statistics'].get('commentCount'))
    now=int(time.time())
    with closing(db()) as c,c:
        known={r[0] for r in c.execute('SELECT id FROM video WHERE k=?',(k,))}
        c.execute('INSERT OR REPLACE INTO history VALUES(?,?,?)',(k,now,json.dumps(ch['statistics'])))
        c.executemany('INSERT OR REPLACE INTO snap VALUES(?,?,?,?)',[(k,v,now,x['views']) for v,x in videos.items()])
    end=str(today()-timedelta(days=1))
    cutoff=str(datetime.fromtimestamp(last,ZoneInfo('America/Los_Angeles')).date()-timedelta(days=10)) if last else ''
    updates=[]
    warning=''
    for v in ['',*videos]:
        date=videos[v]['date'] if v else ch['snippet']['publishedAt']
        start=str(datetime.fromisoformat(date.replace('Z','+00:00')).date()-timedelta(days=1))
        if not v or v in known: start=max(start,cutoff)
        rows=reports(a,v,start,end)
        rev={}
        if k in paid and not warning:
            try: rev={(d,t):r for d,t,r in reports(a,v,start,end,True)}
            except HTTPError as e:
                if e.code not in (400,403): raise
                warning='收益报表不可用，请检查获利资格与授权'
        for d,t,*m in rows:
            updates.append((k,v,d,t,json.dumps(m+[rev.get((d,t))])))
    with closing(db()) as c,c:
        if warning:
            old={(v,d,t):json.loads(m)[-1] for v,d,t,m in c.execute('SELECT id,d,kind,stats FROM daily WHERE k=?',(k,))}
            updates=[(k,v,d,t,json.dumps(json.loads(m)[:-1]+[old.get((v,d,t))])) if json.loads(m)[-1] is None else (k,v,d,t,m) for k,v,d,t,m in updates]
        c.execute('DELETE FROM video WHERE k=?',(k,))
        c.executemany('INSERT INTO video VALUES(?,?,?)',[(k,v,json.dumps(x)) for v,x in videos.items()])
        c.executemany('INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?)',updates)
        c.execute('UPDATE channel SET info=?,last=?,error=? WHERE k=?',(json.dumps(ch['statistics']),now,warning,k))
def assets():
    cursor=None
    rows={}
    while True:
        payload={'page_size':100}
        if cursor: payload['start_cursor']=cursor
        result=request('https://api.notion.com/v1/data_sources/43ba26a6-e1a4-81da-8f32-000b66ba59ad/query',json.dumps(payload).encode(),
            {'Authorization':'Bearer '+notion,'Notion-Version':'2025-09-03','Content-Type':'application/json'})
        for item in result['results']:
            p=item['properties']
            def value(field):
                x=p[field]
                val=x[x['type']]
                if isinstance(val,list): return ''.join(y['plain_text'] for y in val)
                if isinstance(val,dict): return val.get('name','')
                return val
            vid=value('Video ID')
            if vid:
                if vid in rows: raise ValueError()
                rows[vid]=(vid,value('期号'),(value('冷备与清理状态') or '')+(' · 本地已清' if value('本地已彻底删除') else ''))
        cursor=result.get('next_cursor')
        if not cursor: break
        time.sleep(.4)
    with closing(db()) as c,c:
        c.execute('BEGIN')
        c.execute('DELETE FROM asset')
        c.executemany('INSERT INTO asset VALUES(?,?,?)',rows.values())
def work():
    try:
        with closing(db()) as c:
            for args in c.execute('SELECT k,id,token,last FROM channel').fetchall():
                try: sync(*args)
                except Exception as e:
                    msg='同步失败，请检查网络或授权'
                    if isinstance(e,HTTPError):
                        msg={400:'授权过期或报表参数错误',401:'请重新授权',403:'检查 API 配额、权限及启用状态',429:'配额或速率超限'}.get(e.code,msg)+' HTTP '+str(e.code)
                    with c: c.execute('UPDATE channel SET error=? WHERE k=?',(msg,args[0]))
            if notion:
                try: assets(); err=''
                except Exception: err='Notion 读取失败，保留上次缓存'
                with c: c.execute('INSERT OR REPLACE INTO status VALUES(?,?)',('notion',err))
    finally: lock.release()
def launch(after_bind=False):
    def queued():
        lock.acquire()
        work()
    if after_bind:
        threading.Thread(target=queued,daemon=True).start()
    elif lock.acquire(False):
        threading.Thread(target=work,daemon=True).start()
def timer():
    while True:
        launch()
        time.sleep(hours*3600)
def data():
    out=dict(busy=lock.locked(),ready=bool(client and secret),today=str(today()),channels={},videos=[],daily=[],notion=bool(notion))
    with closing(db()) as c:
        c.execute('BEGIN')
        out['warnings']=[x[0] for x in c.execute('SELECT msg FROM status WHERE length(msg)>0')] if notion else []
        for k,info,last,err in c.execute('SELECT k,info,last,error FROM channel'):
            out['channels'][k]=dict(stats=json.loads(info or '{}'),last=last,error=err)
        for k,v,info,issue,backup,period,imp,ctr in c.execute('SELECT k,video.id,info,issue,backup,period,impressions,ctr FROM video LEFT JOIN asset USING(id) LEFT JOIN studio USING(id)'):
            x=json.loads(info)
            deltas=[]
            for days in [1,7,28]:
                target=out['channels'][k]['last']-days*86400
                base=c.execute('SELECT v FROM snap WHERE k=? AND id=? AND t BETWEEN ? AND ? ORDER BY t DESC LIMIT 1',(k,v,target-14400,target)).fetchone()
                deltas.append(x['views']-base[0] if base else None)
            out['videos'].append(dict(x,k=k,id=v,issue=issue if notion else None,backup=backup if notion else None,period=period,imp=imp,ctr=ctr,delta=deltas))
        out['daily']=[[k,v,d,t,*json.loads(m)] for k,v,d,t,m in c.execute('SELECT * FROM daily ORDER BY d')]
    return out
def upload(content,period):
    if not re.fullmatch(r'\d{4}-\d\d-\d\d/\d{4}-\d\d-\d\d',period): raise ValueError()
    lo,hi=map(datetime.fromisoformat,period.split('/'))
    if lo>hi: raise ValueError()
    rows={}
    with closing(db()) as c,c:
        ids={r[0] for r in c.execute('SELECT id FROM video')}
        for r in csv.DictReader(io.StringIO(content.lstrip('\ufeff'))):
            def field(*keys): return next(r[x] for x in keys if x in r).strip()
            v=field('Content','Video ID','Video','内容','视频 ID')
            if v not in ids: continue
            n=int(field('Impressions','展示次数').replace(',',''))
            rate=float(field('Impressions click-through rate (%)','展示次数点击率 (%)','展示次数点击率','展示点击率 (%)','展示次数点击率（%）').rstrip('%'))
            if v in rows or not 0<=rate<=100 or not 0<=n<2**63: raise ValueError()
            rows[v]=(v,period,n,rate)
        if not rows: raise ValueError()
        c.executemany('INSERT OR REPLACE INTO studio VALUES(?,?,?,?)',rows.values())
    return len(rows)
def sign(s):
    return hmac.digest(key,s.encode(),'sha256').hex()
def login(password):
    now=time.time()
    with gate:
        tries[:]=[t for t in tries if t>now-300]
        if len(tries)>=8: return None
        tries.append(now)
        salt,want=env('PASSWORD_HASH').split(':')
        got=hashlib.scrypt(password.encode(),salt=salt.encode(),n=32768,r=8,p=3,maxmem=128<<20).hex()
        if not hmac.compare_digest(got,want): return None
        tries.clear()
        sid=secrets.token_hex(32)
        sessions.clear()
        sessions[sid]=now+43200
        return sid+'.'+sign(sid)
def session(header):
    try:
        sid,sig=SimpleCookie(header)['__Host-yt'].value.split('.')
        if sessions.get(sid,0)>time.time() and hmac.compare_digest(sign(sid),sig): return sid
    except Exception: pass
    return None
LOGIN_STYLE="""html{color-scheme:light dark}body{margin:0;display:grid;place-content:center;min-height:100vh;font:15px system-ui;background:light-dark(#eef3fa,#101419)}main{border:1px solid #72819755;padding:36px;border-radius:20px;background:light-dark(white,#191f27)}small{letter-spacing:3px;color:light-dark(#285ade,#87aaff)}form{display:grid;gap:14px}input,button{padding:13px;border:1px solid #8793ac77;border-radius:9px;font-size:16px}button{background:#285ade;color:white;cursor:pointer}"""
stylehash=base64.b64encode(hashlib.sha256(LOGIN_STYLE.encode()).digest()).decode()
class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(45)
    def log_message(self,*args): pass
    def end_headers(self):
        for k,v in {'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow','Referrer-Policy':'no-referrer',
            'X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; style-src 'self' 'sha256-"+stylehash+"'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self' https://accounts.google.com"}.items():
            self.send_header(k,v)
        super().end_headers()
    def send(self,code,body='',mime='text/plain',location=None,cookie=None):
        if isinstance(body,dict): body=json.dumps(body); mime='application/json'
        b=body.encode()
        self.send_response(code)
        if location: self.send_header('Location',location)
        if cookie is not None: self.send_header('Set-Cookie','__Host-yt='+cookie+'; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age='+('43200' if cookie else '0'))
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        try: self.route()
        except Exception: self.send(400,'请求失败，请检查输入后重试')
    do_POST=do_GET
    def route(self):
        u=urlsplit(self.path)
        p=u.path
        post=self.command=='POST'
        sid=session(self.headers.get('Cookie',''))
        if p!='/login' and not sid:
            if p.startswith('/api'): return self.send(401,{'error':'请登录'})
            return self.send(303,location='/login')
        if post:
            if self.headers.get('Origin')!=origin: return self.send(403)
            n=int(self.headers.get('Content-Length',0))
            if not 0<=n<=(2000000 if p=='/api/csv' else 8192): return self.send(413)
            body=self.rfile.read(n).decode()
        params=parse_qs(body if post and p!='/api/csv' else u.query,max_num_fields=12)
        def arg(k): return params.get(k,[''])[0]
        if p=='/login':
            if post:
                cookie=login(arg('password'))
                if cookie: return self.send(303,location='/',cookie=cookie)
            return self.send(401 if post else 200,'''<!doctype html><html lang=zh><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>私人登录</title><style>'''+LOGIN_STYLE+'''</style><main><small>JUNBAO / YOUTUBE</small><h1>频道运营台</h1><form method=post><input type=password required name=password autocomplete=current-password placeholder="访问密码"><button>登录</button></form></main>'''+('登录失败或尝试过多，请稍后重试' if post else ''),'text/html')
        if post:
            if p=='/logout':
                sessions.pop(sid,None)
                return self.send(303,location='/login',cookie='')
            if p=='/api/sync':
                launch()
                return self.send(202,{'busy':lock.locked()})
            if p=='/api/csv':
                return self.send(200,{'count':upload(body,arg('period'))})
            if p=='/oauth' and client and secret and arg('k') in names:
                k=arg('k')
                state=secrets.token_urlsafe(32)
                states.clear()
                states[state]=(sid,k,time.time()+600)
                scopes=['youtube.readonly','yt-analytics.readonly']
                if k in paid: scopes.append('yt-analytics-monetary.readonly')
                query=urlencode(dict(client_id=client,redirect_uri=callback,response_type='code',access_type='offline',prompt='select_account consent',state=state,scope=' '.join('https://www.googleapis.com/auth/'+s for s in scopes)))
                return self.send(303,location='https://accounts.google.com/o/oauth2/v2/auth?'+query)
        elif p=='/oauth/callback':
            pair=states.pop(arg('state'),None)
            if not pair or pair[0]!=sid or pair[2]<time.time(): return self.send(403)
            try: bind(pair[1],arg('code'))
            except Exception: return self.send(303,location='/?auth=failed')
            launch(after_bind=True)
            return self.send(303,location='/')
        elif p=='/api/data': return self.send(200,data())
        elif p in ['/','/ui.js','/style.css']:
            path,mime={'/':('index.html','text/html'),'/ui.js':('ui.js','application/javascript'),'/style.css':('style.css','text/css')}[p]
            return self.send(200,Path(path).read_text(),mime)
        self.send(404)
if __name__=='__main__':
    local='--local' in sys.argv
    if not re.fullmatch(r'https://[\w.-]+(:\d+)?',origin) or len(key)<32 or not env('PASSWORD_HASH') or not 2<=hours<=4: sys.exit('Check runtime.env')
    today()
    init()
    http=ThreadingHTTPServer(('127.0.0.1',8443) if local else ('0.0.0.0',8080),Handler)
    if local:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain('data/dev.pem','data/dev.key')
        http.socket=ctx.wrap_socket(http.socket,server_side=True)
    threading.Thread(target=timer,daemon=True).start()
    http.serve_forever()
