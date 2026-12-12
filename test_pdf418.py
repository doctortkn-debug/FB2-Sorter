import tempfile, unittest
from pathlib import Path
from reportlab.pdfbase import pdfmetrics
from export_formats417 import wrap_pdf_line, pdf_text
from reader41 import Book
from formats47 import PdfBook
from textconvert48 import normalized
from test_v41 import RAW

class Pdf418(unittest.TestCase):
    def test_hyphen_wrap(self):
        text='longword beta- x delta'
        width=pdfmetrics.stringWidth('longword beta-', 'Helvetica', 11)+0.1
        parts=wrap_pdf_line(text,'Helvetica',11,width)
        self.assertEqual(' '.join(parts),text)
        self.assertTrue(all(not p.endswith('-') for p in parts[:-1]))
        self.assertTrue(all(pdfmetrics.stringWidth(p,'Helvetica',11)<=width for p in parts))
    def test_pdf_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.fb2'; q=Path(d)/'test.pdf'
            p.write_bytes(RAW.replace(b'Text here.', ('Some words before a hyphen- and more words. '*150).encode()))
            original=p.read_bytes(); pdf_text(p,q)
            b=PdfBook(q)
            try: self.assertEqual(normalized(Book(p).text),normalized('\n'.join(b.text(i) for i in range(b.count))))
            finally: b.close()
            self.assertEqual(original,p.read_bytes())
