"""RC2 regressions: synthetic examples, no access to the user's real library."""
import contextlib, csv, json, sqlite3, tempfile, threading, unittest, zipfile
from pathlib import Path
from engine import Engine, Stop, Blocked, REVIEW_VERSION, ERROR_REVIEW_VERSION, prepare_worker, analyze_one
from migration import diagnostic_export, read_diagnostic
from test_engine import book

class BadPlanOnce(Engine):
    def choose(self,analysis_only=False):
        stat=super().choose(analysis_only)
        if not analysis_only:
            self.db.execute("UPDATE plan SET size=size+1 WHERE uid IN (SELECT uid FROM books WHERE member='1.fb2')")
            self.db.commit()
        return stat

class RC2(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'dst';self.state=self.root/'state'
    def tearDown(self):self.tmp.cleanup()
    def engine(self,cls=Engine,**kw):return cls(self.src,self.dst,self.state,workers=1,limit=100_000_000,reserve=0,russian_only=True,**kw)
    def archive(self,items):
        with zipfile.ZipFile(self.src/'a.zip','w') as z:
            for k,v in items.items():z.writestr(k,v)
    def summary(self):return json.loads((self.state/'run_summary.json').read_text(encoding='utf-8'))
    def test_error_version_only(self):
        self.archive({'1.fb2':book(),'bad.fb2':b'broken'})
        self.engine().run('analyze')
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d,d:
            d.execute('UPDATE reviewed SET version=?',(REVIEW_VERSION,))
        e=self.engine();e.run('analyze');self.assertEqual(e.new_done,1)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d:
            versions=dict(d.execute('SELECT b.status,v.version FROM books b JOIN reviewed v ON v.uid=b.uid'))
        self.assertEqual(versions,{'keep':REVIEW_VERSION,'error':ERROR_REVIEW_VERSION})
        e=self.engine();e.run('analyze');self.assertEqual(e.new_done,0)
        self.assertEqual(self.summary()['run']['status'],'completed_with_issues')
    def test_deferred_and_resumed(self):
        self.archive({'1.fb2':book(title='Первая'),'2.fb2':book(title='Вторая')})
        result=self.engine(BadPlanOnce).run();self.assertEqual(result['verification']['pending'],1)
        s=self.summary();self.assertEqual(s['deferred_count'],1);self.assertEqual(s['run']['status'],'completed_with_issues')
        paths={p:p.read_bytes() for p in self.dst.rglob('*.fb2')};self.assertEqual(len(paths),1)
        self.assertEqual(self.engine().run('update')['verification']['issues'],0)
        self.assertEqual(len(list(self.dst.rglob('*.fb2'))),2)
        for p,raw in paths.items():self.assertEqual(p.read_bytes(),raw)
        self.assertEqual(self.summary()['deferred_count'],0)
    def test_checksum_is_not_local(self):
        raw=book();r=analyze_one(raw,{})
        x=prepare_worker(raw,r['meta'],'0'*64,0,len(raw));self.assertIn('error',x);self.assertFalse(x['local_retry'])
        x=prepare_worker(raw,r['meta'],r['rawsha'],0,len(raw)+1);self.assertTrue(x['local_retry'])
        x=prepare_worker(raw,r['meta'],r['rawsha'],0,1,6,len(raw));self.assertTrue(x['local_retry'])
    def test_compact_and_stale(self):
        self.archive({'1.fb2':book()});self.engine().run()
        first=self.summary();self.assertEqual(first['current_plan']['run_id'],first['run']['id']);self.assertEqual(first['current_verification']['issues'],0)
        stop=threading.Event();stop.set()
        with self.assertRaises(Stop):self.engine(stop=stop).run('analyze')
        s=self.summary();self.assertEqual(s['run']['status'],'stopped');self.assertNotEqual(first['run']['id'],s['run']['id']);self.assertIsNone(s['current_plan']);self.assertIsNone(s['current_verification']);self.assertTrue(s['older_plan_available']);self.assertTrue(s['older_verification_available'])
        out=diagnostic_export(self.state,self.root/'compact.zip','compact')
        with zipfile.ZipFile(out) as z:self.assertEqual(set(z.namelist()),{'run_summary.json','diagnostic_manifest.json'})
        self.assertEqual(read_diagnostic(out)['run_summary.json'],s)
    def test_alternative_metadata_and_disk(self):
        self.archive({'1.fb2':book(translator='Иванов'),'2.fb2':b'broken'})
        self.engine().run()
        # Simulate usable metadata on a rejected book (normally obtained from INPX).
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d,d:
            m=json.loads(d.execute("SELECT meta FROM books WHERE member='1.fb2'").fetchone()[0]);m['translators']=['Петров'];d.execute("UPDATE books SET meta=? WHERE member='2.fb2'",(json.dumps(m),))
        self.engine().run('verify')
        with (self.state/'error_candidates.csv').open(encoding='utf-8-sig',newline='') as f:row=list(csv.reader(f,delimiter=';'))[1]
        detail=json.loads(row[-1])[0];self.assertTrue(detail['registered']);self.assertTrue(detail['verified_this_run']);self.assertEqual(detail['evidence']['translators'],'different')
        p=next(self.dst.rglob('*.fb2'));p.write_bytes(b'changed');self.engine().run('verify')
        with (self.state/'error_candidates.csv').open(encoding='utf-8-sig',newline='') as f:detail=json.loads(list(csv.reader(f,delimiter=';'))[1][-1])[0]
        self.assertFalse(detail['verified_this_run'])
