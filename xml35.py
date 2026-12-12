"""Strict, loss-averse lexical recovery for legacy FB2. No recovery-mode parser.
Only targeted character escaping and explicit structural moves. No missing text is invented.
"""
import re, html.entities, hashlib
from lxml import etree as ET
from xml34 import decode, TOKEN, XML_ENTITIES, C0

# Cyrillic pseudo-tags are common in old plain-text conversions; paired unknown
# elements are preserved, not interpreted as prose. Never escape known markup.
KNOWN=set('FictionBook description title-info src-title-info document-info publish-info custom-info output genre author translator first-name middle-name last-name nickname home-page email id book-title annotation keywords date coverpage lang src-lang sequence program-used src-url src-ocr version history publisher city year isbn book-name body section title epigraph p empty-line subtitle poem stanza v text-author cite strong emphasis strikethrough sub sup code style a image binary table tr td th stylesheet'.split())
TEXT=set('p v subtitle text-author a strong emphasis strikethrough sub sup code style td th book-title first-name middle-name last-name nickname keywords'.split())
NAME=re.compile(r'</?([^\W\d][\w.:-]*)')
INLINE=set('strong emphasis strikethrough sub sup code style a'.split())
PARAGRAPH_PARENTS=set('body section title epigraph annotation cite history'.split())
ENTITY=re.compile(r'&(?:#(?:[0-9]+|x[0-9a-fA-F]+);|([\w.:-]+);)?')
SIMPLE_DTD=re.compile(r'<!DOCTYPE\s+(?:[\w.-]+:)?FictionBook\s*>',re.I)

def strict(raw):
    return ET.fromstring(raw,ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,huge_tree=True,strip_cdata=False,collect_ids=False))

def local(e):return ET.QName(e).localname if isinstance(e.tag,str) else ''

def digest_text(t):
    # Retain all non-binary textual runs, even whitespace and mixed content.
    return hashlib.sha256(''.join(t.xpath('//text()[not(ancestor::*[local-name()="binary"])]')).encode('utf8')).hexdigest()

def repair_legacy(raw,parse):
    s,_=decode(raw);events={}
    def add(k,n=1):events[k]=events.get(k,0)+n
    # Permit only an empty declaration, no entity declarations, external IDs or subset.
    if '<!DOCTYPE' in s.upper():
        s,n=SIMPLE_DTD.subn('',s,count=1)
        if n!=1 or '<!DOCTYPE' in s.upper() or '<!ENTITY' in s.upper():raise ValueError('Неоднозначный DTD')
        add('xml35_empty_dtd')
    if '<!ENTITY' in s.upper():raise ValueError('DTD entities forbidden')
    # Do not manufacture missing endings: truncated body is not recoverable.
    if not re.search(r'</(?:[\w.-]+:)?FictionBook\s*>\s*(?:<!--.*?-->\s*)?$',s,re.S):raise ValueError('Нет подтверждённого конца FB2')
    paired=set(re.findall(r'</([\w.:-]+)\s*>',s))
    stack=[];out=[];i=0
    def data(v):
        def entity(m):
            name=m.group(1)
            if m.group().startswith('&#') or name in XML_ENTITIES:return m.group()
            if name in html.entities.name2codepoint:
                add('xml35_html_entity');return '&#'+str(html.entities.name2codepoint[name])+';'
            # Keep unrecognized entity literally, rather than guessing its meaning.
            add('xml35_literal_amp');return '&amp;'+m.group()[1:]
        v=ENTITY.sub(entity,v)
        v,n=C0.subn(lambda m:chr(0x2400+ord(m.group())),v)
        if n:add('xml35_control_picture',n)
        return v
    while i<len(s):
        j=s.find('<',i)
        if j<0:out.append(data(s[i:]));break
        out.append(data(s[i:j]));i=j
        text_context=bool(stack and stack[-1].split(':')[-1] in TEXT and not any(x.split(':')[-1]=='binary' for x in stack))
        m=TOKEN.match(s,i)
        # A processing instruction must have a real name. Do not let malformed
        # literal '<?' swallow paragraphs up to some unrelated '?>'.
        if m and m.group().startswith('<?') and not re.match(r'<\?[^\W\d][\w.:-]*(?:\s|\?>)',m.group()):m=None
        if m:
            tok=m.group();nm=NAME.match(tok)
            if not nm:
                # preserve comments, processing instructions and CDATA verbatim
                out.append(tok);i=m.end();continue
            name=nm.group(1);tag=name.split(':')[-1];closing=tok.startswith('</');selfclose=tok.endswith('/>')
            if tag in KNOWN or name in paired or closing or selfclose or not text_context:
                if closing:
                    if not stack or stack[-1]!=name:
                        # Only adjust formatting tags or a final paragraph delimiter.
                        # Never delete chapter/body boundaries or text.
                        if name in stack and all(x.split(':')[-1] in INLINE|{'p'} for x in stack[stack.index(name)+1:]):
                            while stack[-1]!=name:
                                out.append('</'+stack.pop()+'>');add('xml35_close_formatting')
                        elif tag in INLINE and name not in stack:
                            add('xml35_orphan_formatting');i=m.end();continue
                        else:raise ValueError('Неоднозначная последовательность тегов')
                    stack.pop()
                elif not selfclose:stack.append(name)
                # Preserve attributes, only escape literal ampersands and < in quoted data.
                tok=re.sub(r'"[^"<>]*"|\'[^\'<>]*\'',lambda a:a.group()[0]+data(a.group()[1:-1])+a.group()[-1],tok)
                out.append(tok);i=m.end();continue
        nm=NAME.match(s,i);name=nm.group(1) if nm else '';tag=name.split(':')[-1]
        # Treat an unmatched Cyrillic opening pseudo-tag as literal prose only
        # inside an existing text element, never in metadata structure or binary.
        literal=(not nm and not s.startswith(('<!--','<![CDATA[','<!DOCTYPE','<!ENTITY','</'),i)) or (nm and not s.startswith('</',i) and tag not in KNOWN and name not in paired)
        # A mathematical expression such as p<1 may follow a literal '<p'.
        if text_context and re.match(r'<p<(?=[0-9.\s])',s[i:]):literal=True
        if text_context and literal:
            out.append('&lt;');add('xml35_literal_lt');i+=1;continue
        # Explicit malformed paragraph token immediately followed by a new tag.
        broken=re.match(r'</?p(?=\s*<)',s[i:])
        if broken:
            token=broken.group()
            if token=='</p' and stack and stack[-1]=='p':stack.pop()
            elif token=='<p' and stack and stack[-1].split(':')[-1] in ('section','body','title','cite','epigraph','annotation'):stack.append('p')
            else:raise ValueError('Неоднозначный тег абзаца')
            out.append(token+'>');add('xml35_paragraph_delimiter');i+=len(token);continue
        # Known broken legacy token '<p  text</p>': insert a delimiter,
        # retaining all spaces and prose. Do not touch attribute-like syntax.
        if stack and stack[-1].split(':')[-1] in PARAGRAPH_PARENTS and re.match(r'<p\s+[^<>=]',s[i:]):
            end=s.find('<',i+2);part=s[i+2:end] if end!=-1 else ''
            if part and '=' not in part and '>' not in part and s.startswith('</p>',end):
                out.append('<p>');stack.append('p');add('xml35_paragraph_delimiter');i+=2;continue
        # One exact class of malformed attribute: repeated '=' immediately
        # before a quoted value. Attributes, text and all other markup retained.
        end=s.find('>',i);frag=s[i:end+1] if end!=-1 and end-i<65536 else ''
        if frag and '<' not in frag[1:] and nm and tag in KNOWN:
            fixed_tag,n=re.subn(r'(\b[\w.:-]+\s*=)=(?=[\s]*[\"\'])',r'\1',frag)
            if n and TOKEN.fullmatch(fixed_tag):
                # Feed this repaired tag through the same lexer.
                s=s[:i]+fixed_tag+s[end+1:];add('xml35_duplicate_equals',n);continue
        raise ValueError('Неоднозначная XML-разметка')
    if stack:raise ValueError('Незакрытая структура FB2')
    fixed=''.join(out)
    # Prefix l is the conventional FB2 XLink prefix. Do not override an existing binding.
    for prefix in ('l','xlink'):
        if re.search(r'\b'+prefix+r':href\s*=',fixed) and not re.search(r'xmlns:'+prefix+r'\s*=',fixed):
            fixed,n=re.subn(r'(<(?:[\w.-]+:)?FictionBook)(?=\s|>)',r'\1 xmlns:'+prefix+'="http://www.w3.org/1999/xlink"',fixed,count=1)
            if n:add('xml35_xlink_namespace')
    fixed=re.sub(r'(<\?xml[^>]*?\bencoding\s*=\s*)["\'][^"\']+["\']',r'\1"UTF-8"',fixed,count=1,flags=re.I)
    result=fixed.encode('utf8');t=strict(result)
    if local(t)!='FictionBook' or t.getroottree().docinfo.doctype:raise ValueError('Не FB2')
    # Move an existing body out of description, or wrap existing root sections.
    # No text can be created or deleted; compare a multiset of exact text runs.
    if not any(local(e)=='body' for e in t):
        from collections import Counter
        def runs(root):return Counter(root.xpath('//text()[not(ancestor::*[local-name()="binary"])]'))
        before=runs(t);bodies=[e for e in t.iter() if local(e)=='body'];sections=[e for e in t if local(e)=='section']
        if len(bodies)==1 and not sections and all(local(a) in {'description','title-info','src-title-info','annotation','FictionBook'} for a in bodies[0].iterancestors()) and any(local(x)=='section' for x in bodies[0]):
            for e in bodies:
                if (e.tail or '').strip():raise ValueError('Текст рядом с перемещаемым body')
                pos=next((i for i,x in enumerate(t) if local(x)=='binary'),len(t));t.insert(pos,e)
            add('xml35_body_moved',len(bodies))
        elif sections and not bodies:
            ns=ET.QName(t).namespace;body=ET.Element('{'+ns+'}body' if ns else 'body');t.insert(t.index(sections[0]),body)
            for e in sections:body.append(e)
            add('xml35_sections_wrapped',len(sections))
        else:raise ValueError('Нет содержимого body')
        if runs(t)!=before:raise ValueError('Не сохранены текстовые фрагменты')
        result=ET.tostring(t,encoding='UTF-8',xml_declaration=True,pretty_print=False)
    if not events:raise ValueError('Нет однозначного исправления')
    check=parse(result)
    if not any(''.join(e.itertext()).strip() for e in check if local(e)=='body'):raise ValueError('Нет текста')
    return result,[{'kind':k,'count':v} for k,v in sorted(events.items())]
