import contextlib
import tempfile, sqlite3, unittest, hashlib, shutil, subprocess
from pathlib import Path
from checksum42 import write_checksums
class Checksum42(unittest.TestCase):
    def test_registry_does_not_bless_damage(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);lib=root/'lib';lib.mkdir();p=lib/'Книга.fb2';p.write_bytes(b'good');digest=hashlib.sha256(b'good').hexdigest()
            with contextlib.closing(sqlite3.connect(':memory:')) as db, db:
                db.execute('CREATE TABLE exports(path,digest)');db.execute('INSERT INTO exports VALUES(?,?)',(p.name,digest))
                manifest=root/'SHA256SUMS.txt';self.assertEqual(write_checksums(db,manifest),1);original=manifest.read_bytes()
                self.assertEqual(original,(digest+' *Книга.fb2\n').encode('utf-8'))
                if shutil.which('sha256sum'):self.assertEqual(subprocess.run(['sha256sum','-c',str(manifest)],cwd=lib,capture_output=True).returncode,0)
                p.write_bytes(b'bad');write_checksums(db,manifest);self.assertEqual(original,manifest.read_bytes())
                if shutil.which('sha256sum'):self.assertNotEqual(subprocess.run(['sha256sum','-c',str(manifest)],cwd=lib,capture_output=True).returncode,0)
    def test_invalid_digest_keeps_previous(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'SHA256SUMS.txt';p.write_bytes(b'previous')
            with contextlib.closing(sqlite3.connect(':memory:')) as db, db:
                db.execute('CREATE TABLE exports(path,digest)');db.execute('INSERT INTO exports VALUES(?,?)',('a.fb2','invalid'))
                with self.assertRaises(ValueError):write_checksums(db,p)
            self.assertEqual(p.read_bytes(),b'previous')
