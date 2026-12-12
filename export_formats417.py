"""Deterministic export transformations, with text-only interformat conversion."""
from pathlib import Path
import tempfile, os
from reader41 import Book, read_payload
from engine import parse, validate_binaries, zip_book
from formats47 import EpubBook, PdfBook
from textconvert48 import convert_text, normalized
FORMATS=('FB2','FB2.ZIP','EPUB','PDF')
def kind(p):
    n=str(p).lower()
    return 'FB2.ZIP' if n.endswith('.fb2.zip') else Path(n).suffix[1:].upper()
def rename(rel,fmt):
    old=kind(rel)
    return rel[:-len(old)]+fmt.lower() if old!=fmt else rel

def wrap_pdf_line(line, name, size, width):
    """Keep explicit word-final hyphens away from physical line breaks.

    PDF text extractors can mistake them for discretionary hyphenation.
    Do not alter the original text or relax the round-trip check.
    """
    from reportlab.lib.utils import simpleSplit
    parts = simpleSplit(line, name, size, width) or ['']
    # Reflow a hyphen-ending word with the next line, cascading as needed.
    from reportlab.pdfbase import pdfmetrics
    i = 0
    while i < len(parts)-1:
        if parts[i].endswith('-'):
            prefix, sep, word = parts[i].rpartition(' ')
            if not sep:
                i += 1
                continue  # impossible to move without a blank line; verifier decides
            parts[i] = prefix
            parts[i+1] = word + ' ' + parts[i+1]
        # If moving a word overfilled the next line, reflow the remainder.
        if pdfmetrics.stringWidth(parts[i+1], name, size) > width:
            rest = simpleSplit(' '.join(parts[i+1:]), name, size, width)
            parts[i+1:] = rest
        i += 1
    return parts


def pdf_text(source,target):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    candidates=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    font=next((p for p in candidates if p.is_file()),None)
    if font is None:raise ValueError('Unicode font unavailable / Нет Unicode-шрифта Arial или DejaVu Sans')
    name='ExportUnicode';pdfmetrics.registerFont(TTFont(name,str(font)))
    text=EpubBook(source).text if kind(source)=='EPUB' else Book(source).text
    if not text.strip():raise ValueError('Empty text / Пустой текст')
    c=canvas.Canvas(str(target),pagesize=A4,invariant=1);c.setTitle(source.stem);w,h=A4;y=h-45;c.setFont(name,11)
    for line in text.splitlines():
        for part in wrap_pdf_line(line,name,11,w-80):
            if pdfmetrics.stringWidth(part,name,11)>w-80:raise ValueError('Overlong line / Слишком длинная строка')
            if y<45:c.showPage();c.setFont(name,11);y=h-45
            c.drawString(40,y,part);y-=15
    c.save()
    b=PdfBook(target)
    try: actual='\n'.join(b.text(i) for i in range(b.count))
    finally:b.close()
    if normalized(actual)!=normalized(text):raise ValueError('PDF extracted text mismatch / Текст PDF не совпал')

def transform(p,fmt,level):
    old=kind(p)
    if old in ('FB2','FB2.ZIP') and fmt in ('FB2','FB2.ZIP','REPACK'):
        raw=read_payload(p);validate_binaries(parse(raw));return raw if fmt=='FB2' else zip_book(raw,level)
    with tempfile.TemporaryDirectory(prefix='fb2export417-') as d:
        dest=Path(d)/('book.'+('fb2' if fmt=='FB2.ZIP' else fmt.lower()))
        if fmt=='PDF':pdf_text(p,dest)
        else:convert_text(p,dest,deterministic=True)
        data=dest.read_bytes()
        return zip_book(data,level) if fmt=='FB2.ZIP' else data
