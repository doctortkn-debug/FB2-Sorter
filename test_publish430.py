import tempfile, unittest, sqlite3
from pathlib import Path
from unittest.mock import patch
import migration

class Publish430(unittest.TestCase):
    def test_publish_existing_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'tmp'; dst=p/'target';src.write_bytes(b'new');dst.write_bytes(b'old')
            with self.assertRaises(FileExistsError): migration.publish_new(src,dst)
            self.assertEqual(dst.read_bytes(),b'old'); self.assertEqual(src.read_bytes(),b'new')
    def test_backup_race(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'src.sqlite3';dst=p/'dst.sqlite3'
            db=sqlite3.connect(src);db.execute('create table t(x)');db.commit();db.close()
            original=migration.publish_new
            def race(a,b):b.write_bytes(b'other writer');original(a,b)
            with patch.object(migration,'publish_new',race):
                with self.assertRaises(FileExistsError):migration.backup_database(src,dst)
            self.assertEqual(dst.read_bytes(),b'other writer');self.assertFalse((p/'dst.sqlite3.partial').exists())
    def test_diagnostic_race(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); dst=p/'diag.zip';original=migration.publish_new
            def race(a,b):b.write_bytes(b'other writer');original(a,b)
            with patch.object(migration,'publish_new',race):
                with self.assertRaises(FileExistsError):migration.diagnostic_export(p,dst)
            self.assertEqual(dst.read_bytes(),b'other writer');self.assertFalse((p/'diag.zip.partial').exists())
