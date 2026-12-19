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
        self.k=s.names[0]
    def test_guard(self):
        http=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        def call(path,cookie='',body=None,origin=s.origin):
            con=http_module.HTTPConnection(*http.server_address)
            con.request('GET' if body is None else 'POST',path,body,{'Cookie':cookie,'Origin':origin})
            r=con.getresponse()
            r.read()
            con.close()
            self.assertEqual(r.getheader('X-Robots-Tag'),'noindex, nofollow')
            return r
        import http.client as http_module
        for p in ['/api/data','/api/sync','/api/csv','/api/unknown']: self.assertEqual(call(p).status,401)
        for p in ['/','/ui.js','/oauth/callback']: self.assertEqual(call(p).status,303)
        pw=secrets.token_hex(24)
        with patch.dict(os.environ,{'PASSWORD_HASH':'s:'+hashlib.scrypt(pw.encode(),salt=b's',n=32768,r=8,p=3,maxmem=128<<20).hex()}):
            self.assertEqual(call('/login',body='password=bad').status,401)
            cookie=call('/login',body='password='+pw).getheader('Set-Cookie')
        for part in ['HttpOnly','Secure','SameSite=Lax']: self.assertIn(part,cookie)
        cookie=cookie.split(';')[0]
        self.assertEqual(call('/api/data',cookie).status,200)
        self.assertEqual(call('/api/data',cookie+'x').status,401)
        self.assertEqual(call('/api/sync',cookie,'','https://other.example').status,403)
        self.assertEqual(call('/oauth/callback?state=bad',cookie).status,403)
        call('/logout',cookie,'')
        self.assertEqual(call('/api/data',cookie).status,401)
    def test_wrong_account(self):
        with patch.object(s,'token',return_value={'access_token':'mock'}),patch.object(s,'google',return_value={'items':[{'id':'wrong'}]}):
            with self.assertRaises(ValueError): s.bind(self.k,'code')
        self.assertFalse(s.data()['channels'])
    def test_sync(self):
        def api(a,path,**kw):
            info={'id':s.fixed,'snippet':{'publishedAt':'2025-01-01T00:00:00Z','channelId':s.fixed,'title':'A'},'statistics':{'viewCount':'234'},'contentDetails':{'relatedPlaylists':{'uploads':'PL'},'duration':'PT6M'}}
            if path=='reports':return {'rows':[['2025-01-02','VIDEO_ON_DEMAND',234,100,26,8,3,1]]}
            if path=='playlistItems':return {'items':[{'contentDetails':{'videoId':'abc'}}]}
            if path=='videos':info.update(id='abc',status={'privacyStatus':'public'})
            return {'items':[info]}
        with closing(s.db()) as c,c:
            c.execute('INSERT INTO channel(k,id,token) VALUES(?,?,?)',(self.k,s.fixed,'sensitive-marker'))
            c.execute('INSERT INTO snap VALUES(?,?,?,?)',(self.k,'abc',1000000-86400,200))
        with patch.object(s,'token',return_value={'access_token':'x'}),patch.object(s,'google',side_effect=api),patch.object(s.time,'time',return_value=1000000):
            s.sync(self.k,s.fixed,'mock',None)
        out=s.data()
        self.assertEqual(out['videos'][0]['delta'],[34,None,None])
        self.assertEqual(len(out['daily']),2)
        self.assertNotIn('sensitive-marker',json.dumps(out))
        csv='Content,Impressions,Impressions click-through rate (%)\nabc,200,2.3'
        period='2025-01-01/2025-01-02'
        self.assertEqual(s.upload(csv,period),1)
        with self.assertRaises(ValueError): s.upload(csv+'\nabc,10,200',period)
        self.assertEqual(s.data()['videos'][0]['ctr'],2.3)
    def test_paging(self):
        with patch.object(s,'google',side_effect=[{'rows':[[]]*200},{'rows':[[]]}]) as g:
            self.assertEqual(len(s.reports('a','v','2025','2026')),201)
            self.assertEqual(g.call_args.kwargs['startIndex'],201)
