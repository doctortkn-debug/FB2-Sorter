import contextlib
import base64,contextlib,csv,io,json,sqlite3,tempfile,unittest,zipfile,hashlib
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from lxml import etree as ET
from engine import Engine,analyze_one,analyze_worker,parse,body_text,kids,child,sha,XL,VERSION,Blocked,prepare_export
from repairs import repair_fb2,structural_digest
from languages import classify_text
from migration import import_project,diagnostic_export,read_diagnostic,inspect_database
from test_engine import book,RUS,img

BG=('Това беше една вечер, когато той каза, че ще отиде към дома си. Тя не знаеше какво трябва да направи, защото нямаше време. Някой беше дошъл преди тях и всички трябваше да останат там. ')*100
BE=('Гэта быў чалавек, які не ведаў, што яму трэба рабіць. Ён ішоў дадому, а яна сказала, што заўсёды будзе чакаць яго. Ужо пасля гэтага яны разам пайшлі туды. ')*100
UK=('Це була людина, яка не знала, що їй треба робити. Він ішов додому, а вона сказала, що завжди буде чекати його. Уже після цього вони разом пішли туди. ')*100

def tiny_png(color='red'):
    b=io.BytesIO();Image.new('RGB',(32,32),color).save(b,format='PNG');return b.getvalue()

def corrupt_cover(raw):
    t=parse(raw);next(b for b in kids(t,'binary') if b.get('id')=='cover').text='a!!!';return ET.tostring(t,encoding='UTF-8',xml_declaration=True)

class V33Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.src=self.root/'src';self.src.mkdir();self.dst=self.root/'target';self.state=self.root/'state'
    def tearDown(self):self.temp.cleanup()
    def engine(self,**kw):
        return Engine(self.src,kw.pop('dst',self.dst),kw.pop('state',self.state),workers=kw.pop('workers',2),limit=kw.pop('limit',100_000_000),reserve=kw.pop('reserve',0),russian_only=True,**kw)
    def test_corrupt_cover_keep_body_and_other_image(self):
        raw=corrupt_cover(book(cover=tiny_png(),inside=tiny_png('blue')));t=parse(raw);out,events=repair_fb2(raw);t2=parse(out)
        self.assertEqual(structural_digest(t),structural_digest(t2));self.assertEqual(body_text(t),body_text(t2));self.assertEqual([b.get('id') for b in kids(t2,'binary')],['inside']);self.assertTrue(any(e['kind']=='binary_removed' for e in events))
        r=analyze_one(raw,{});self.assertEqual(r['status'],'keep');self.assertEqual(r['rawsha'],sha(raw));self.assertEqual(r['sizes'][0],len(out));self.assertEqual(prepare_export(raw,r['meta'],r['rawsha'],0,len(out))[0],out)
    def test_missing_ref_and_tail(self):
        raw=book().replace(b'</p></section>',b'<image l:href="#undefined"/>TAIL</p></section>');out,events=repair_fb2(raw);self.assertEqual(body_text(parse(raw)),body_text(parse(out)));self.assertIn(b'TAIL',out);self.assertNotIn(b'#undefined',out)
    def test_invalid_id_and_ambiguous_links(self):
        raw=book(cover=tiny_png(),inside=tiny_png('blue'));t=parse(raw);b=next(b for b in kids(t,'binary') if b.get('id')=='inside');b.set('id','cover');raw=ET.tostring(t,encoding='UTF-8',xml_declaration=True)
        out,events=repair_fb2(raw);self.assertEqual(body_text(parse(raw)),body_text(parse(out)));ids=[b.get('id') for b in kids(parse(out),'binary')];self.assertEqual(len(ids),len(set(ids)));self.assertEqual(len(ids),2);self.assertTrue(any(e['kind']=='image_ref_removed' for e in events))
    def test_base64_padding_fix(self):
        raw=book(cover=tiny_png());t=parse(raw);b=kids(t,'binary')[0];data=base64.b64decode(b.text);b.text=b.text+'====';raw=ET.tostring(t,encoding='UTF-8',xml_declaration=True);out,events=repair_fb2(raw);self.assertEqual(base64.b64decode(kids(parse(out),'binary')[0].text,validate=True),data);self.assertTrue(any(e['kind']=='base64_fixed' for e in events))
    def test_repair_bare_amp_but_not_bad_markup(self):
        raw=book(text=RUS*60+' A & B').replace(b'A &amp; B',b'A & B');r=analyze_one(raw,{});self.assertEqual(r['status'],'keep');out=prepare_export(raw,r['meta'],r['rawsha'],0,r['sizes'][0])[0];self.assertIn('A & B',body_text(parse(out)));self.assertTrue(any(e['kind']=='xml_amp' for e in r['meta']['_repair']))
        self.assertEqual(analyze_worker(book().replace(b'</section>',b'</broken>'),{},None)['status'],'error')
    def test_language_new_classifier(self):
        self.assertEqual(classify_text(RUS*100),'ru')
        for s in (BG,BE,UK):self.assertEqual(classify_text(s),'foreign')
        self.assertNotEqual(classify_text(RUS*100+BG+RUS*100),'foreign')
        self.assertEqual(classify_text('Короткий текст'),'unknown')
    def test_model_budget_independent_of_disk(self):
        (self.src/'a.fb2').write_bytes(book())
        with patch('engine.shutil.disk_usage',side_effect=AssertionError('model must not query free space')):
            stat=self.engine(analysis_mode=True,analysis_cluster=4096).run('analyze')
        self.assertTrue(stat['hypothetical']);self.assertEqual(stat['budget'],100_000_000);self.assertEqual(stat['cluster'],4096);self.assertTrue(stat['feasible']);self.assertFalse(self.dst.exists())
        p=self.engine(analysis_mode=True,analysis_cluster=8192).run('replan');self.assertEqual(p['cluster'],8192);self.assertEqual(p['books'],1)
    def test_migration_targeted_repair_and_language(self):
        good=book(title='Исправная');bad=corrupt_cover(book(title='С обложкой',cover=tiny_png(),inside=tiny_png('blue')));bg=book(title='Българска книга',text=BG).replace(b'<lang>ru</lang>',b'<lang>bg</lang>')
        for n,v in [('good.fb2',good),('bad.fb2',bad),('bg.fb2',bg)]: (self.src/n).write_bytes(v)
        self.engine().run('analyze')
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:
            db.execute("UPDATE config SET v='3.2.0' WHERE k='version'");db.execute('DELETE FROM reviewed');db.execute("UPDATE books SET status='error',reason='Некорректная обложка',meta='{}',rawsha='',textsha='',sizes='[]',counts='[]',quality=0 WHERE member='bad.fb2'")
            db.execute("UPDATE books SET status='keep',reason='Неопределённый язык',sizes=?,counts=? WHERE member='bg.fb2'",(json.dumps([len(bg)]*6),json.dumps([0]*6)))
        copy=self.root/'newstate';origin=import_project(self.state,copy);self.assertEqual(origin['version'],'3.2.0');self.assertEqual(sum(origin['counts'].values()),3)
        events=[];result=self.engine(state=copy,dst=self.root/'newtarget',metrics=events.append).run('analyze');self.assertEqual(result['books'],2);self.assertEqual(max(e.get('new_done',0) for e in events),2)
        self.assertEqual(inspect_database(self.state/'state.sqlite3')['version'],'3.2.0');self.assertEqual(inspect_database(copy/'state.sqlite3')['counts'],{'foreign':1,'keep':2})
        result=self.engine(state=copy,dst=self.root/'newtarget').run('create');self.assertEqual(result['verification']['issues'],0);self.assertEqual(len(list((self.root/'newtarget').rglob('*.fb2'))),2);self.assertEqual((self.src/'bad.fb2').read_bytes(),bad)
    def test_normalization_and_homonyms(self):
        for i,(last,first,series,title) in enumerate([('Ролинг','Джоан Кэтлин','Гарри Поттер(перевод Росмэн)','Первая книга'),('Роулинг','Джоанн Кэтлин','Гарри Поттер (перевод Росмэн)','Вторая книга'),('Роулинг','Марджори','Иной цикл','Третья книга')]):
            (self.src/(str(i)+'.fb2')).write_bytes(book(last=last,first=first,series=series,title=title))
        stat=self.engine().run('analyze');self.assertEqual(stat['books'],3)
        with contextlib.closing(sqlite3.connect(self.state/'state.sqlite3')) as db, db:paths=[p[0] for p in db.execute('SELECT path FROM plan')]
        self.assertEqual(sum('Роулинг, Джоан Кэтлин' in p for p in paths),2);self.assertEqual(sum('Гарри Поттер (перевод Росмэн)' in p for p in paths),2);self.assertEqual(sum('Роулинг, Марджори' in p for p in paths),1)
    def test_diagnostics_and_backup(self):
        (self.src/'a.fb2').write_bytes(book());self.engine().run('analyze');short=self.root/'short.zip';diagnostic_export(self.state,short,'short');self.assertIn('plan.json',read_diagnostic(short));
        with zipfile.ZipFile(short) as z:self.assertNotIn('state.sqlite3',z.namelist());self.assertNotIn('books.csv',z.namelist())
        with self.assertRaises(ValueError):import_project(short,self.root/'rejected')
        archive=self.root/'backup.zip';diagnostic_export(self.state,archive,'backup');copy=self.root/'copy';self.assertEqual(import_project(archive,copy)['counts'],{'keep':1});self.assertTrue((copy/'state.sqlite3').exists())
    def test_multiple_archives_pipeline_and_md5(self):
        hashes=[]
        for k in range(3):
            p=self.src/f'{k}.zip'
            with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
                for i in range(4):z.writestr(f'{i}.fb2',book(title=f'Книга {k}-{i}',text=RUS*50+str(k)+str(i)))
            hashes.append(hashlib.md5(p.read_bytes()).hexdigest()+' *'+p.name)
        (self.src/'manifest.md5').write_text('\n'.join(hashes));events=[];result=self.engine(metrics=events.append).run('create');self.assertEqual(result['plan']['books'],12);self.assertEqual(result['verification']['issues'],0);self.assertTrue((self.state/'performance.csv').is_file())
        events=[];self.engine(metrics=events.append).run('analyze');self.assertEqual(max(e.get('new_done',0) for e in events),0)
    def test_original_profile_never_optimizes(self):
        raw=book(cover=img(1));(self.src/'a.fb2').write_bytes(raw);r=self.engine(limit=100_000,quality_profile='original').run('analyze');self.assertEqual(r['optimized'],0);self.assertFalse(r['feasible'])

if __name__=='__main__':unittest.main(verbosity=2)
