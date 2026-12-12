"""Catalog-only normalization; original FB2 metadata is never rewritten."""
import collections,csv,json,re,unicodedata
from pathlib import Path
from bibliographic import AUTHOR_ALIASES,AUTHOR_SOURCES,canonical_series,universe_path,editorial,known_work

def basic(s):
    s=unicodedata.normalize('NFC',str(s or '')).strip()
    s=re.sub(r'\s+',' ',s);s=re.sub(r'\s*,\s*',', ',s)
    return s

def author_key(s):
    s=basic(s).casefold()
    s=re.sub(r'\.(?=,|$)','',s);s=re.sub(r'\.\s*(?=\w\.)','.',s)
    return s

def series_display(s):
    s=basic(s);s=re.sub(r'\s*\(\s*',' (',s);s=re.sub(r'\s*\)',' )',s).replace(' )',')');s=re.sub(r'\s*\[\s*',' [',s);s=re.sub(r'\s*\]',']',s)
    s=re.sub(r'\s*:\s*',': ',s);s=re.sub(r'\s*\[(перевод[^\]]+)\]$',r' (\1)',s,flags=re.I);return s.strip()
def series_key(s):return series_display(s).casefold()
def title_key(s):return basic(s).casefold()
def number_key(s):
    s=basic(s).replace(',','.')
    if re.fullmatch(r'\d+(?:\.\d+)?',s):
        a,_,b=s.partition('.');return str(int(a))+('.'+b.rstrip('0') if b.rstrip('0') else '')
    return s

ROWLING='Роулинг, Джоан Кэтлин'
BUILTIN={x:ROWLING for x in ['Ролинг, Джоан Кэтлин','Роулинг, Джоан Кэтлинг','Роулинг, Джоанн Кэтлин','Роулинг, Джоанн Кетлин','Роулинг, Джоан','Роулинг, Джоанн','Роулинг, Джоан К.','Роулинг, Дж.К.','Роулинг., Джоан','Роулинг, Джоан Кэтлин']}
HP_SERIES={
 'гарри поттер (перевод росмэн)':'Гарри Поттер (перевод Росмэн)',
 'гарри поттер (перевод марии спивак)':'Гарри Поттер (перевод Марии Спивак)',
 'гарри поттер (перевод марии спивак) [pottermore]':'Гарри Поттер (перевод Марии Спивак)',
 'гарри поттер (перевод м.спивак)':'Гарри Поттер (перевод Марии Спивак)',
 'гарри поттер (перевод м. спивак)':'Гарри Поттер (перевод Марии Спивак)',
 'гарри поттер (народный перевод)':'Гарри Поттер (любительские переводы)',
 'гарри поттер (любительские переводы)':'Гарри Поттер (любительские переводы)',
}
def idx_author(s):
    a=[]
    for part in str(s or '').strip(':').split(':'):
        p=part.split(',');last=basic(p[0]);first=' '.join(x.strip() for x in p[1:] if x.strip());a.append(last+(', '+first if first else '') if last else first)
    return [x for x in a if x]

def edit1(a,b):
    if a==b:return True
    if abs(len(a)-len(b))>1 or min(len(a),len(b))<4:return False
    if len(a)==len(b):return sum(x!=y for x,y in zip(a,b))<=1 or any(a[:i]+a[i+1]+a[i]+a[i+2:]==b for i in range(len(a)-1))
    if len(a)>len(b):a,b=b,a
    i=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),len(a));return a[i:]==b[i+1:]

def close_name(a,b):
    # Only full names with recognizable surnames/first names; initials or pseudonyms
    # require the explicit alias dictionary, never edit-distance guesses alone.
    x=a.split(', ',1);y=b.split(', ',1)
    if len(x)!=2 or len(y)!=2:return False
    if not edit1(x[0],y[0]):return False
    u=x[1].split();v=y[1].split()
    if not u or not v or min(len(u[0]),len(v[0]))<4 or not edit1(u[0],v[0]):return False
    if len(u)>1 and len(v)>1 and any(not edit1(p,q) for p,q in zip(u[1:],v[1:])):return False
    # Allow only one component typo, or a missing patronymic; not two independent fuzzy matches.
    return x[0]==y[0] or u[0]==v[0]

class Normalizer:
    def __init__(self,db,rows,state,tick=lambda:None,multi_series=None,progress=lambda *args:None):
        self.db=db;self.state=Path(state);self.alias={};self.series_names={};self.no_series=collections.Counter();self.fills={};self.changes=collections.Counter();self.evidence_rows=[]
        displays=collections.defaultdict(collections.Counter);raw_counts=collections.Counter()
        # rows are (sqlite.Row) and metadata is read without modifying source records.
        for i,r in enumerate(rows):
            if i%2048==0:
                tick();progress(0*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Имена авторов')
            m=json.loads(r['meta'])
            for a in set(m.get('authors',[])+[m.get('author','')]):
                if a:displays[author_key(a)][basic(a)]+=1;raw_counts[author_key(a)]+=1
        self.alias={k:max(v,key=lambda s:(v[s],len(s),s)) for k,v in displays.items()}
        explicit=dict(BUILTIN);explicit.update(AUTHOR_ALIASES);extra=self.state/'author_aliases.json'
        if extra.exists():
            more=json.loads(extra.read_text(encoding='utf-8-sig'))
            if not isinstance(more,dict) or not all(isinstance(k,str) and isinstance(v,str) and k.strip() and v.strip() for k,v in more.items()):raise ValueError('author_aliases.json должен содержать объект: старое имя → новое имя')
            explicit.update(more)
        fixed={author_key(a):basic(b) for a,b in explicit.items()}
        for b in explicit.values():fixed.setdefault(author_key(b),basic(b))
        self.alias.update(fixed)
        self.evidence_rows.extend((a,b,0,"Справочник v3.4: "+AUTHOR_SOURCES.get(a,"Явное правило")) for a,b in fixed.items() if a in displays and author_key(b)!=a)
        # Strong evidence: same physical book in FB2 and INPX, same exact title, single author,
        # at least three distinct titles and no conflicting mapping. Only nearby names.
        evidence=collections.defaultdict(lambda:collections.defaultdict(set));all_targets=collections.defaultdict(set)
        query="""SELECT b.meta,i.data FROM books b JOIN idx i ON i.archive=lower(b.source) AND i.member=lower(substr(b.member,1,length(b.member)-4)) WHERE b.status='keep' AND b.source NOT LIKE '%/%' AND instr(b.source,char(92))=0 AND b.member NOT LIKE '%/%' AND instr(b.member,char(92))=0"""
        for i,(meta,index) in enumerate(db.execute(query)):
            if i%2048==0:
                tick();progress(1*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Сопоставление FB2 и INPX')
            m=json.loads(meta);ix=json.loads(index);aa=m.get('authors',[]);bb=idx_author(ix.get('authors',''))
            if len(aa)!=1 or len(bb)!=1 or not m.get('title') or title_key(m['title'])!=title_key(ix.get('title')):continue
            a,b=author_key(aa[0]),author_key(bb[0]);
            if not a or not b or a==b or a in fixed:continue
            all_targets[a].add(b)
            if close_name(a,b):
                e=evidence[a][b]
                if len(e)<12:e.add(title_key(m['title']))
                if b not in self.alias:self.alias[b]=basic(bb[0])
        for a,targets in evidence.items():
            if len(targets)!=1 or len(all_targets[a])!=1:continue
            b,titles=next(iter(targets.items()))
            if len(titles)<3:continue
            # Prefer more widely observed, or longer/more complete name; strict rank prevents loops.
            if (raw_counts[b],len(b),b)<=(raw_counts[a],len(a),a) and not (len(b)>len(a)+4 and raw_counts[b]>0):continue
            if b not in self.alias:continue
            self.alias[a]=self.alias[b];self.evidence_rows.append((a,self.alias[b],len(titles),'FB2 + INPX: совпадающие названия'))
        # Resolve chains only if they end unambiguously; explicit aliases take precedence.
        for a in list(self.alias):
            seen={a};v=self.alias[a]
            while author_key(v) in self.alias and author_key(v) not in seen:
                seen.add(author_key(v));nv=self.alias[author_key(v)]
                if nv==v:break
                v=nv
            self.alias[a]=v
        sdis=collections.defaultdict(collections.Counter);series_authors=collections.defaultdict(set)
        for i,r in enumerate(rows):
            if i%2048==0:
                tick();progress(2*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Названия серий')
            m=json.loads(r['meta']);a=self.author(m.get('author',''));s=m.get('series','')
            if s:
                sk=series_key(s);display=HP_SERIES.get(sk,series_display(s)) if a==ROWLING else series_display(s)
                display=canonical_series(display);sk=series_key(display);sdis[(a,sk)][display]+=1
                if len(series_authors[sk])<64:series_authors[sk].add(a)
        self.series_names={k:max(v,key=lambda s:(v[s],len(s),s)) for k,v in sdis.items()}
        # Common editorial/category series are not reliable evidence for assigning an
        # otherwise unlabelled book to a literary cycle. Existing explicit labels remain.
        generic={'рассказы','повести','романы','компиляция','повести и рассказы','рассказы и повести','сборник','сборники','антология','антологии','избранное','избранные произведения','иностранная литература','литературная классика','классика','издательская серия','публицистика','стихи','поэзия'}
        self.generic_series={k:len(v) for k,v in series_authors.items() if k in generic or (len(v)>=12 and not (universe_path(k) or multi_series and multi_series(k)))}
        self.generic_series.update({k:len(series_authors.get(k,())) for k in generic if k in series_authors})
        # Inference only for exact author/title/translator identities with unique cycle and number.
        # Never infer a translation-specific cycle for a book with unknown translator unless its
        # existing series has the same normalized translation label.
        needed=set();candidates={}
        for i,r in enumerate(rows):
            if i%2048==0:
                tick();progress(3*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Поиск неполных сведений о циклах')
            m=json.loads(r['meta']);k=self.work_key(m)
            if k and (not m.get('series') or not m.get('num')):needed.add(k)
        for i,r in enumerate(rows):
            if i%2048==0:
                tick();progress(4*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Сопоставление произведений')
            m=json.loads(r['meta']);k=self.work_key(m)
            if k not in needed or not m.get('series'):continue
            a=self.author(m.get('author',''));s=self.series(a,m['series']);n=number_key(m.get('num',''))
            if not s or series_key(s) in self.generic_series:continue
            if not m.get('translators') and any(x in series_key(s) for x in ('перевод','translation')):continue
            if n=='0':n='' # common INPX marker for unspecified number; don't invent a prequel
            old=candidates.get(k)
            if old is None:candidates[k]=(s,n)
            elif old is False:continue
            elif old[0]!=s or old[1] and n and old[1]!=n:candidates[k]=False
            elif not old[1] and n:candidates[k]=(s,n)
        self.fills={k:v for k,v in candidates.items() if v};self.has_series=set()
        for i,r in enumerate(rows):
            if i%2048==0:
                tick();progress(5*len(rows)+min(i,len(rows)),max(1,9*len(rows)),'Структура авторских каталогов')
            m=json.loads(r['meta']);a=self.author(m.get('author',''));s=self.series(a,m.get('series',''));fill=self.fills.get(self.work_key(m));kw=known_work(a,m.get('title',''))
            if s or fill or kw:self.has_series.add(a)
            else:self.no_series[a]+=1
        progress(7*len(rows),max(1,9*len(rows)),'Нормализация завершена')
    def author(self,a):return self.alias.get(author_key(a),basic(a))
    def series(self,a,s):
        if not s:return ''
        v=HP_SERIES.get(series_key(s),series_display(s)) if a==ROWLING else series_display(s)
        v=canonical_series(v)
        if editorial(a,v):return ''
        return self.series_names.get((a,series_key(v)),v)
    def work_key(self,m):
        t=title_key(m.get('title',''));aa=m.get('authors',[])
        if not aa or len(t)<8:return None
        return (tuple(sorted(author_key(self.author(a)) for a in aa)),t,tuple(sorted(author_key(x) for x in m.get('translators',[]))))
    def apply(self,m,record=False):
        n=dict(m);a=self.author(m.get('author',''));n['author']=a;n['authors']=[self.author(x) for x in m.get('authors',[])];n['series']=self.series(a,m.get('series',''));n['num']=number_key(m.get('num',''))
        fill=self.fills.get(self.work_key(m))
        if fill and (not n['series'] or n['series']==fill[0]):
            if not n['series']:n['series']=fill[0]
            if not n['num']:n['num']=fill[1]
        kw=known_work(a,m.get('title',''))
        if kw and (not n['series'] or n['series']=='Гарри Поттер' or n['series'].startswith('Гарри Поттер (') or n['series']=="'Гарри"):
            if not n['series'] or n['series']=="'Гарри":n['series']=kw[0]
            n['num']=kw[1]
        if not n['series'] and editorial(a,m.get('series','')):n['num']=''
        n['_flat']=not n['series'] and a not in self.has_series
        if record:
            for k in ('author','series','num'):
                if n[k]!=m.get(k,''):self.changes[(k,m.get(k,''),n[k])]+=1
        return n
    def report(self):
        with (self.state/'normalization.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Поле','Было','Стало','Книг']);w.writerows((*k,v) for k,v in sorted(self.changes.items()))
        with (self.state/'author_evidence.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Вариант','Имя','Различных названий (до 12)','Основание']);w.writerows(self.evidence_rows)
        with (self.state/'editorial_series.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Название (нормализованный ключ)','Разных авторов (до 64)','Правило']);w.writerows((k,v,'Не используется для автоматического восстановления серии; существующие метаданные сохранены') for k,v in sorted(self.generic_series.items()))
        return dict(authors=sum(v for k,v in self.changes.items() if k[0]=='author'),series=sum(v for k,v in self.changes.items() if k[0]=='series'),numbers=sum(v for k,v in self.changes.items() if k[0]=='num'),rules=len(self.changes),editorial_candidates=len(self.generic_series))
