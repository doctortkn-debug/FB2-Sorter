import unittest,tempfile,zipfile,sqlite3,contextlib
from pathlib import Path
from engine import Engine,database
from test_engine import book
from unittest.mock import patch

class Reports419(unittest.TestCase):
    def test_reports_and_history(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);src=r/'src';src.mkdir();dst=r/'dst';state=r/'state'
            def archive(name,title):
                with zipfile.ZipFile(src/name,'w') as z:z.writestr('1.fb2',book(title=title))
            def run(mode):return Engine(src,dst,state,workers=1,limit=100_000_000,reserve=0,ui_language='en').run(mode)
            archive('a.zip','Книга & оригинал');run('create');(src/'a.zip').unlink();archive('b.zip','Новая книга');result=run('update')
            self.assertEqual(result['plan']['historical_books'],1)
            self.assertEqual(result['verification']['issues'],0)
            self.assertIn('Historical books: 1',(state/'Summary EN.txt').read_text(encoding='utf-8-sig'))
            self.assertIn('Книга & оригинал',(state/'Historical books EN.txt').read_text(encoding='utf-8-sig'))
            self.assertTrue((state/'Итог.txt').exists())
            self.assertIn('project summary',(state/'Summary EN.html').read_text(encoding='utf-8-sig'))
    def test_database_init_closes_on_failure(self):
        from unittest.mock import MagicMock
        db=MagicMock();db.executescript.side_effect=sqlite3.OperationalError('simulated')
        with patch('engine.sqlite3.connect',return_value=db):
            with self.assertRaises(sqlite3.OperationalError):database('unused')
        db.close.assert_called_once()
if __name__=='__main__':unittest.main()
