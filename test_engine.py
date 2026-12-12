import unittest,tempfile,zipfile,io,base64,random,threading,sqlite3,json,hashlib
from pathlib import Path
from PIL import Image
from engine import Engine, Stop, Blocked, make_path, analyze_one, image_variants, parse, tree_fingerprint, sha, alloc, u16, EXCLUDED

RUS='Он был в доме и не знал, что она уже пришла. Это было так, как он и думал, но ему не хотелось говорить об этом. '
ENG='The quick brown fox jumped over the lazy dog and then it was running through the old village. '

def img(seed):
    rng=random.Random(seed);im=Image.frombytes('RGB',(850,850),rng.randbytes(850*850*3));b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

def book(title='Книга',text=RUS*100,genre='sf',cover=None,inside=None,translator='',series='Цикл',number='2',last='Автор',first='Иван'):
    from xml.sax.saxutils import escape
    cov='<coverpage><image l:href="#cover"/></coverpage>' if cover else ''
    tr=f'<translator><first-name>{escape(translator)}</first-name></translator>' if translator else ''
    inside_tag='<image l:href="#inside"/>' if inside else ''
    bins=''.join(f'<binary id="{ident}" content-type="image/png">{base64.b64encode(data).decode()}</binary>' for ident,data in [('cover',cover),('inside',inside)] if data)
    return (f'<?xml version="1.0" encoding="UTF-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink"><description><title-info><genre>{genre}</genre><author><first-name>{escape(first)}</first-name><last-name>{escape(last)}</last-name></author><book-title>{escape(title)}</book-title>{cov}<lang>ru</lang>{tr}<sequence name="{escape(series)}" number="{number}"/></title-info></description><body><section><title><p>Глава</p></title><p>{escape(text)}</p>{inside_tag}</section></body>{bins}</FictionBook>').encode()

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'out';self.state=self.root/'state'
    def tearDown(self):self.temp.cleanup()
    def e(self,**kw):return Engine(self.src,self.dst,self.state,limit=kw.pop('limit',100_000_000),reserve=0,workers=2,russian_only=True,excluded=kw.pop('excluded',EXCLUDED),**kw)
    def zip(self,items,name='f.fb2-test.zip'):
        p=self.src/name
        with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
            for k,v in items.items():z.writestr(k,v)
        return p
    def test_filter_dedup_update_verify(self):
        a=book();self.zip({'1.fb2':a,'2.fb2':a,'3.fb2':book(genre='sf_litrpg'),'4.fb2':book(text=ENG*100),'5.fb2':book(translator='Петров'),'6.fb2':book(text=RUS*99+'Другой текст. '),'7.fb2':b'broken','8.fb2':book(title='Книга 2',genre='sf')})
        r=self.e().run();self.assertEqual(r['plan']['books'],4);self.assertEqual(r['plan']['duplicates'],1);self.assertEqual(r['verification']['issues'],0)
        files=list(self.dst.rglob('*.fb2'));self.assertEqual(len(files),4)
        r2=self.e().run('update');self.assertEqual(len(list(self.dst.rglob('*.fb2'))),4);self.assertEqual(r2['verification']['issues'],0)
        self.zip({'9.fb2':book(title='Новая книга')},'new.zip');r3=self.e().run('update');self.assertEqual(r3['plan']['books'],5)
        self.assertEqual(self.e().run('verify')['issues'],0)
        file=next(self.dst.rglob('*.fb2'));file.write_bytes(b'changed');self.assertEqual(self.e().run('verify')['issues'],1)
    def test_inpx_and_md5(self):
        p=self.zip({'123.fb2':book(title='Фильтр по индексу'),'124.fb2':book(title='Остаётся')})
        with zipfile.ZipFile(self.src/'lib.inpx','w') as z:
            z.writestr('f.fb2-test.inp','Автор,Иван,:\x04unfinished:\x04Фильтр\x04\x04\x04123\x04100\x04123\x040\x04fb2\x042026-12-01\x04ru\x04\n')
        (self.src/'lib.md5').write_text(hashlib.md5(p.read_bytes()).hexdigest()+' *'+p.name+'\n')
        r=self.e().run();self.assertEqual(r['plan']['books'],1)
        self.assertEqual(self.e().run('update')['plan']['books'],1)
    def test_exact_budget_and_grayscale(self):
        im=img(2);raw=book(cover=im,inside=im);self.zip({'1.fb2':raw});a=self.e().run('analyze');self.assertFalse(self.dst.exists());self.assertEqual(a['optimized'],0)
        sizes,_=image_variants(raw,analyze_one(raw,{})['meta']);self.assertLess(sizes[1],sizes[0]);limit=a['baseline']-100_000
        b=self.e(limit=limit).run();self.assertTrue(b['plan']['feasible']);self.assertEqual(b['plan']['optimized'],1);self.assertLessEqual(b['plan']['estimated'],limit)
        out=next(self.dst.rglob('*.fb2')).read_bytes();t=parse(out);self.assertEqual(tree_fingerprint(t),tree_fingerprint(parse(raw)))
        for el in t.xpath('//*[local-name()="binary"]'):
            with Image.open(io.BytesIO(base64.b64decode(el.text))) as image:self.assertEqual(image.mode,'L')
    def test_impossible_no_write(self):
        self.zip({'1.fb2':book()})
        self.assertFalse(self.e(limit=100).run('analyze')['feasible'])
        with self.assertRaises(Blocked):self.e(limit=100).run()
        self.assertFalse(self.dst.exists())
    def test_protected_and_different_images(self):
        a=img(5);b=img(6);raw=book(genre='sci_medicine',cover=a,inside=a);r=analyze_one(raw,{});self.assertEqual(r['sizes'],[len(raw)]*6)
        self.zip({'1.fb2':book(inside=a),'2.fb2':book(inside=b)});self.assertEqual(self.e().run('analyze')['books'],2)
    def test_paths_and_stop(self):
        m=analyze_one(book(title='Очень длинное название '*100,last='А'*150,series='Серия '*100),{})['meta'];p=make_path(m,'f'*64,self.dst,set(),set());self.assertLessEqual(u16(str(self.dst/p)),240);self.assertLessEqual(u16(p),200)
        self.assertTrue(p.endswith('.fb2'));self.assertTrue(all(len(x.encode('utf-8'))<=240 for x in Path(p).parts))
        self.zip({'1.fb2':book()});stop=threading.Event();stop.set()
        with self.assertRaises(Stop):self.e(stop=stop).run()
        self.assertEqual(self.e().run()['plan']['books'],1)
    def test_missing_source_no_delete(self):
        p=self.zip({'1.fb2':book()});self.e().run();p.unlink();self.zip({'2.fb2':book(title='Другая')},'new.zip')
        r=self.e().run('update')
        self.assertEqual(r['plan']['historical_books'],1)
        self.assertEqual(len(list(self.dst.rglob('*.fb2'))),2)
    def test_foreign_file_no_overwrite(self):
        self.zip({'1.fb2':book()});self.dst.mkdir();p=self.dst/'Личная.fb2';p.write_bytes(b'private')
        with self.assertRaises(Blocked):self.e().run()
        self.assertEqual(p.read_bytes(),b'private')
    def test_resume_intent(self):
        self.zip({'1.fb2':book()});self.e().run();db=sqlite3.connect(self.state/'state.sqlite3');db.row_factory=sqlite3.Row
        r=dict(db.execute('SELECT * FROM exports').fetchone());db.execute('DELETE FROM exports');db.commit();db.close();(self.state/'intent.json').write_text(json.dumps(r),encoding='utf-8')
        self.assertEqual(self.e().run('update')['verification']['issues'],0);self.assertEqual(len(list(self.dst.rglob('*.fb2'))),1)
if __name__=='__main__':unittest.main(verbosity=2)
