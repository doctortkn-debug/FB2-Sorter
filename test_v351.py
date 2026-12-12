import csv, hashlib, sqlite3, tempfile, unittest, json
from pathlib import Path
from engine import database,setcfg,volume_identity,Stop
from library_audit import audit_project, checked_path
from test_engine import book

class V351Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.state=p/'state';self.root=p/'library';self.state.mkdir();self.root.mkdir()
        self.db=database(self.state/'state.sqlite3');setcfg(self.db,'destination',str(self.root));setcfg(self.db,'destination_volume',volume_identity(self.root));self.raw=book();self.rel='А/Автор/Книга.fb2';self.path=self.root/self.rel;self.path.parent.mkdir(parents=True);self.path.write_bytes(self.raw)
        self.db.execute('INSERT INTO exports VALUES(?,?,?,?,?,?)',('1',self.rel,0,len(self.raw),hashlib.sha256(self.raw).hexdigest(),'source'));self.db.execute('INSERT INTO plan VALUES(?,?,?,?)',('1',self.rel,0,len(self.raw)));self.db.commit()
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def audit(self,tick=lambda:None):return audit_project(self.root,self.state,tick,lambda *a:None)
    def test_clean_independent_of_sources(self):
        r=self.audit();self.assertEqual((r['ok'],r['actual_fb2'],r['issues']),(1,1,0));self.assertEqual(self.path.read_bytes(),self.raw);self.assertTrue(json.loads((self.state/'verification.json').read_text())['complete'])
    def test_same_size_corruption(self):
        self.path.write_bytes(b'x'*len(self.raw));r=self.audit();self.assertEqual((r['damaged'],r['ok'],r['issues']),(1,0,1))
    def test_missing_pending_extra(self):
        self.path.unlink();self.db.execute('INSERT INTO plan VALUES(?,?,?,?)',('2','Не записана.fb2',0,100));self.db.commit();(self.root/'extra.fb2').write_bytes(self.raw)
        r=self.audit();self.assertEqual((r['missing'],r['pending'],r['unregistered'],r['issues']),(1,1,1,3))
    def test_wrong_destination(self):
        other=self.root.parent/'other';other.mkdir()
        with self.assertRaises(ValueError):audit_project(other,self.state,lambda:None,lambda *a:None)
    def test_cancel_preserves_report(self):
        self.audit();p=self.state/'verification.json';old=p.read_bytes()
        def stop():raise Stop()
        with self.assertRaises(Stop):self.audit(stop)
        self.assertEqual(p.read_bytes(),old)
    def test_link_and_traversal(self):
        outside=self.root.parent/'outside';outside.mkdir();(outside/'test.fb2').write_bytes(self.raw);(self.root/'link').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(ValueError):checked_path(self.root,'link/test.fb2')
        with self.assertRaises(Exception):checked_path(self.root,'../outside/test.fb2')
        r=self.audit();self.assertEqual(r['actual_fb2'],1);self.assertEqual(r['issues'],1)
if __name__=='__main__':unittest.main()
