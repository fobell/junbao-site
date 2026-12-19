import unittest, tempfile, os, json, threading, hashlib, secrets, http.client
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import server as s

class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s.file=Path(tmp.name)/'test.sqlite'
        s.init()
        s.origin='https://localhost'
        s.key=secrets.token_bytes(48)
        s.tries.clear()
        s.sessions.clear()
        s.states.clear()
        self.k=s.names[0]
    def test_sync_interval(self):
        with patch.dict(os.environ):
            os.environ.pop('SYNC_HOURS',None)
            self.assertEqual(s.sync_interval(),24)
            for value in ['2','3','4','24']:
                os.environ['SYNC_HOURS']=value
                self.assertEqual(s.sync_interval(),int(value))
            for value in ['0','1','-1','25','3.5','']:
                os.environ['SYNC_HOURS']=value
                with self.assertRaises(SystemExit): s.sync_interval()
    def test_daily_timer(self):
        with patch.object(s,'hours',24),patch.object(s,'launch') as launch, \
             patch.object(s.time,'sleep',side_effect=[None,StopIteration()]) as sleep:
            with self.assertRaises(StopIteration): s.timer()
            self.assertEqual(launch.call_count,2)
            self.assertEqual([call.args for call in sleep.call_args_list],[(86400,),(86400,)])
    def test_daily_snapshot_timing(self):
        now=4_000_000
        with closing(s.db()) as c,c:
            c.execute('INSERT INTO channel(k,id,last) VALUES(?,?,?)',(self.k,s.fixed,now))
            c.execute('INSERT INTO video VALUES(?,?,?)',(self.k,'clip',json.dumps(dict(views=500))))
            for days,offset,count in [(1,-3600,200),(1,30,300),(7,901,100),(28,-300,50)]:
                c.execute('INSERT INTO snap VALUES(?,?,?,?)',(self.k,'clip',now-days*86400+offset,count))
        with patch.object(s,'hours',24):
            self.assertEqual(s.data()['videos'][0]['delta'],[200,None,450])
        with patch.object(s,'hours',3):
            self.assertEqual(s.data()['videos'][0]['delta'],[300,None,450])
    def test_guard(self):
        http=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        def call(path,cookie='',body=None,origin=s.origin):
            con=http_module.HTTPConnection(*http.server_address)
            con.request('GET' if body is None else 'POST',path,body,{'Cookie':cookie,'Origin':origin})
            r=con.getresponse()
            r.payload=r.read().decode()
            con.close()
            self.assertEqual(r.getheader('X-Robots-Tag'),'noindex, nofollow')
            return r
        import http.client as http_module
        for p in ['/api/data','/api/sync','/api/csv','/api/earn','/api/unknown']: self.assertEqual(call(p).status,401)
        self.assertEqual(call('/api/earn',body='').status,401)
        for p in ['/','/ui.js','/style.css','/oauth','/oauth/callback','/privacy/','/about/../','/terms/api/data']:
            self.assertEqual(call(p).status,303)
        for p in ['/about','/privacy','/terms']:
            res=call(p+'?q=never-reflect-me')
            self.assertEqual(res.status,200)
            self.assertIn('Junbao Channel Dashboard',res.payload)
            self.assertIn('href="/privacy"',res.payload)
            self.assertEqual(res.getheader('Cache-Control'),'no-store')
            self.assertIsNone(res.getheader('Set-Cookie'))
            self.assertIn(s.public_stylehash,res.getheader('Content-Security-Policy'))
            self.assertEqual(res.getheader('Referrer-Policy'),'no-referrer')
            for secret in [*s.names,s.fixed,'never-reflect-me','<script','<form','/api/data','/oauth']:
                self.assertNotIn(secret,res.payload)
            self.assertEqual(call(p,body='').status,303)
        self.assertEqual(call('/oauth',body='k='+self.k).status,303)
        pw=secrets.token_hex(24)
        with patch.dict(os.environ,{'PASSWORD_HASH':'s:'+hashlib.scrypt(pw.encode(),salt=b's',n=32768,r=8,p=3,maxmem=128<<20).hex()}):
            self.assertEqual(call('/login',body='password=bad').status,401)
            cookie=call('/login',body='password='+pw).getheader('Set-Cookie')
        for part in ['HttpOnly','Secure','SameSite=Lax']: self.assertIn(part,cookie)
        cookie=cookie.split(';')[0]
        self.assertEqual(call('/api/data',cookie).status,200)
        self.assertEqual(call('/api/data',cookie+'x').status,401)
        self.assertEqual(call('/api/sync',cookie,'','https://other.example').status,403)
        with closing(s.db()) as c,c:
            c.execute('INSERT INTO channel(k,id) VALUES(?,?)',(self.k,s.fixed))
        body=f'k={self.k}&channelId={s.fixed}&asOf=2025-01-02&hours=123'
        self.assertEqual(call('/api/earn',cookie).status,404)
        self.assertEqual(call('/api/earn',cookie,body,'https://other.example').status,403)
        self.assertEqual(call('/api/earn',cookie,body.replace('123','-1')).status,400)
        self.assertIsNone(s.data()['channels'][self.k]['earn'])
        self.assertEqual(call('/api/earn',cookie,body).status,200)
        self.assertEqual(call('/api/earn',cookie,body.replace('01-02','01-01')).status,409)
        self.assertEqual(json.loads(call('/api/data',cookie).payload)['channels'][self.k]['earn'],
                         {'hours':123,'asOf':'2025-01-02'})
        self.assertEqual(call('/oauth/callback?state=bad',cookie).status,403)
        self.assertEqual(call('/logout',cookie,'','null').status,403)
        self.assertEqual(call('/login').getheader('Referrer-Policy'),'same-origin')
        with patch.object(s,'client','test'),patch.object(s,'secret','test'):
            for k in s.names:
                self.assertEqual(call('/oauth',cookie,'k='+k).status,303)
            self.assertEqual({v[1] for v in s.states.values()},set(s.names))
            nonce=next(iter(s.states))
            with patch.object(s,'bind',side_effect=ValueError()):
                self.assertEqual(call('/oauth/callback?state='+nonce,cookie).status,303)
                self.assertEqual(call('/oauth/callback?state='+nonce,cookie).status,403)
        call('/logout',cookie,'')
        self.assertEqual(call('/api/data',cookie).status,401)
        self.assertEqual(call('/api/earn',cookie,body).status,401)
    def test_studio_earn_isolation(self):
        a,b=s.names
        with closing(s.db()) as c,c:
            c.executemany('INSERT INTO channel(k,id) VALUES(?,?)',[(a,'one'),(b,'two')])
        day='2025-02-01'
        self.assertFalse(s.save_earn(a,'two',day,'12'))
        self.assertTrue(s.save_earn(a,'one',day,'123'))
        self.assertIsNone(s.data()['channels'][b]['earn'])
        self.assertTrue(s.save_earn(b,'two',day,'0'))
        for value in ('','-1','12.5','nan','1e4','1,000','1234567890123'):
            with self.assertRaises(ValueError): s.save_earn(a,'one',day,value)
        for invalid in ('','2025-02-30','20250201','2025-01-01T00:00:00','9999-01-01'):
            with self.assertRaises(ValueError): s.save_earn(a,'one',invalid,'500')
        self.assertTrue(s.save_earn(a,'one',day,'124'))
        self.assertTrue(s.save_earn(a,'one','2025-02-02','100'))
        self.assertFalse(s.save_earn(a,'one',day,'200'))
        s.init()
        ch=s.data()['channels']
        self.assertEqual(ch[a]['earn'],{'asOf':'2025-02-02','hours':100})
        self.assertEqual(ch[b]['earn'],{'asOf':day,'hours':0})
        with closing(s.db()) as c,c:
            c.execute('UPDATE channel SET id=? WHERE k=?',('replacement',a))
        self.assertIsNone(s.data()['channels'][a]['earn'])
    def test_wrong_account(self):
        with patch.object(s,'token',return_value={'access_token':'mock','refresh_token':'test','scope':' '.join(s.scopes_for(self.k))}),patch.object(s,'google',return_value={'items':[{'id':'wrong'}]}):
            with self.assertRaises(ValueError): s.bind(self.k,'code')
        self.assertFalse(s.data()['channels'])
    def test_sync(self):
        def api(a,path,**kw):
            info={'id':s.fixed,'snippet':{'publishedAt':'2025-01-01T00:00:00Z','channelId':s.fixed,'title':'A'},'statistics':{'viewCount':'234'},'contentDetails':{'relatedPlaylists':{'uploads':'PL'},'duration':'PT6M'}}
            if path=='reports':
                prefix={None:[],'video':['abc'],'day':['2025-01-02'],'creatorContentType':['videoOnDemand'],
                        'day,creatorContentType':['2025-01-02','videoOnDemand']}[kw.get('dimensions')]
                return {'rows':[prefix+[234,100,26,8,3,1]]}
            if path=='playlistItems':return {'items':[{'contentDetails':{'videoId':'abc'}}]}
            if path=='videos':info.update(id='abc',status={'privacyStatus':'public'})
            return {'items':[info]}
        with closing(s.db()) as c,c:
            c.execute('INSERT INTO channel(k,id,token) VALUES(?,?,?)',(self.k,s.fixed,'sensitive-marker'))
            c.execute('INSERT INTO snap VALUES(?,?,?,?)',(self.k,'abc',1000000-86400,200))
        self.assertTrue(s.save_earn(self.k,s.fixed,'2025-01-01','71'))
        with patch.object(s,'token',return_value={'access_token':'x'}),patch.object(s,'google',side_effect=api),patch.object(s.time,'time',return_value=1000000):
            s.sync(self.k,s.fixed,'sensitive-marker',None)
        out=s.data()
        self.assertEqual(out['channels'][self.k]['earn'],{'asOf':'2025-01-01','hours':71})
        self.assertEqual(out['videos'][0]['delta'],[34,None,None])
        self.assertEqual(len(out['daily']),2)
        self.assertEqual(out['daily'][0][3],'VIDEO_ON_DEMAND')
        p=out['rollup'][self.k]['periods']['28']
        self.assertEqual((p['start'],p['end']),('2024-12-06','2025-01-02'))
        self.assertEqual(p['videos']['abc'],p['types']['VIDEO_ON_DEMAND'])
        self.assertNotIn('sensitive-marker',json.dumps(out))
        csv='Content,Impressions,Impressions click-through rate (%)\nabc,200,2.3'
        period='2025-01-01/2025-01-02'
        self.assertEqual(s.upload(csv,period),1)
        with self.assertRaises(ValueError): s.upload(csv+'\nabc,10,200',period)
        self.assertEqual(s.data()['videos'][0]['ctr'],2.3)
    def test_overlapping_uploads(self):
        a,b,wrong='a'*11,'b'*11,'x'*11
        def api(access,path,**q):
            if path=='channels':
                return {'items':[dict(id=s.fixed,statistics={'videoCount':'2'},snippet={'publishedAt':'2025-01-01T00:00:00Z'},
                                      contentDetails={'relatedPlaylists':{'uploads':'pl'}})]}
            if path=='playlistItems':
                page={'items':[{'contentDetails':{'videoId':a}}]}
                if not q['pageToken']: page['nextPageToken']='two'
                return page
            if path=='reports':
                if q.get('dimensions')=='video' and 'filters' not in q: return {'rows':[[b,9],[wrong,8]]}
                return {}
            self.assertEqual(q['id'].split(','),[a,b,wrong])
            return {'items':[dict(id=v,snippet=dict(channelId='other' if v==wrong else s.fixed,
                    title=v,publishedAt='2025-01-02T00:00:00Z'),status={'privacyStatus':'public'},
                    statistics={},contentDetails={'duration':'PT1M'}) for v in (a,b,wrong)]}
        with closing(s.db()) as c,c:
            c.execute('INSERT INTO channel(k,id,token) VALUES(?,?,?)',(self.k,s.fixed,'test'))
        with patch.object(s,'token',return_value={'access_token':'mock'}),patch.object(s,'google',side_effect=api):
            s.sync(self.k,s.fixed,'test',None)
        self.assertEqual({v['id'] for v in s.data()['videos']},{a,b})
        self.assertEqual(s.data()['channels'][self.k]['error'],'')

    def test_report_batches(self):
        def api(access,path,**q):
            if 'filters' in q:
                ids=q['filters'].split('==')[1].split(',')
                self.assertLessEqual(len(ids),200)
                return {'rows':[[v,8,1,7,12,0,0] for v in ids]}
            if q.get('dimensions'): return {'rows':[['shorts',8,1,7,12,0,0]]}
            return {'rows':[[8,1,7,12,0,0]]}
        with patch.object(s,'google',side_effect=api):
            p=s.period_reports('x','2025-02-02',{'2025-02-28':[]},{str(i):{} for i in range(201)})
        self.assertEqual(set(p),{'7','28','90','0'})
        self.assertEqual(p['7']['start'],'2025-02-22')
        self.assertEqual(len(p['0']['videos']),201)
        self.assertEqual(p['90']['types']['SHORTS'],p['90']['total'])
        self.assertEqual(s.kind('VIDEO_ON_DEMAND'),'VIDEO_ON_DEMAND')
        self.assertEqual(s.kind('liveStream'),'liveStream')
    def test_paging(self):
        with patch.object(s,'google',side_effect=[{'rows':[[]]*200},{'rows':[[]]}]) as g:
            self.assertEqual(len(s.reports('a','v','2025','2026')),201)
            self.assertEqual(g.call_args.kwargs['startIndex'],201)
    def test_bind_isolation(self):
        def authorize(k,cid,refresh,handle=None,scope=None):
            tok={'access_token':'mock','refresh_token':refresh,'scope':' '.join(s.scopes_for(k)) if scope is None else scope}
            def api(a,path,**kw):
                return {'items':[{'id':handle if 'forHandle' in kw else cid}]}
            with patch.object(s,'token',return_value=tok),patch.object(s,'google',side_effect=api):
                s.bind(k,'code')
        a,b=s.names
        authorize(a,s.fixed,'first')
        authorize(b,'other','second','other')
        with self.assertRaises(ValueError): authorize(b,s.fixed,'third','other')
        with self.assertRaises(ValueError): authorize(b,'new','third','new')
        with self.assertRaises(ValueError): authorize(a,s.fixed,'second')
        with self.assertRaises(ValueError): authorize(a,s.fixed,'third',scope=s.scopes_for(a)[0])
        with self.assertRaises(ValueError): authorize(a,s.fixed,'third',scope=' '.join(s.scopes_for(a)+['extra']))
        with self.assertRaises(ValueError): authorize(a,s.fixed,'')
        with closing(s.db()) as c:
            self.assertEqual(dict(c.execute('SELECT k,token FROM channel')),{a:'first',b:'second'})
        self.assertNotIn('monetary',' '.join(s.scopes_for(a)))
    def test_expiring_grant(self):
        tok=dict(access_token='mock',refresh_token='private-marker',scope=' '.join(s.scopes_for(self.k)))
        with patch.object(s,'token',return_value=tok),patch.object(s,'google',return_value={'items':[{'id':s.fixed}]}):
            tok['refresh_token_expires_in']=604800
            s.bind(self.k,'code')
            self.assertIn('授权限时',s.data()['warnings'][0])
            tok.pop('refresh_token_expires_in')
            s.bind(self.k,'code')
            self.assertFalse(s.data()['warnings'])
            self.assertNotIn('private-marker',json.dumps(s.data()))
    def test_transient_reads(self):
        def error(status):
            return s.HTTPError('https://example.invalid',status,'test',{},s.io.BytesIO())
        with patch.object(s.time,'sleep') as pause,patch.object(s,'request',side_effect=[error(500),TimeoutError(),{'rows':[]}]) as req:
            self.assertEqual(s.google('mock','reports'),{'rows':[]})
            self.assertEqual(req.call_count,3)
            self.assertEqual([x.args[0] for x in pause.call_args_list],[1,3])
        for status,attempts in [(503,3),(401,1),(403,1),(429,1)]:
            with patch.object(s.time,'sleep'),patch.object(s,'request',side_effect=[error(status) for _ in range(3)]) as req:
                with self.assertRaises(s.HTTPError) as ctx: s.google('mock','videos')
                self.assertEqual(req.call_count,attempts)
                ctx.exception.close()
        with patch.object(s,'request',side_effect=error(500)) as req:
            with self.assertRaises(s.HTTPError) as ctx: s.token(code='mock')
            ctx.exception.close()
            self.assertEqual(req.call_count,1)

    def test_quota(self):
        body=s.io.BytesIO(b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}')
        ex=s.HTTPError('https://example.invalid',403,'test',{},body)
        with closing(s.db()) as c,c:
            c.executemany('INSERT INTO channel(k,id,token) VALUES(?,?,?)',[(k,k,k) for k in s.names])
        with patch.object(s,'sync',side_effect=ex) as sync:
            for _ in range(2):
                s.lock.acquire()
                s.work()
            self.assertEqual(sync.call_count,1)
        self.assertGreater(s.data()['retryAt'],s.time.time())
        self.assertIn('配额',s.data()['channels'][self.k]['error'])
    def test_notion_read_only(self):
        def text(v): return {'type':'rich_text','rich_text':[{'plain_text':v}]}
        response={'results':[{'properties':{'Video ID':text('abcdefghijk'),'期号':text('V12'),
            '冷备与清理状态':{'type':'select','select':{'name':'已冷备+本地已清'}},
            '本地已彻底删除':{'type':'checkbox','checkbox':True}}}]}
        with patch.object(s,'request',return_value=response) as req:
            s.assets()
            self.assertEqual(req.call_args.args[0],'https://api.notion.com/v1/data_sources/43ba26a6-e1a4-81da-8f32-000b66ba59ad/query')
        with closing(s.db()) as c:
            self.assertEqual(c.execute('SELECT * FROM asset').fetchone(),('abcdefghijk','V12','已冷备+本地已清 · 本地已清'))
    def test_throttle(self):
        s.tries[:]=[s.time.time()]*8
        with patch.object(s.hashlib,'scrypt') as derive:
            self.assertIsNone(s.login('test'))
            derive.assert_not_called()
