import tempfile,unittest,zipfile,hashlib
from pathlib import Path
from formats47 import EpubBook,PdfBook,sha
from reader41 import ReaderStore
from PIL import Image

class TestFormats(unittest.TestCase):
    def epub(self,p,href='chapter.xhtml'):
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('mimetype','application/epub+zip')
            z.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OEBPS/book.opf"/></rootfiles></container>')
            z.writestr('OEBPS/book.opf',f'<package><metadata><title>Test</title></metadata><manifest><item id="a" href="{href}"/></manifest><spine><itemref idref="a"/></spine></package>')
            z.writestr('OEBPS/chapter.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Chapter</h1><p>Hello <em>world</em>.</p><script>bad()</script></body></html>')
    def test_epub(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.epub';self.epub(p);h=sha(p);b=EpubBook(p);self.assertIn('Hello world.',b.text);self.assertNotIn('bad()',b.text);self.assertEqual(b.toc[0][1],'Chapter');self.assertEqual(b.metadata['title'],['Test']);self.assertEqual(h,sha(p))
    def test_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.epub';self.epub(p,'../../outside.xhtml')
            with self.assertRaises(ValueError):EpubBook(p)
    def test_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.pdf';im=Image.new('RGB',(200,300),'white');im.save(p,save_all=True,append_images=[im]);h=sha(p);b=PdfBook(p)
            try:
                self.assertEqual(b.count,2);self.assertGreater(b.render(1).height,0);self.assertEqual(b.text(0),'');db=ReaderStore(Path(d)/'r.db');db.save('a',b.id,1);db.mark('a',b.id,1,'','test');db.close();db=ReaderStore(Path(d)/'r.db');self.assertEqual(db.position('a',b.id),1);self.assertEqual(db.marks('a',b.id)[0][-1],'test');db.close()
            finally:b.close()
            self.assertEqual(h,sha(p))
    def test_invalid_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.pdf';p.write_bytes(b'bad')
            with self.assertRaises(Exception):PdfBook(p)
if __name__=='__main__':unittest.main()
