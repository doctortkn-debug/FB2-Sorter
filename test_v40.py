import contextlib
import tempfile, unittest, zipfile, sqlite3, json, threading
from pathlib import Path
from engine import Engine, Blocked, Stop, VERSION, EXCLUDED
from migration import import_project, inspect_database, diagnostic_export
from test_engine import book, ENG
class V40(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'out';self.state=self.root/'state'
    def tearDown(self):self.t.cleanup()
    def e(self,**kw):return Engine(self.src,self.dst,kw.pop('state',self.state),workers=1,limit=100_000_000,reserve=0,**kw)
    def archive(self,items,name='a.zip'):
        with zipfile.ZipFile(self.src/name,'w',zipfile.ZIP_DEFLATED) as z:
            for n,raw in items:z.writestr(n,raw)
    def index(self,items):
        with zipfile.ZipFile(self.src/'a.inpx','w') as z:z.writestr('a.inp',''.join('Автор,Иван,:\x04'+g+':\x04'+n+'\x04\x04\x04'+i+'\x04100\x04'+i+'\x040\x04fb2\x042026-12-01\x04ru\x04\n' for i,n,g in items))
    def files(self):return {str(p.relative_to(self.dst)):(p.read_bytes(),p.stat().st_mtime_ns) for p in self.dst.rglob('*.fb2')}
    def test_default_filters_empty(self):
        self.archive([('1.fb2',book(genre='sf_litrpg'))]);self.assertEqual(self.e().run('analyze')['books'],1)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d, d:self.assertEqual(json.loads(d.execute("SELECT v FROM config WHERE k='filters'").fetchone()[0]),[])
    def test_append_reorder_new_index(self):
        a=book(title='Один');b=book(title='Два');c=book(title='Три');self.archive([('1.fb2',a),('2.fb2',b)]);self.index([('1','Один','sf'),('2','Два','sf')]);self.e().run();old=self.files()
        self.archive([('3.fb2',c),('2.fb2',b),('1.fb2',a)]);self.index([('1','Один','sf'),('2','Два','sf'),('3','Три','sf')]);r=self.e().run('update');self.assertEqual(r['plan']['books'],3);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()));self.assertEqual(self.e().run('update')['verification']['issues'],0)
    def test_index_only_preserves_export(self):
        self.archive([('1.fb2',book(title='Один'))]);self.index([('1','Один','sf')]);self.e().run();old=self.files();self.index([('1','Один','prose')]);r=self.e().run('update');self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.files(),old)
    def test_index_change_reclassifies_unwritten(self):
        self.archive([('1.fb2',book(title='Один')),('2.fb2',book(title='Два'))]);self.index([('1','Один','sf'),('2','Два','sf')]);self.e(excluded=EXCLUDED).run('analyze');self.index([('1','Один','fanfiction'),('2','Два','sf')]);self.assertEqual(self.e(excluded=EXCLUDED).run('analyze')['books'],1)
    def test_changed_original_preserves_both(self):
        self.archive([('1.fb2',book(title='Один'))]);self.e().run();old=self.files();self.archive([('1.fb2',book(title='Другая')),('2.fb2',book(title='Новая'))]);
        r=self.e().run('update');self.assertEqual(r['plan']['books'],3);self.assertEqual(r['plan']['historical_books'],1);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
        self.assertEqual(self.e().run('update')['plan']['books'],3)
    def test_migration_from_35(self):
        self.archive([('1.fb2',book(title='Один'))]);self.e().run();old=self.files()
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d, d:d.execute("UPDATE config SET v='3.5.0' WHERE k='version'")
        new=self.root/'new';import_project(self.state,new);self.archive([('2.fb2',book(title='Два'))],'b.zip');r=self.e(state=new).run('update');self.assertEqual(r['plan']['books'],2);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()));self.assertEqual(inspect_database(self.state/'state.sqlite3')['version'],'3.5.0');self.assertEqual(inspect_database(new/'state.sqlite3')['version'],VERSION)
    def test_renamed_trailing_archive(self):
        a=book(title='Один');b=book(title='Два');self.archive([('1.fb2',a)]);self.e().run();old=self.files();(self.src/'a.zip').unlink();self.archive([('2.fb2',b),('1.fb2',a)],'range-expanded.zip');r=self.e().run('update');self.assertEqual(r['plan']['books'],2);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
    def test_language_filter_optional(self):
        self.archive([('1.fb2',book(title='Русская')),('2.fb2',book(title='English',text=ENG*100))]);self.assertEqual(self.e().run('analyze')['books'],2);self.assertEqual(self.e(russian_only=True).run('analyze')['books'],1);self.assertEqual(self.e().run('analyze')['books'],2)
    def test_new_archive_duplicate_ignored(self):
        a=book(title='Один');self.archive([('1.fb2',a)]);self.e().run();old=self.files();self.archive([('2.fb2',a),('3.fb2',book(title='Новая'))],'b.zip');r=self.e().run('update');self.assertEqual(r['plan']['books'],2);self.assertEqual(r['plan']['duplicates'],1);self.assertEqual(r['plan']['new_books'],1);self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
    def test_patch_keeps_unambiguous_author_folder(self):
        self.archive([('1.fb2',book(title='Один'))]);self.e().run();old=self.files();old_parent=Path(next(iter(old))).parent
        (self.state/'author_aliases.json').write_text(json.dumps({'Автор, Иван':'Авторов, Иван'},ensure_ascii=False),encoding='utf-8')
        self.archive([('2.fb2',book(title='Новая'))],'b.zip');r=self.e().run('update');self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(Path(p).parent==old_parent for p in self.files()));self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
    def test_backup_roundtrip_aliases(self):
        self.archive([('1.fb2',book())]);self.e().run('analyze');alias=self.state/'author_aliases.json';alias.write_text('{"Автор": "Писатель"}',encoding='utf-8');out=diagnostic_export(self.state,self.root/'backup.zip','backup');new=self.root/'new';import_project(out,new);self.assertEqual(alias.read_bytes(),(new/'author_aliases.json').read_bytes())
    def test_cancel_index_keeps_old(self):
        self.archive([('1.fb2',book(title='Один'))]);self.index([('1','Один','sf')]);self.e().run();self.index([('1','Один','prose')]);stop=threading.Event();stop.set()
        with self.assertRaises(Stop):self.e(stop=stop).run('update')
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as d, d:self.assertIn('sf',d.execute('SELECT data FROM idx').fetchone()[0]);self.assertEqual(d.execute('SELECT COUNT(*) FROM exports').fetchone()[0],1)
if __name__=='__main__':unittest.main()
