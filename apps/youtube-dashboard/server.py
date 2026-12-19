import base64, os, sys, sqlite3, json, time, threading, secrets, hmac, hashlib, ssl, csv, io, re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from contextlib import closing
import public_pages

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

def sync_interval():
    value=env('SYNC_HOURS','24')
    if value not in ('2','3','4','24'):
        raise SystemExit('Check SYNC_HOURS')
    return int(value)

hours=sync_interval()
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
        CREATE TABLE IF NOT EXISTS rollup(k TEXT PRIMARY KEY,info TEXT);
        CREATE TABLE IF NOT EXISTS asset(id TEXT PRIMARY KEY,issue TEXT,backup TEXT);
        CREATE TABLE IF NOT EXISTS studio(id TEXT PRIMARY KEY,period TEXT,impressions INTEGER,ctr REAL);
        CREATE TABLE IF NOT EXISTS studio_earn(
            channel_id TEXT PRIMARY KEY, as_of TEXT NOT NULL,
            qualified_hours INTEGER NOT NULL CHECK(qualified_hours>=0));
        CREATE TABLE IF NOT EXISTS status(k TEXT PRIMARY KEY,msg TEXT);
        ''')
def request(url,data=None,headers=None):
    with urlopen(Request(url,data,headers or {}),timeout=35) as r:
        return json.load(r)
def token(**params):
    return request('https://oauth2.googleapis.com/token',urlencode(dict(client_id=client,client_secret=secret,**params)).encode())
def google(access,path,**query):
    base='https://youtubeanalytics.googleapis.com/v2/' if path=='reports' else 'https://www.googleapis.com/youtube/v3/'
    # Only retry transient failures on idempotent reads. Keep auth and quota
    # errors on the normal failure path and never replay the OAuth code.
    url=base+path+'?'+urlencode(query)
    for delay in (1,3,None):
        try:
            return request(url,headers={'Authorization':'Bearer '+access})
        except HTTPError as exc:
            if delay is None or exc.code not in (500,502,503,504): raise
            exc.close()
        except TimeoutError:
            if delay is None: raise
        time.sleep(delay)
def scopes_for(k):
    scopes=['youtube.readonly','yt-analytics.readonly']
    if k in paid: scopes.append('yt-analytics-monetary.readonly')
    return ['https://www.googleapis.com/auth/'+s for s in scopes]

def bind(k,code):
    if k not in names or not code: raise ValueError()
    result=token(code=code,redirect_uri=callback,grant_type='authorization_code')
    if not result.get('refresh_token') or set(scopes_for(k))!=set(result.get('scope','').split()):
        raise ValueError()
    # A missing refresh-token lifetime is not a guarantee of permanent access.
    now=int(time.time())
    ttl=result.get('refresh_token_expires_in')
    expires=now+int(ttl) if ttl is not None else None
    a=result['access_token']
    mine=google(a,'channels',part='id',mine='true')['items']
    matches=[{'id':fixed}] if k==names[0] else google(a,'channels',part='id',forHandle=k)['items']
    if len(matches)!=1: raise ValueError()
    expected=matches[0]['id']
    if len(mine)!=1 or mine[0]['id']!=expected or (k==names[1] and expected==fixed):
        raise ValueError()
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM channel WHERE k<>? AND (id=? OR token=?)',(k,expected,result['refresh_token'])).fetchone():
            raise ValueError()
        old=c.execute('SELECT id FROM channel WHERE k=?',(k,)).fetchone()
        if old and old[0]!=expected: raise ValueError()
        c.execute('INSERT INTO channel(k,id,token) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET token=excluded.token',(k,expected,result['refresh_token']))
        c.execute('INSERT OR REPLACE INTO status VALUES(?,?)',('grant:'+k,json.dumps(dict(issued=now,expires=expires))))
def reports(a,vid,start,end,money=False,dimensions='day,creatorContentType'):
    if start>end: return []
    q=dict(ids='channel==MINE',startDate=start,endDate=end,dimensions=dimensions,
           metrics='estimatedRevenue' if money else metrics,sort='day',maxResults=200,startIndex=1)
    if vid: q['filters']='video=='+vid
    rows=[]
    while True:
        batch=google(a,'reports',**q).get('rows',[])
        rows.extend(batch)
        if len(batch)<200: return rows
        q['startIndex']+=len(batch)

def kind(t):
    # The live endpoint returns camelCase, while the docs use upper snake case.
    return {'videoondemand':'VIDEO_ON_DEMAND','shorts':'SHORTS'}.get(t.replace('_','').lower(),t)

def period_reports(a,created,days,videos):
    # Summing daily or type breakdowns loses precision. Cache the same whole
    # period queries as Studio, never making API calls while browsing the UI.
    if not days: return {}
    end=max(days)
    ids=list(videos)
    periods={}
    for n in (7,28,90,0):
        start=str(datetime.fromisoformat(end).date()-timedelta(days=n-1)) if n else created
        def query(**params):
            return google(a,'reports',ids='channel==MINE',startDate=start,endDate=end,
                          metrics=metrics,**params).get('rows',[])
        total=query()
        if not total: continue
        types={kind(t):m for t,*m in query(dimensions='creatorContentType')}
        clips={}
        for i in range(0,len(ids),200):
            group=ids[i:i+200]
            for v,*m in query(dimensions='video',filters='video=='+','.join(group),sort='-views',maxResults=200):
                if v in videos: clips[v]=m
        periods[str(n)]=dict(start=start,end=end,total=total[0],types=types,videos=clips)
    return periods

def sync(k,cid,refresh,last):
    a=token(refresh_token=refresh,grant_type='refresh_token')['access_token']
    mine=google(a,'channels',part='snippet,statistics,contentDetails',mine='true')['items']
    if len(mine)!=1 or mine[0]['id']!=cid: raise ValueError()
    ch=mine[0]
    pl=ch['contentDetails']['relatedPlaylists']['uploads']
    end=str(today()-timedelta(days=1))
    created=str(datetime.fromisoformat(ch['snippet']['publishedAt'].replace('Z','+00:00')).astimezone(ZoneInfo('America/Los_Angeles')).date())
    with closing(db()) as c:
        known={r[0] for r in c.execute('SELECT id FROM video WHERE k=?',(k,))}
        old=c.execute('SELECT info FROM rollup WHERE k=?',(k,)).fetchone()
        days=json.loads(old[0])['days'] if old else {}
    ids=[]
    page=''
    while True:
        batch=google(a,'playlistItems',part='contentDetails',playlistId=pl,maxResults=50,pageToken=page)
        ids.extend(x['contentDetails']['videoId'] for x in batch['items'])
        page=batch.get('nextPageToken')
        if not page: break
    # Uploads pages can overlap even when snippet.position appears contiguous.
    # Recover missing IDs via the owner's reports, rechecking ownership and
    # visibility with videos.list below before including anything in the UI.
    if len(set(ids))<len(ids) or len(ids)<int(ch['statistics'].get('videoCount',0)):
        if created<=end:
            top=google(a,'reports',ids='channel==MINE',startDate=created,endDate=end,
                       dimensions='video',metrics='views',sort='-views',maxResults=200)
            ids.extend(row[0] for row in top.get('rows',[]) if re.fullmatch(r'[\w-]{11}',row[0]))
    ids=list(dict.fromkeys([*ids,*sorted(known)]))
    videos={}
    for i in range(0,len(ids),50):
        for x in google(a,'videos',part='snippet,status,statistics,contentDetails',id=','.join(ids[i:i+50]))['items']:
            if x['snippet']['channelId']!=cid: continue
            st=x['status']
            videos[x['id']]=dict(title=x['snippet']['title'],date=st.get('publishAt') or x['snippet']['publishedAt'],
                duration=x['contentDetails']['duration'],state='定时' if st.get('publishAt') else st['privacyStatus'],
                views=int(x['statistics'].get('viewCount',0)),likes=x['statistics'].get('likeCount'),comments=x['statistics'].get('commentCount'))
    now=int(time.time())
    cutoff=str(datetime.fromtimestamp(last,ZoneInfo('America/Los_Angeles')).date()-timedelta(days=10)) if last else ''
    start=max(created,cutoff) if days else created
    days.update({d:m for d,*m in reports(a,'',start,end,dimensions='day')})
    periods=period_reports(a,created,days,videos)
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
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM channel WHERE k=? AND id=? AND token=?',(k,cid,refresh)).fetchone():
            return
        c.execute('INSERT OR REPLACE INTO history VALUES(?,?,?)',(k,now,json.dumps(ch['statistics'])))
        c.execute('INSERT OR REPLACE INTO rollup VALUES(?,?)',(k,json.dumps(dict(days=days,periods=periods))))
        c.executemany('INSERT OR REPLACE INTO snap VALUES(?,?,?,?)',[(k,v,now,x['views']) for v,x in videos.items()])
        if warning:
            old={(v,d,t):json.loads(m)[-1] for v,d,t,m in c.execute('SELECT id,d,kind,stats FROM daily WHERE k=?',(k,))}
            updates=[(k,v,d,t,json.dumps(json.loads(m)[:-1]+[old.get((v,d,t))])) if json.loads(m)[-1] is None else (k,v,d,t,m) for k,v,d,t,m in updates]
        c.execute('DELETE FROM video WHERE k=?',(k,))
        c.executemany('INSERT INTO video VALUES(?,?,?)',[(k,v,json.dumps(x)) for v,x in videos.items()])
        c.executemany('INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?)',updates)
        if sum(v['state']=='public' for v in videos.values())<int(ch['statistics'].get('videoCount',0)):
            warning=(warning+' 公开视频明细少于频道统计，等待 YouTube 更新').strip()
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
def failure(c,exc):
    # Never log upstream bodies, URLs, authorization codes or credentials.
    msg='同步失败，请检查网络或授权'
    if not isinstance(exc,HTTPError): return msg
    reason=err=''
    try:
        err=json.loads(exc.read(16384)).get('error')
        if isinstance(err,dict): reason=err['errors'][0]['reason']
    except Exception: pass
    finally: exc.close()
    if err=='invalid_grant' or exc.code==401: return '授权已失效，请重新授权'
    if 500<=exc.code<600: return 'Google 服务暂时不可用，保留上次数据，请稍后重试 HTTP '+str(exc.code)
    if reason in ('quotaExceeded','dailyLimitExceeded','dailyLimitExceededUnreg'):
        next_day=today()+timedelta(days=1)
        until=datetime.combine(next_day,datetime.min.time(),ZoneInfo('America/Los_Angeles')).timestamp()
        msg='API 日配额已耗尽，太平洋时间次日恢复同步'
    elif exc.code==429 or reason in ('rateLimitExceeded','userRateLimitExceeded'):
        until=time.time()+900
        msg='API 请求过于频繁，暂停 15 分钟'
    else:
        return {400:'请检查授权或报表参数',403:'请检查 API 启用状态、权限和配额'}.get(exc.code,msg)+' HTTP '+str(exc.code)
    c.execute('INSERT OR REPLACE INTO status VALUES(?,?)',('youtube_retry',str(int(until))))
    return msg

def retry_at(c):
    row=c.execute("SELECT msg FROM status WHERE k='youtube_retry'").fetchone()
    return int(row[0]) if row and int(row[0])>time.time() else None

def work():
    try:
        with closing(db()) as c:
            for args in c.execute('SELECT k,id,token,last FROM channel').fetchall():
                if retry_at(c): break
                try: sync(*args)
                except Exception as e:
                    with c:
                        msg=failure(c,e)
                        c.execute('UPDATE channel SET error=? WHERE k=? AND token=?',(msg,args[0],args[2]))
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
    print(f'Scheduler started: interval={hours}h',flush=True)
    while True:
        try:
            with closing(db()) as c,c:
                c.execute("INSERT OR REPLACE INTO status VALUES('timer',?)",(str(int(time.time())),))
            launch()
        except Exception:
            print('Scheduler tick failed',flush=True)
        time.sleep(hours*3600)
def save_earn(k,cid,as_of,raw_hours):
    # Only a Studio Earn reading can advance this date. Rolling hours CAN fall.
    if (k not in names or not cid or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',as_of)
            or datetime.fromisoformat(as_of).date()>today() or not re.fullmatch(r'[0-9]{1,12}',raw_hours)):
        raise ValueError()
    with closing(db()) as c,c:
        result=c.execute('''
            INSERT INTO studio_earn(channel_id,as_of,qualified_hours)
            SELECT id,?,? FROM channel WHERE k=? AND id=?
            ON CONFLICT(channel_id) DO UPDATE SET
                as_of=excluded.as_of, qualified_hours=excluded.qualified_hours
            WHERE excluded.as_of>=studio_earn.as_of
        ''',(as_of,int(raw_hours),k,cid))
        return result.rowcount==1

def data():
    out=dict(busy=lock.locked(),ready=bool(client and secret),today=str(today()),channels={},videos=[],daily=[],notion=bool(notion))
    with closing(db()) as c:
        c.execute('BEGIN')
        out['warnings']=[x[0] for x in c.execute("SELECT msg FROM status WHERE k='notion' AND length(msg)>0")] if notion else []
        out['retryAt']=retry_at(c)
        for k,cid,info,last,err,as_of,qualified in c.execute('''
                SELECT k,id,info,last,error,as_of,qualified_hours FROM channel
                LEFT JOIN studio_earn ON channel_id=channel.id'''):
            earn=dict(asOf=as_of,hours=qualified) if as_of else None
            out['channels'][k]=dict(id=cid,stats=json.loads(info or '{}'),last=last,error=err,earn=earn)
            grant=c.execute('SELECT msg FROM status WHERE k=?',('grant:'+k,)).fetchone()
            expires=json.loads(grant[0]).get('expires') if grant else None
            if expires:
                day=datetime.fromtimestamp(expires,ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M')
                out['warnings'].append(f'@{k} 的 Google 授权限时至北京时间 {day}，请及时重新授权。')
        for k,v,info,issue,backup,period,imp,ctr in c.execute('SELECT k,video.id,info,issue,backup,period,impressions,ctr FROM video LEFT JOIN asset USING(id) LEFT JOIN studio USING(id)'):
            x=json.loads(info)
            deltas=[]
            for days in [1,7,28]:
                target=out['channels'][k]['last']-days*86400
                # Daily snapshots may land slightly after the target because
                # the two channels finish their API requests at different times.
                latest=target+(900 if hours==24 else 0)
                base=c.execute('''SELECT v FROM snap WHERE k=? AND id=? AND t BETWEEN ? AND ?
                                  ORDER BY abs(t-?),t LIMIT 1''',(k,v,target-14400,latest,target)).fetchone()
                deltas.append(x['views']-base[0] if base else None)
            out['videos'].append(dict(x,k=k,id=v,issue=issue if notion else None,backup=backup if notion else None,period=period,imp=imp,ctr=ctr,delta=deltas))
        out['daily']=[[k,v,d,kind(t),*json.loads(m)] for k,v,d,t,m in c.execute('SELECT * FROM daily ORDER BY d')]
        out['rollup']={k:json.loads(info) for k,info in c.execute('SELECT k,info FROM rollup')}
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
        states.clear()
        sessions[sid]=now+43200
        return sid+'.'+sign(sid)
def session(header):
    try:
        sid,sig=SimpleCookie(header)['__Host-yt'].value.split('.')
        if sessions.get(sid,0)>time.time() and hmac.compare_digest(sign(sid),sig): return sid
    except Exception: pass
    return None
LOGIN_STYLE="""html{color-scheme:light dark}body{margin:0;display:grid;place-items:center;min-height:100vh;min-height:100svh;font:15px system-ui;background:light-dark(#eef3fa,#101419)}main{box-sizing:border-box;width:min(360px,92vw);border:1px solid #72819755;padding:clamp(18px,6vw,36px);border-radius:20px;background:light-dark(white,#191f27)}small{letter-spacing:3px;color:light-dark(#285ade,#87aaff)}form{display:grid;gap:14px}input,button{min-width:0;padding:13px;border:1px solid #8793ac77;border-radius:9px;font-size:16px}button{background:#285ade;color:white;cursor:pointer}a{color:light-dark(#204fc7,#93b5ff)}p{line-height:1.65}"""
stylehash=base64.b64encode(hashlib.sha256(LOGIN_STYLE.encode()).digest()).decode()
public_stylehash=base64.b64encode(hashlib.sha256(public_pages.STYLE.encode()).digest()).decode()
class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(45)
    def log_message(self,*args): pass
    def end_headers(self):
        # Chromium strips the Origin from form POSTs under no-referrer.
        policy='same-origin' if self.path.split('?')[0] in ('/','/login') else 'no-referrer'
        css_hash=public_stylehash if self.path.split('?')[0] in public_pages.PAGES else stylehash
        for k,v in {'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow','Referrer-Policy':policy,
            'X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; style-src 'self' 'sha256-"+css_hash+"'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self' https://accounts.google.com"}.items():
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
        if self.command=='GET' and p in public_pages.PAGES:
            return self.send(200,public_pages.PAGES[p],'text/html')
        sid=session(self.headers.get('Cookie',''))
        if p!='/login' and not sid:
            if p.startswith('/api'): return self.send(401,{'error':'请登录'})
            return self.send(303,location='/login')
        if post:
            if self.headers.get_all('Origin')!=[origin]: return self.send(403)
            n=int(self.headers.get('Content-Length',0))
            if not 0<=n<=(2000000 if p=='/api/csv' else 8192): return self.send(413)
            body=self.rfile.read(n).decode()
        params=parse_qs(body if post and p!='/api/csv' else u.query,max_num_fields=12)
        def arg(k): return params.get(k,[''])[0]
        if p=='/login':
            if post:
                cookie=login(arg('password'))
                if cookie: return self.send(303,location='/',cookie=cookie)
            return self.send(401 if post else 200,'''<!doctype html><html lang=zh><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>私人登录</title><style>'''+LOGIN_STYLE+'''</style><main><small>JUNBAO / YOUTUBE</small><h1>频道运营台</h1><form method=post><input type=password required name=password autocomplete=current-password aria-label="访问密码" placeholder="访问密码"><button>登录</button></form><p>登录即表示同意<a href="/privacy">隐私政策</a>和<a href="/terms">使用条款</a>。</p><a href="/about">应用介绍</a>'''+('<p role="alert">登录失败或尝试过多，请稍后重试</p>' if post else '')+'</main>','text/html')
        if post:
            if p=='/logout':
                with gate:
                    sessions.pop(sid,None)
                    for nonce,pair in list(states.items()):
                        if pair[0]==sid: states.pop(nonce,None)
                return self.send(303,location='/login',cookie='')
            if p=='/api/sync':
                launch()
                return self.send(202,{'busy':lock.locked()})
            if p=='/api/earn':
                if not save_earn(arg('k'),arg('channelId'),arg('asOf'),arg('hours')):
                    return self.send(409,{'error':'频道不匹配或截止日早于现有记录，请刷新后核对。'})
                return self.send(200,{'saved':True})
            if p=='/api/csv':
                return self.send(200,{'count':upload(body,arg('period'))})
            if p=='/oauth' and client and secret and arg('k') in names:
                k=arg('k')
                state=secrets.token_urlsafe(32)
                with gate:
                    for nonce,(owner,channel,expires) in list(states.items()):
                        if expires<=time.time() or owner!=sid or channel==k: states.pop(nonce,None)
                    states[state]=(sid,k,time.time()+600)
                query=urlencode(dict(client_id=client,redirect_uri=callback,response_type='code',access_type='offline',prompt='select_account consent',state=state,scope=' '.join(scopes_for(k))))
                return self.send(303,location='https://accounts.google.com/o/oauth2/v2/auth?'+query)
        elif p=='/oauth/callback':
            with gate: pair=states.pop(arg('state'),None)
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
    if not re.fullmatch(r'https://[\w.-]+(:\d+)?',origin) or len(key)<32 or not env('PASSWORD_HASH'): sys.exit('Check runtime.env')
    today()
    init()
    http=ThreadingHTTPServer(('127.0.0.1',8443) if local else ('0.0.0.0',8080),Handler)
    if local:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain('data/dev.pem','data/dev.key')
        http.socket=ctx.wrap_socket(http.socket,server_side=True)
    threading.Thread(target=timer,daemon=True).start()
    http.serve_forever()
