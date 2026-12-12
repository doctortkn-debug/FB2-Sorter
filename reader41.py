"""Read-only FB2 reader model; annotations live outside book files."""
import hashlib, sqlite3, zipfile, bisect, base64, io
from pathlib import Path
from lxml import etree as ET
MAX=64*1024**2

def read_payload(path):
    path=Path(path)
    if path.name.lower().endswith('.fb2.zip'):
        with zipfile.ZipFile(path) as z:
            items=[x for x in z.infolist() if not x.is_dir()]
            if len(items)!=1 or not items[0].filename.lower().endswith('.fb2') or items[0].file_size>MAX: raise ValueError('Нужен индивидуальный FB2.ZIP до 64 МиБ распакованного объёма')
            return z.read(items[0])
    if path.suffix.lower()!='.fb2' or path.stat().st_size>MAX: raise ValueError('Встроенное чтение: FB2 до 64 МиБ; используйте внешнюю программу')
    return path.read_bytes()

class Book:
    def __init__(self,path):
        raw=read_payload(path); self.id=hashlib.sha256(raw).hexdigest()
        root=ET.fromstring(raw,ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False))
        if root.getroottree().docinfo.doctype: raise ValueError('DTD не поддерживается')
        def tag(x): return ET.QName(x).localname if isinstance(x.tag,str) else ''
        parts=[]; self.toc=[]; pos=0
        self.styles=[]; self.links=[]; self.anchors={}; self.images=[]; self.binaries={}; self.tables=[]
        for node in root:
            if tag(node)=="binary" and node.get("id") and node.text:
                self.binaries[node.get("id")]=node.text
        def add(s):
            nonlocal pos
            if s: parts.append(s);pos+=len(s)
        def walk(x,depth=0):
            name=tag(x)
            if not name:return
            start=pos
            ident=x.get('id')
            if ident:self.anchors.setdefault(ident,pos)
            href=x.get('{http://www.w3.org/1999/xlink}href','')
            if name=='image' and href.startswith('#'):self.images.append((pos,href[1:]))
            if name=='table':
                rows=[]
                for row in x:
                    if tag(row)!='tr':continue
                    cells=[]
                    for cell in row:
                        if tag(cell) not in ('td','th'):continue
                        cells.append((''.join(cell.itertext()),tag(cell)=='th',cell.get('colspan','1'),cell.get('rowspan','1')))
                    rows.append(cells)
                self.tables.append((pos,rows))
            if name=='section':depth+=1
            if name=='title':
                title=' '.join(' '.join(x.itertext()).split())
                if title:self.toc.append((depth,title,pos))
            add(x.text)
            for c in x:
                walk(c,depth);add(c.tail)
            if name in ('strong','emphasis','strikethrough','sub','sup','title','subtitle','cite','poem','text-author','stanza','v','epigraph','table','th','td') and pos>start:self.styles.append((start,pos,name))
            if name=='a' and href.startswith('#') and pos>start:self.links.append((start,pos,href[1:]))
            if name in ('p','v','title','subtitle','empty-line','section','body','text-author'):add('\n\n')
        for b in root:
            if tag(b)=='body':walk(b)
        self.text=''.join(parts)
        if not self.text.strip():raise ValueError('Нет читаемого текста')
        self.starts=[0]; start=0
        while start+12000<len(self.text):
            end=self.text.rfind('\n',start+6000,start+12000)
            start=end+1 if end>=0 else start+12000;self.starts.append(start)
    def illustration(self,ident):
        from PIL import Image
        encoded=self.binaries[ident]
        if len(encoded)>24*1024**2:raise ValueError('Image exceeds size limit')
        data=base64.b64decode(''.join(encoded.split()),validate=True)
        with Image.open(io.BytesIO(data)) as im:
            if im.width*im.height>16000000:raise ValueError('Image exceeds pixel limit')
            im.thumbnail((1100,900));return im.convert('RGBA')
    def page(self,offset):return max(0,bisect.bisect_right(self.starts,max(0,min(offset,len(self.text)-1)))-1)
    def chunk(self,i):return self.text[self.starts[i]:self.starts[i+1] if i+1<len(self.starts) else len(self.text)]

class ReaderStore:
    def __init__(self,path):
        Path(path).parent.mkdir(parents=True,exist_ok=True);self.db=sqlite3.connect(path)
        self.db.executescript('CREATE TABLE IF NOT EXISTS position(profile TEXT,book TEXT,offset INTEGER,PRIMARY KEY(profile,book)); CREATE TABLE IF NOT EXISTS marks(id INTEGER PRIMARY KEY,profile TEXT,book TEXT,offset INTEGER,quote TEXT,note TEXT);')
        with self.db:
            self.db.execute('CREATE TABLE IF NOT EXISTS profiles(name TEXT PRIMARY KEY)')
            self.db.execute("INSERT OR IGNORE INTO profiles VALUES('Основной')")
            self.db.execute('INSERT OR IGNORE INTO profiles SELECT DISTINCT profile FROM position')
            self.db.execute('INSERT OR IGNORE INTO profiles SELECT DISTINCT profile FROM marks')
        self.db.executescript("""CREATE TABLE IF NOT EXISTS reader_books(book TEXT PRIMARY KEY,path TEXT NOT NULL); CREATE TABLE IF NOT EXISTS reader_activity(profile TEXT,book TEXT,last_open TEXT,PRIMARY KEY(profile,book)); CREATE TABLE IF NOT EXISTS reader_shelf(profile TEXT,book TEXT,favorite INTEGER DEFAULT 0,status TEXT DEFAULT '',PRIMARY KEY(profile,book)); CREATE TABLE IF NOT EXISTS reader_collections(profile TEXT,book TEXT,name TEXT,PRIMARY KEY(profile,book,name));""")
        self.db.execute('CREATE TABLE IF NOT EXISTS reader_appearance(profile TEXT PRIMARY KEY, settings TEXT NOT NULL)');self.db.commit()
    def appearance(self,p):
        import json
        row=self.db.execute('SELECT settings FROM reader_appearance WHERE profile=?',(p,)).fetchone()
        return json.loads(row[0]) if row else {}
    def save_appearance(self,p,settings):
        import json
        with self.db:self.db.execute('INSERT OR REPLACE INTO reader_appearance VALUES(?,?)',(p,json.dumps(settings,ensure_ascii=False)))
    def register(self,b,path):
        with self.db:self.db.execute('INSERT OR REPLACE INTO reader_books VALUES(?,?)',(b,str(path)))
    def edit_mark(self,p,b,i,n):
        with self.db:self.db.execute('UPDATE marks SET note=? WHERE profile=? AND book=? AND id=?',(n,p,b,i))
    def export_notes(self,p,b,path,lang='ru',pdf=False):
        with open(path,'x',encoding='utf-8') as f:
            f.write(('Reader notes' if lang=='en' else 'Читательские заметки')+'\n'+p+'\n'+b+'\n')
            for _,o,q,n in self.marks(p,b):f.write(f'\n{("Page" if lang=="en" else "Страница") if pdf else ("Offset" if lang=="en" else "Позиция")}: {o+1 if pdf else o}\n{q}\n{n}\n')
    def favorite(self,p,b):
        r=self.db.execute('SELECT favorite FROM reader_shelf WHERE profile=? AND book=?',(p,b)).fetchone();return bool(r and r[0])
    def set_favorite(self,p,b,value):
        with self.db:self.db.execute('INSERT INTO reader_shelf(profile,book,favorite) VALUES(?,?,?) ON CONFLICT(profile,book) DO UPDATE SET favorite=excluded.favorite',(p,b,int(value)))
    def read_status(self,p,b):
        r=self.db.execute('SELECT status FROM reader_shelf WHERE profile=? AND book=?',(p,b)).fetchone();return r[0] if r else ''
    def set_status(self,p,b,value):
        if value not in ('','reading','finished','planned'):raise ValueError('Invalid status')
        with self.db:self.db.execute('INSERT INTO reader_shelf(profile,book,status) VALUES(?,?,?) ON CONFLICT(profile,book) DO UPDATE SET status=excluded.status',(p,b,value))
    def collect(self,p,b,name):
        if not name.strip() or len(name)>200:raise ValueError('Invalid collection')
        with self.db:self.db.execute('INSERT OR IGNORE INTO reader_collections VALUES(?,?,?)',(p,b,name))
    def uncollect(self,p,b,name):
        with self.db:self.db.execute('DELETE FROM reader_collections WHERE profile=? AND book=? AND name=?',(p,b,name))
    def collections(self,p,b):return [r[0] for r in self.db.execute('SELECT name FROM reader_collections WHERE profile=? AND book=? ORDER BY name',(p,b))]
    def history(self,p):return self.db.execute('SELECT a.book,r.path,a.last_open FROM reader_activity a LEFT JOIN reader_books r ON r.book=a.book WHERE a.profile=? ORDER BY a.last_open DESC',(p,)).fetchall()
    def position(self,p,b):
        r=self.db.execute('SELECT offset FROM position WHERE profile=? AND book=?',(p,b)).fetchone();return r[0] if r else 0
    def save(self,p,b,o):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO position VALUES(?,?,?)',(p,b,o))
            self.db.execute("INSERT OR REPLACE INTO reader_activity VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",(p,b))
    def mark(self,p,b,o,q,n):
        with self.db:self.db.execute('INSERT INTO marks(profile,book,offset,quote,note) VALUES(?,?,?,?,?)',(p,b,o,q,n))
    def marks(self,p,b):return self.db.execute('SELECT id,offset,quote,note FROM marks WHERE profile=? AND book=? ORDER BY offset,id',(p,b)).fetchall()
    def delete(self,p,b,i):
        with self.db:self.db.execute('DELETE FROM marks WHERE profile=? AND book=? AND id=?',(p,b,i))
    def profiles(self):
        return [r[0] for r in self.db.execute('SELECT name FROM profiles ORDER BY name')]
    def add_profile(self,name):
        name=name.strip()
        if not name or len(name)>80:raise ValueError('Invalid profile name')
        with self.db:self.db.execute('INSERT OR IGNORE INTO profiles VALUES(?)',(name,))
    def close(self):self.db.close()
