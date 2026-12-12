import contextlib
import csv,json,tempfile,unittest,zipfile,sqlite3,time
from pathlib import Path
from disk_monitor import blank,capacity,select_counters,forecast,append_csv,Monitor
from engine import Engine,parse,analyze_one,prepare_export,body_text
from test_engine import book,RUS
from repairs import repair_fb2
from migration import import_project,inspect_database,diagnostic_export

class V35Tests(unittest.TestCase):
    def test_disk_mapping(self):
        raw={'PhysicalDisk':{'2 E: J:':{'read_bps':12000000,'write_bps':9000000,'idle_pct':7,'read_ms':0.004,'write_ms':0.013,'queue':2.5},'12 X:':{'read_bps':1}},'LogicalDisk':{'E:':{'read_bps':3,'idle_pct':51}}}
        scope,ident,r=select_counters(raw,'E:',2)
        self.assertEqual((scope,ident),('physical','2 E: J:'));self.assertEqual(r['busy_pct'],93);self.assertEqual(r['read_ms'],4);self.assertEqual(r['write_ms'],13);self.assertEqual(r['queue'],2.5)
        self.assertEqual(select_counters(raw,'J:',2),(scope,ident,r))
        self.assertEqual(select_counters(raw,'E:',None)[2]['read_bps'],3);self.assertIsNone(select_counters(raw,'J:',None)[2]['busy_pct'])
        self.assertIsNone(select_counters({},'J:',2)[0]);self.assertIsNone(select_counters({},'J:',2)[2]['read_bps'])
    def test_capacity_forecast(self):
        self.assertEqual(forecast(1000,700,900,250),dict(used=300,remaining=650,after=50,other_estimate=50))
        self.assertEqual(forecast(1000,700,900,0)['after'],-200)
        self.assertIsNone(forecast(None,None,900))
        self.assertIsNone(capacity(''))
        with tempfile.TemporaryDirectory() as d:
            self.assertGreater(capacity(d)[0],0)
    def test_monitor_and_csv(self):
        with tempfile.TemporaryDirectory() as d:
            m=Monitor()
            try:
                m.set_paths(d,d);deadline=time.monotonic()+4
                while time.monotonic()<deadline:
                    s=m.latest()
                    if s and s[1]['path']==d:break
                    time.sleep(.05)
                self.assertTrue(s and s[1]['total']>0)
                p=Path(d)/'disk_performance.csv';proj=forecast(s[2]['total'],s[2]['free'],1000,0)
                for _ in range(2):append_csv(p,'Запись',s[1],s[2],{'exported_bytes':100},proj,20,'Тест')
                with p.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f,delimiter=';'))
                self.assertEqual(len(rows),2);self.assertEqual(rows[0]['exported_bytes'],'100');self.assertEqual(int(rows[0]['planned_remaining_estimate']),1000)
                out=diagnostic_export(Path(d),Path(d)/'diag.zip','short')
                with zipfile.ZipFile(out) as z:self.assertIn('disk_performance.csv',z.namelist())
            finally:m.close();m.thread.join(3)
    def test_legacy_literal_prose(self):
        text=RUS*100+'Он ответил <пример> и p<1. '
        raw=book(text=text).replace(b'&lt;',b'<').replace(b'&gt;',b'>')
        # The strict parser initially rejects this literal angle-bracket text.
        with self.assertRaises(Exception):parse(raw)
        a=analyze_one(raw,{})
        self.assertEqual(a['status'],'keep');self.assertTrue(a['meta']['_repair'])
        out,d=prepare_export(raw,a['meta'],a['rawsha'],0,a['sizes'][0]);self.assertIn('Он ответил <пример> и p<1.',body_text(parse(out)))
        self.assertEqual(out,prepare_export(raw,a['meta'],a['rawsha'],0,a['sizes'][0])[0])
    def test_move_body(self):
        raw=book().replace(b'</description><body>',b'<body>').replace(b'</body></FictionBook>',b'</body></description></FictionBook>')
        fixed,events=repair_fb2(raw);self.assertEqual(body_text(parse(fixed)),body_text(parse(book())))
        self.assertTrue(events)
    def test_reject_truncation(self):
        with self.assertRaises(Exception):repair_fb2(book().replace(b'</FictionBook>',b''))
    def test_migrate_34_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);src=p/'src';src.mkdir();dst=p/'library';old=p/'old';new=p/'new';raw=book(text=RUS*100+'Пример <пример>.').replace(b'&lt;',b'<').replace(b'&gt;',b'>')
            with zipfile.ZipFile(src/'source.zip','w',zipfile.ZIP_DEFLATED) as z:z.writestr('1.fb2',raw);z.writestr('2.fb2',book(title='Другая'))
            def e(state,**kw):return Engine(src,dst,state,workers=1,limit=100_000_000,reserve=0,russian_only=True,**kw)
            e(old,analysis_mode=True).run('analyze')
            with contextlib.closing(sqlite3.connect(old/'state.sqlite3')) as db, db:
                db.execute("UPDATE config SET v='3.4.0' WHERE k='version'");db.execute("UPDATE books SET status='error' WHERE member='1.fb2'");db.execute('DELETE FROM reviewed')
            import_project(old/'state.sqlite3',new);self.assertEqual(inspect_database(new/'state.sqlite3')['version'],'3.4.0')
            stats=e(new,analysis_mode=True).run('analyze');self.assertEqual(stats['books'],2)
            self.assertEqual(inspect_database(old/'state.sqlite3')['version'],'3.4.0');self.assertEqual(inspect_database(old/'state.sqlite3')['counts']['error'],1)
            result=e(new).run('create');self.assertEqual(result['verification']['issues'],0);self.assertEqual(len(list(dst.rglob('*.fb2'))),2)
if __name__=='__main__':unittest.main()
