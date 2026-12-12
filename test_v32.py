import contextlib
import json, tempfile, time, unittest, sqlite3, zipfile, threading
from pathlib import Path
from test_engine import book
from engine import Engine, Stop, Blocked, VERSION
from dashboard import Progress

class V32Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'out';self.state=self.root/'state'
    def tearDown(self):self.tmp.cleanup()
    def engine(self,**kwargs):return Engine(self.src,self.dst,self.state,limit=100_000_000,reserve=0,workers=kwargs.pop('workers',4),russian_only=True,**kwargs)
    def archive(self,n=24):
        with zipfile.ZipFile(self.src/'f.fb2-test.zip','w',zipfile.ZIP_DEFLATED) as z:
            for i in range(n):z.writestr(f'{i}.fb2',book(title=f'Книга {i}',text=book.__name__+' '+('Он был в доме и не знал, что она уже пришла. '*100)+str(i)))
    def test_v31_migration_keeps_rows(self):
        self.archive();a=self.engine().run('analyze');self.assertEqual(a['books'],24)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:
            before=db.execute('SELECT * FROM books ORDER BY uid').fetchall();db.execute("UPDATE config SET v='3.1.0' WHERE k='version'")
        events=[];b=self.engine(metrics=events.append,workers=14).run('analyze');self.assertEqual(b['books'],24)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:
            self.assertEqual(before,db.execute('SELECT * FROM books ORDER BY uid').fetchall());self.assertEqual(db.execute("SELECT v FROM config WHERE k='version'").fetchone()[0],VERSION)
        self.assertTrue(all(x.get('new_done',0)==0 for x in events))
    def test_partial_resume_rolling_queue(self):
        self.archive(250);stop=threading.Event()
        def notify(stage,n,total,msg):
            if stage=='Анализ книг' and 0<n<total:stop.set()
        with self.assertRaises(Stop):self.engine(stop=stop,notify=notify).run('analyze')
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:old=db.execute("SELECT COUNT(*) FROM books WHERE status='keep'").fetchone()[0]
        self.assertGreater(old,0);self.assertLess(old,250)
        events=[];r=self.engine(metrics=events.append).run('analyze');self.assertEqual(r['books'],250)
        self.assertEqual(events[-2 if 'plan' in events[-1] else -1]['new_done'],250-old)
    def test_eta_no_impossible_prediction(self):
        p=Progress();p.mode='analyze';p.update('Анализ книг',4347,713753);p.samples.clear();p.samples.extend([(0,4317),(2,4347)])
        eta,final=p.total_remaining();self.assertAlmostEqual(eta,(713753-4347)/15);self.assertFalse(final)
        p.update('Планирование',10,100);p.samples.clear();p.samples.extend([(0,0),(2,10)]);self.assertEqual(p.total_remaining(),(18,True))
    def test_analyze_nonempty_destination_no_writes(self):
        self.archive(3);self.dst.mkdir();p=self.dst/'private.txt';p.write_bytes(b'leave intact')
        self.assertEqual(self.engine().run('analyze')['books'],3);self.assertEqual(p.read_bytes(),b'leave intact');self.assertEqual(list(self.dst.iterdir()),[p])
        with self.assertRaises(Blocked):self.engine().run('create')
    def test_error_report(self):
        self.archive(3);(self.src/'bad.fb2').write_bytes(b'bad XML')
        self.assertEqual(self.engine().run('analyze')['books'],3)
        s=(self.state/'errors.csv').read_text(encoding='utf-8-sig');self.assertIn('bad.fb2',s);self.assertIn('XMLSyntaxError',s)
    def test_worker_limit(self):
        self.assertEqual(self.engine(workers=99).workers,61);self.assertEqual(self.engine(workers=0).workers,1)

if __name__=='__main__':unittest.main(verbosity=2)
