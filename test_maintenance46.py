import unittest,tempfile,sqlite3
from pathlib import Path
from contextlib import closing
from maintenance46 import inventory,compare,snapshot
from engine import database,setcfg,VERSION
class Maintenance(unittest.TestCase):
    def test_inventory_compare(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);a=r/'a';b=r/'b';a.mkdir();b.mkdir()
            for p,data in [(a/'x.fb2',b'a'),(b/'x.fb2',b'b'),(a/'same.pdf',b'c'),(b/'same.pdf',b'c'),(a/'old.fb2',b'd'),(b/'new.epub',b'e')]:p.write_bytes(data)
            self.assertEqual(inventory(a,r/'a.db')['books'],3);inventory(b,r/'b.db')
            self.assertEqual(compare(r/'a.db',r/'b.db',r/'diff.txt'),dict(only_left=1,only_right=1,changed=1,same=1))
            self.assertEqual((a/'x.fb2').read_bytes(),b'a')
            with self.assertRaises(FileExistsError):inventory(a,r/'a.db')
            with self.assertRaises(ValueError):inventory(a,a/'inside.db')
    def test_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);a=r/'a';a.mkdir()
            def stop():raise RuntimeError('stop')
            with self.assertRaises(RuntimeError):inventory(a,r/'out.db',stop)
            self.assertFalse((r/'out.db').exists())
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);a=r/'books';s=r/'state';a.mkdir();s.mkdir()
            with closing(database(s/'state.sqlite3')) as db:
                setcfg(db,'version',VERSION);setcfg(db,'destination',str(a));db.commit()
            p=Path(snapshot(a,s));self.assertTrue((p/'state.sqlite3').is_file());self.assertTrue((p/'library.json').is_file())
            (s/'intent.json').write_text('{}')
            with self.assertRaises(ValueError):snapshot(a,s)
            self.assertEqual(len(list((r/'_FB2_Sorter').iterdir())),1)
if __name__=='__main__':unittest.main()
