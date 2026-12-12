import contextlib
import tempfile, unittest, zipfile, sqlite3, json, io
from pathlib import Path
from engine import Engine, RESERVE, GB, parse, body_text, analyze_one
from test_engine import book
from zipraw import read_payload, unpack_payload, PackedFB2
from bibliographic import canonical_series, AUTHOR_ALIASES
from migration import import_project, inspect_database
from error_export import export_errors
from xml34 import repair_extended

class V34Tests(unittest.TestCase):
    def test_reserve(self):
        self.assertEqual(RESERVE,5*GB)
    def test_zip_crc(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'a.zip'; raw=book()
            with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('a.fb2',raw)
            with zipfile.ZipFile(p) as z,p.open('rb') as f:
                packed=read_payload(z,f,z.infolist()[0]);self.assertIsInstance(packed,PackedFB2);self.assertEqual(unpack_payload(packed),raw)
                with self.assertRaises(zipfile.BadZipFile):unpack_payload(PackedFB2(packed.payload,packed.method,packed.size,packed.crc^1))
    def test_xml_entities(self):
        raw=book(text='Он был дома &nbsp; 2 < 3').replace(b'&amp;nbsp;',b'&nbsp;').replace(b'&lt; 3',b'< 3')
        fixed,events=repair_extended(raw,parse);self.assertIn('2 < 3',body_text(parse(fixed)));self.assertIn('\u00a0',body_text(parse(fixed)));self.assertTrue(events)
    def test_xml_reject_truncated(self):
        with self.assertRaises(Exception):repair_extended(book().replace(b'</FictionBook>',b''),parse)
    def test_aliases(self):
        self.assertEqual(AUTHOR_ALIASES['Толкиен, Джон Рональд Руэл'],'Толкин, Джон Рональд Руэл')
    def test_migrate_and_extract(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);src=p/'src';src.mkdir();state=p/'old';new=p/'new';dst=p/'out';bad=b'broken XML'
            with zipfile.ZipFile(src/'a.zip','w',zipfile.ZIP_DEFLATED) as z:z.writestr('good.fb2',book());z.writestr('bad.fb2',bad)
            def engine(s):return Engine(src,dst,s,workers=1,limit=100_000_000,reserve=0,analysis_mode=True,russian_only=True)
            self.assertEqual(engine(state).run('analyze')['books'],1)
            with contextlib.closing(sqlite3.connect(state/'state.sqlite3')) as db, db:db.execute("UPDATE config SET v='3.3.0' WHERE k='version'")
            import_project(state/'state.sqlite3',new)
            self.assertEqual(inspect_database(new/'state.sqlite3')['version'],'3.3.0')
            self.assertEqual(engine(new).run('analyze')['books'],1)
            self.assertEqual(inspect_database(state/'state.sqlite3')['version'],'3.3.0')
            out=export_errors(new,src,p/'diagnostic');s=json.loads((out/'summary.json').read_text());self.assertEqual(s['extracted'],1)
            with zipfile.ZipFile(next(out.glob('errors_*.zip'))) as z:self.assertEqual(z.read(z.namelist()[0]),bad)
