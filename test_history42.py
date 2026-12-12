import unittest
from test_v40 import V40,book
from engine import Blocked
class History42(V40):
    def test_removed_member_and_return(self):
        a,b,c=[book(title=x) for x in ('Один','Два','Три')];self.archive([('1.fb2',a),('2.fb2',b)]);self.e().run();old=self.files()
        self.archive([('2.fb2',b),('3.fb2',c)]);r=self.e().run('update');self.assertEqual(r['plan']['historical_books'],1);self.assertEqual(r['plan']['books'],3);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
        self.archive([('1.fb2',a),('2.fb2',b),('3.fb2',c)]);r=self.e().run('update');self.assertEqual(r['plan']['historical_books'],0);self.assertEqual(r['plan']['books'],3);self.assertEqual(r['verification']['issues'],0)
    def test_missing_archive_and_return(self):
        a,b,c=[book(title=x) for x in ('Один','Два','Три')];self.archive([('1.fb2',a)]);self.archive([('2.fb2',b)],'b.zip');self.e().run();old=self.files();(self.src/'a.zip').unlink();self.archive([('3.fb2',c)],'c.zip');r=self.e().run('update');self.assertEqual(r['plan']['historical_books'],1);self.assertEqual(r['plan']['books'],3);self.assertEqual(r['verification']['issues'],0);self.assertTrue(all(self.files()[p]==v for p,v in old.items()))
        self.archive([('1.fb2',a)]);r=self.e().run('update');self.assertEqual(r['plan']['historical_books'],0);self.assertEqual(r['verification']['issues'],0);self.assertEqual(r['plan']['books'],3)
    def test_changed_same_title(self):
        a=book(title='Один');b=book(title='Один',text='И это новый текст книги. '*100);self.archive([('1.fb2',a)]);self.e().run();old=self.files();self.archive([('1.fb2',b)]);r=self.e().run('update');self.assertEqual(r['plan']['books'],2);self.assertEqual(r['plan']['historical_books'],1);self.assertTrue(all(self.files()[p]==v for p,v in old.items()));self.assertEqual(r['verification']['issues'],0)
    def test_empty_source_blocks(self):
        self.archive([('1.fb2',book())]);self.e().run();old=self.files();(self.src/'a.zip').unlink();
        with self.assertRaises(Blocked):self.e().run('update')
        self.assertEqual(self.files(),old)
