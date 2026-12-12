import json, os, sqlite3, subprocess, sys, unittest
from pathlib import Path
import test_v40
from contextlib import closing
from test_engine import book
from engine import Engine, Blocked

class Batch45(unittest.TestCase):
    setUp=test_v40.V40.setUp
    tearDown=test_v40.V40.tearDown
    e=test_v40.V40.e
    archive=test_v40.V40.archive
    def populate(self):
        self.archive([(str(i)+'.fb2',book(title='Книга '+str(i),text=('Текст произведения номер '+str(i)+' ') * 100)) for i in range(5)])
    def crash(self,phase):
        script=Path(__file__).with_name('test_batch45.py')
        p=subprocess.run([sys.executable,str(script),'child',str(self.root),phase],timeout=60)
        self.assertEqual(p.returncode,73)
    def count(self):
        with closing(sqlite3.connect(self.state/'state.sqlite3')) as db:return db.execute('SELECT count(*) FROM exports').fetchone()[0]
    def test_batch_normal(self):
        self.populate();r=self.e(write_batch=16).run();self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.count(),5);self.assertFalse((self.state/'intent.json').exists())
    def test_crash_before_commit(self):
        self.populate();self.crash('before');self.assertEqual(self.count(),0);self.assertTrue((self.state/'intent.json').exists());old={p:p.read_bytes() for p in self.dst.rglob('*.fb2')};self.assertTrue(old)
        r=self.e(write_batch=16).run();self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.count(),5);self.assertTrue(all(p.read_bytes()==v for p,v in old.items()))
    def test_crash_after_commit(self):
        self.populate();self.crash('after');self.assertGreater(self.count(),0);self.assertTrue((self.state/'intent.json').exists());r=self.e(write_batch=16).run();self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.count(),5)
    def test_crash_before_publish(self):
        self.populate();self.crash('publish');self.assertEqual(self.count(),0);self.assertTrue((self.state/'intent.json').exists());r=self.e(write_batch=16).run();self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.count(),5);self.assertFalse(list(self.dst.rglob('*.tmp')))
    def test_conflict_keeps_journal(self):
        self.populate();self.crash('before');p=next(self.dst.rglob('*.fb2'));p.write_bytes(b'foreign');j=self.state/'intent.json';before=j.read_bytes()
        with self.assertRaises(Blocked):self.e(write_batch=16).run()
        self.assertEqual(p.read_bytes(),b'foreign');self.assertEqual(j.read_bytes(),before)
    def test_zip_batch(self):
        self.populate();r=self.e(write_batch=64,output_format='fb2.zip').run();self.assertEqual(r['verification']['issues'],0);self.assertEqual(self.count(),5)

class CrashEngine(Engine):
    def save_intents(self,intent,records):
        super().save_intents(intent,records)
        if self.phase=='publish':os._exit(73)
    def commit_intents(self,intent,records):
        if not records:return
        if self.phase=='before':os._exit(73)
        if self.phase=='after':
            # Same transaction as production; deliberately skip journal removal.
            with self.db:
                self.db.executemany('INSERT OR REPLACE INTO exports VALUES(?,?,?,?,?,?)',((i['uid'],i['path'],i['level'],i['size'],i['digest'],i['rawsha']) for i in records))
            os._exit(73)
        super().commit_intents(intent,records)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':
        root=Path(sys.argv[2]);e=CrashEngine(root/'src',root/'out',root/'state',workers=1,limit=100_000_000,reserve=0,write_batch=16);e.phase=sys.argv[3];e.run();sys.exit(2)
    unittest.main()
