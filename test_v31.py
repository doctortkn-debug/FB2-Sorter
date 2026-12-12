import contextlib
import json,tempfile,time,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
from test_engine import book
from engine import Engine,Blocked,EXCLUDED,volume_identity
from dashboard import catalog_stats,Progress

class NewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'out';self.state=self.root/'state'
    def tearDown(self):self.tmp.cleanup()
    def engine(self,**kw):return Engine(self.src,self.dst,self.state,limit=100_000_000,reserve=0,workers=2,russian_only=True,excluded=kw.pop('excluded',EXCLUDED),**kw)
    def test_catalog_exact_union(self):
        c=json.loads((Path(__file__).parent/'catalog.json').read_text(encoding='utf-8'));self.assertEqual(catalog_stats(c,set(EXCLUDED)),(631237,1019697932373,24269,48887747133))
        self.assertEqual(catalog_stats(c,set())[2:],(0,0))
    def test_filter_change_retains_existing_and_adds(self):
        (self.src/'a.fb2').write_bytes(book(title='ЛитРПГ',genre='sf_litrpg'));(self.src/'b.fb2').write_bytes(book(title='Проза',genre='prose'))
        a=self.engine(excluded={}).run();self.assertEqual(a['plan']['books'],2)
        files={p.relative_to(self.dst):p.read_bytes() for p in self.dst.rglob('*.fb2')};(self.src/'c.fb2').write_bytes(book(title='Новая',genre='prose'))
        b=self.engine(excluded=EXCLUDED).run('update');self.assertEqual(b['plan']['preserved_excluded'],1);self.assertEqual(b['plan']['books'],3);self.assertEqual(b['verification']['issues'],0)
        for p,data in files.items():self.assertEqual((self.dst/p).read_bytes(),data)
    def test_return_genre_reanalysis(self):
        (self.src/'a.fb2').write_bytes(book(title='ЛитРПГ',genre='sf_litrpg'));(self.src/'b.fb2').write_bytes(book(title='Проза',genre='prose'))
        self.assertEqual(self.engine().run('analyze')['books'],1)
        self.assertEqual(self.engine(excluded={}).run()['plan']['books'],2)
    def test_metrics_and_progress(self):
        (self.src/'a.fb2').write_bytes(book());m=[];p=[];self.engine(metrics=m.append,notify=lambda *x:p.append(x)).run()
        self.assertTrue(any(x.get('scan_total')==1 for x in m));self.assertTrue(any('plan' in x for x in m));self.assertEqual(m[-1]['exported'],1);self.assertTrue(any(x[0]=='Анализ книг' and x[1]==x[2]==1 for x in p))
    def test_volume_change_stops(self):
        e=self.engine();self.assertEqual(e.volume_id,volume_identity(self.dst))
        with patch('engine.volume_identity',return_value='different'):
            with self.assertRaises(Blocked):e.check_volume(True)
    def test_verify_does_not_change_filter(self):
        (self.src/'a.fb2').write_bytes(book());self.engine().run()
        self.assertEqual(self.engine(excluded={}).run('verify')['issues'],0)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:self.assertEqual(json.loads(db.execute("SELECT v FROM config WHERE k='filters'").fetchone()[0]),sorted(EXCLUDED))
    def test_pause_clock_and_estimate(self):
        p=Progress();p.mode='analyze';p.update('Анализ книг',10,20);self.assertEqual(p.overall(),52);p.pause(True);a=p.active();time.sleep(.03);self.assertEqual(p.active(),a);p.pause(False);p.update('Планирование',0,100);self.assertEqual(p.overall(),94)
    def test_mac_metadata_ignored_not_deleted(self):
        (self.src/'a.fb2').write_bytes(book());self.dst.mkdir();(self.dst/'.DS_Store').write_bytes(b'metadata');(self.dst/'._test').write_bytes(b'metadata')
        self.assertEqual(self.engine().run()['verification']['issues'],0);self.assertEqual((self.dst/'.DS_Store').read_bytes(),b'metadata')
if __name__=='__main__':unittest.main(verbosity=2)
