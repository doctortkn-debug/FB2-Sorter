"""Offline conservative language classification using two body-text samples."""
import re

WORDS={
 'ru':'''и в во не что он на я с со как это к ко но а то все всё она так его от за по из у же вы ты мы они был была было были быть для до или если уже только еще ещё который которая которые когда где почему чтобы потому меня тебя себя мне тебе ему ей их о об обо этот эта эти того там здесь сейчас очень нет да есть можно нельзя мой твой свой потом ничего никто чем такой такая тоже даже между над под при после перед без человек люди который которую котором сказал сказала говорил говорить потому что-нибудь когда-нибудь здесь туда оттуда теперь опять раньше долго быстро вместе ничего-нибудь почему-то словно будто чтобы-нибудь который-то всё-таки совсем никогда всегда''',
 'uk':'''і й та що це він вона вони його її їх як але чи для від до коли який яка які було бути немає цього тому щоб також лише вже ще дуже зараз тут мене тебе собі свій свої між над під після перед без є їй йому мені тобі тоді тепер десь звідки куди чому тому що-небудь тому-то людина розповів сказала сказав говорити життя тільки-но навіть нехай ніби ні ніхто нічого зовсім завжди ніколи український''',
 'be':'''і ў што гэта ён яна яны яго яе іх як але ці для ад да калі які якая якія было быць няма гэтага таму каб таксама толькі ўжо яшчэ вельмі цяпер тут мяне цябе сабе свой свае між над пад пасля перад без ёсць ёй яму мне табе тады куды чаму няхай быццам ні ніхто нічога зусім заўсёды ніколі чалавек людзі сказаў сказала гаварыў гаварыць жыццё раней разам зноў нешта хтосьці беларуская''',
 'bg':'''и в не че той тя те това тези този със към за от на по но или ако когато който която които беше бяха съм сме сте са няма има като така много още вече само също него нея тях аз ти ние вие също така после преди понеже защото трябва може може би нещо нищо някой никой някъде къде какво кой коя какъв дали всеки всяка всичко всички никога винаги отново тъй рече каза казах казва говори човек хора една един едно след през дори щом такава такъв толкова колкото веднага щеше ще би бях бъдат бъде бъдеш бъдем били остана време живот живее''',
 'sr':'''и је су сам смо сте није нису да се што који која које он она они њега њих њој један једна како али када сада овде зашто зато тако био била били бити неће хоће могу може треба нешто ништа неко нико сви све увек никада човек људи рекао рекла говорио живот после пре''',
 'mk':'''и е се сум сме сте не што тој таа тие тоа овој оваа овие со кон од на по но или ако кога кој која кои беше беа бевме нема има како така многу уште веќе само исто него неа нив јас ти ние вие затоа бидејќи треба може нешто ништо некој никој некаде каде зошто секој секоја сите никогаш секогаш повторно рече кажа човек луѓе една еден едно пред после дури ќе би бев биде бидат живот време''',
}
WORDS={k:set(v.split()) for k,v in WORDS.items()}
EXCLUSIVE={k:v-set().union(*(w for j,w in WORDS.items() if j!=k)) for k,v in WORDS.items()}
MARKERS={'uk':set('іїєґ'), 'be':set('ў'), 'sr':set('ђјљњћџ'), 'mk':set('ѓќѕјљњџ')}
RU_CODES={'ru','rus','ru-ru','russian','русский','рус','рус.'}
def lang_code(s):return (s or '').strip().casefold().replace('_','-')
def russian_metadata(s):return lang_code(s) in RU_CODES

def one(s):
    words=re.findall(r'[^\W\d_]+',s.casefold());letters=[c for c in s.casefold() if c.isalpha()]
    if len(words)<60 or len(letters)<250:return 'unknown'
    cy=sum('а'<=c<='я' or c in 'ёіїєґўђјљњћџѓќѕ' for c in letters)/len(letters)
    if cy<.10:return 'latin'
    if cy<.70:return 'unknown'
    # Count both repeated function words and language-specific evidence. A single exotic
    # word or letter is never sufficient. Shared words cannot dominate the score.
    counts={k:sum(w in v for w in words) for k,v in WORDS.items()}
    uniq={k:sum(w in v for w in words) for k,v in EXCLUSIVE.items()}
    distinct={k:len(set(words)&v) for k,v in EXCLUSIVE.items()}
    marks={k:sum(c in v for c in letters) for k,v in MARKERS.items()}
    scores={k:counts[k]*.25+uniq[k]*1.5+min(12,distinct[k])*1.4 for k in WORDS}
    for k,m in marks.items():scores[k]+=min(25,m*1.2)
    order=sorted(scores,key=scores.get,reverse=True);a,b=order[:2]
    if a=='ru':
        if uniq[a]>=8 and distinct[a]>=4 and scores[a]>=scores[b]*1.40+4:return a
    else:
        # Require strong affirmative evidence of one foreign language, not absence of Russian.
        # Belarusian/Ukrainian distinctive characters can be strong evidence with function words.
        strong=uniq[a]>=8 and distinct[a]>=4 or (marks.get(a,0)>=8 and uniq[a]>=4 and distinct[a]>=3)
        if strong and scores[a]>=scores[b]*1.40+5 and scores[a]>=scores['ru']*1.65+6:return a
    return 'unknown'

def classify_text(s,metadata=''):
    samples=[s[int(len(s)*f)-1250:int(len(s)*f)+1250] for f in (.4,.6)] if len(s)>5000 else [s]
    r=[one(x) for x in samples]
    if len(set(r))!=1 or r[0]=='unknown':return 'unknown'
    if r[0]=='ru':return 'ru'
    # Mixed text: if strong Russian paragraphs occur elsewhere, retain it. This is only
    # a guard against false exclusion, not a third sample used to exclude a book.
    # Limit scanning to candidate books, and stop at the first strong Russian passage.
    if len(s)>5000:
        for i in sorted({int(max(0,len(s)-2500)*f/8) for f in range(9)}):
            if one(s[i:i+2500])=='ru':return 'unknown'
    return 'foreign'
