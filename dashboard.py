"""Pure helpers for the single-screen dashboard."""
import time,os,ctypes,collections,json,zipfile
from pathlib import Path
from engine import EXCLUDED,GB,cluster_size,nearest
LABELS=dict(EXCLUDED);LABELS.update({'__no_genre__':'Без указания жанра','nsf':'Неизвестный жанр nsf','биографии и мемуары':'Биографии и мемуары (нестандартный код)','шпионский детектив':'Шпионский детектив (нестандартный код)'})
# Codes remain visible, including nonstandard codes, to avoid ambiguous genre mappings.
for row in '''sf|Фантастика (общая)
sf_fantasy|Фэнтези
sf_action|Боевая фантастика
sf_horror|Ужасы
sf_space|Космическая фантастика
sf_social|Социальная фантастика
sf_heroic|Героическая фантастика
sf_history|Альтернативная история
sf_humor|Юмористическая фантастика
sf_cyberpunk|Киберпанк
sf_detective|Фантастический детектив
sf_fantasy_city|Городское фэнтези
sf_postapocalyptic|Постапокалипсис
sf_mystic|Мистика
sf_epic|Эпическая фантастика
sf_su|Советская фантастика
sf_stimpank|Стимпанк
sf_technofantasy|Технофэнтези
sf_etc|Прочая фантастика
popadancy|Попаданцы
network_literature|Сетевая литература
fan_translation|Любительские переводы
prose|Проза
prose_contemporary|Современная проза
prose_classic|Классическая проза
prose_history|Историческая проза
prose_rus_classic|Русская классика
prose_su_classics|Советская классика
prose_military|Военная проза
prose_counter|Контркультура
prose_magic|Магический реализм
prose_abs|Абсурдистская проза
prose_game|Игровая проза
prose_neformatny|Неформатная проза
story|Рассказы
great_story|Повести
love|Любовные романы
love_sf|Любовная фантастика
love_contemporary|Современные любовные романы
love_short|Короткие любовные романы
love_erotica|Эротическая литература
love_history|Исторические любовные романы
love_detective|Любовные детективы
love_hard|Откровенные любовные романы
detective|Детективы
thriller|Триллеры
det_action|Детективные боевики
det_classic|Классические детективы
det_police|Полицейские детективы
det_history|Исторические детективы
det_crime|Криминальные детективы
det_espionage|Шпионские детективы
det_hard|Крутые детективы
det_irony|Иронические детективы
det_lady|Женские детективы
det_political|Политические детективы
det_maniac|Детективы о маньяках
det_artifact|Артефактные детективы
det_su|Советские детективы
det_other|Прочие детективы
sci_history|История
nonf_biography|Биографии и мемуары
nonf_publicism|Публицистика
nonfiction|Документальная литература
nonf_criticism|Литературная критика
military_special|Военная специальная литература
military_weapon|Вооружение и военная техника
military_history|Военная история
sci_psychology|Психология
sci_philosophy|Философия
sci_politics|Политология
sci_culture|Культурология
science|Наука
sci_religion|Религиоведение
sci_popular|Научно-популярная литература
sci_medicine|Медицина
sci_linguistic|Лингвистика
sci_philology|Филология
sci_pedagogy|Педагогика
sci_psychology_popular|Популярная психология
sci_juris|Юриспруденция
sci_tech|Технические науки
sci_biology|Биология
sci_medicine_alternative|Альтернативная медицина
sci_theories|Научные теории
sci_social_studies|Обществознание
sci_transport|Транспорт
sci_phys|Физика
sci_cosmos|Космонавтика и астрономия
sci_math|Математика
sci_geo|География
sci_economy|Экономические науки
sci_zoo|Зоология
sci_textbook|Научные учебники
sci_chem|Химия
sci_state|Государственное управление
sci_ecology|Экология
sci_botany|Ботаника
sci_oriental|Востоковедение
sci_radio|Радиотехника
sci_veterinary|Ветеринария
sci_build|Строительство
sci_metal|Металлургия
religion|Религия
religion_esoterics|Эзотерика
religion_self|Самосовершенствование
religion_christianity|Христианство
religion_orthodoxy|Православие
religion_budda|Буддизм
astrology|Астрология
religion_judaism|Иудаизм
religion_paganism|Язычество
religion_islam|Ислам
religion_catholicism|Католицизм
religion_protestantism|Протестантизм
religion_hinduism|Индуизм
home_health|Здоровье
home_cooking|Кулинария
home_sport|Спорт
home_sex|Секс и сексуальные отношения
home_crafts|Рукоделие
home_pets|Домашние животные
home|Дом и семья
home_garden|Сад и огород
home_diy|Сделай сам
home_entertain|Развлечения
family|Семейные отношения
auto_regulations|Автомобильные правила
home_collecting|Коллекционирование
popular_business|Популярная деловая литература
org_behavior|Организационное поведение
economics_ref|Экономические справочники
economics|Экономика
banking|Банковское дело
auto_business|Автомобильный бизнес
children|Детская литература
child_prose|Детская проза
child_adv|Детские приключения
child_tale|Детские сказки
child_sf|Детская фантастика
child_sf_fantasy|Детское фэнтези
child_education|Детская образовательная литература
child_verse|Детская поэзия
child_det|Детские детективы
child_classical|Детская классика
child_adv_animal|Детские приключения о животных
child_tale_russian_writers|Сказки русских писателей
child_tale_foreign_writers|Сказки зарубежных писателей
foreign_children|Зарубежная детская литература
child_sf_horror|Детские ужасы
child_det_children_detectives|Детские детективы с детьми-героями
child_det_animal_detectives|Детские детективы о животных
child_det_other|Прочие детские детективы
child_prose_history|Детская историческая проза
child_prose_humor|Детская юмористическая проза
child_prose_romantic|Детская романтическая проза
child_sf_space|Детская космическая фантастика
child_sf_hronoopera|Детская хроноопера
child_tale_rus|Русские детские сказки
child_dramaturgy|Детская драматургия
child_folklore|Детский фольклор
child_psychology|Детская психология
adventure|Приключения
adv_history|Исторические приключения
adv_geo|Географические приключения
adv_animal|Приключения о животных
adv_maritime|Морские приключения
adv_indian|Приключения об индейцах
adv_story|Приключенческие рассказы
adv_modern|Современные приключения
travel_notes|Путевые заметки
ref_encyc|Энциклопедии
ref_ref|Справочники
ref_guide|Руководства
reference|Справочная литература
geo_guides|Путеводители
tbg_higher|Учебники для вузов
tbg_school|Школьные учебники
tbg_secondary|Учебники для средних специальных заведений
ref_dict|Словари
poetry|Поэзия
humor|Юмор
humor_prose|Юмористическая проза
humor_verse|Юмористические стихи
humor_anecdote|Анекдоты
humor_satire|Сатира
aфоризмы|Афоризмы
aphorisms|Афоризмы
dramaturgy|Драматургия
drama|Драма
comedy|Комедия
tragedy|Трагедия
vaudeville|Водевиль
design|Дизайн
cine|Кинематограф
music|Музыка
art_criticism|Искусствоведение
theatre|Театр
architecture_book|Архитектура
screenplays|Сценарии
painting|Живопись
art_world_culture|Мировая художественная культура
other|Прочее
modern_tale|Современные сказки
epic|Эпос
antique_myths|Мифы и легенды
folk_tale|Народные сказки
antique|Старинная литература
antique_ant|Античная литература
antique_east|Древневосточная литература
antique_european|Старинная европейская литература
antique_russian|Древнерусская литература
foreign_antique|Зарубежная старинная литература
folklore|Фольклор
folk_songs|Народные песни
proverbs|Пословицы и поговорки
lyrics|Лирика
poem|Поэмы
song_poetry|Песенная поэзия
poetry_classical|Классическая поэзия
poetry_east|Восточная поэзия
poetry_for_classical|Зарубежная классическая поэзия
poetry_for_modern|Зарубежная современная поэзия
poetry_modern|Современная поэзия
poetry_rus_classical|Русская классическая поэзия
poetry_rus_modern|Современная русская поэзия
palindromes|Палиндромы
limerick|Лимерики
russian_fantasy|Русское фэнтези
asian_fantasy|Азиатское фэнтези
slavic_fantasy|Славянское фэнтези
historical_fantasy|Историческое фэнтези
adventure_fantasy|Приключенческое фэнтези
dark_fantasy|Тёмное фэнтези
fairy_fantasy|Сказочное фэнтези
fantasy_det|Детективное фэнтези
fantasy_alt_hist|Альтернативно-историческое фэнтези
everyday_fantasy|Бытовое фэнтези
magic_school|Магические академии
dystopian|Антиутопия
utopia|Утопия
hronoopera|Хроноопера
sf_industrial_magic|Индустриальная магия
foreign_sf|Зарубежная фантастика
foreign_prose|Зарубежная проза
literature_18|Литература XVIII века
literature_19|Литература XIX века
literature_20|Литература XX века
epistolary_fiction|Эпистолярная проза
gothic_novel|Готический роман
tale_chivalry|Рыцарский роман
thriller_mystery|Мистический триллер
nonf_military|Военная документалистика
nonf_biography_writers|Биографии писателей
nonf_biography_historical|Биографии исторических личностей
nonf_biography_military_figures|Биографии военных деятелей
nonf_biography_celebrities|Биографии знаменитостей
about_musicians|Биографии музыкантов
notes|Записки
equ_history|История техники
auto_biography|Автобиографии
drama_antique|Античная драматургия
sf_writing|Литература о написании фантастики
religion_rel|Религиозная литература'''.splitlines():
 k,v=row.split('|');LABELS[k]=v

def label(k):return LABELS.get(k,k or 'Без жанра')
def catalog_stats(cat,excluded):
    n=b=total_n=total_b=0
    for codes,count,size in cat.get('groups',[]):
        total_n+=count;total_b+=size
        if excluded.intersection(codes) or (not codes and "__no_genre__" in excluded):n+=count;b+=size
    return total_n,total_b,n,b

def read_catalog(path):
    counts=collections.defaultdict(lambda:[0,0]);codes=set()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.lower().endswith('.inp'):continue
            with z.open(name) as f:
                for raw in f:
                    p=raw.decode('utf-8-sig','replace').rstrip('\r\n').split('\x04')
                    if len(p)<12:continue
                    g=tuple(sorted(set(x.strip().casefold() for x in p[1].split(':') if x.strip())));codes.update(g)
                    if p[11].casefold()!='ru':continue
                    try:sz=int(p[6])
                    except ValueError:continue
                    counts[g][0]+=1;counts[g][1]+=sz
    return dict(name=str(path),codes=sorted(codes),groups=[[list(k),*v] for k,v in counts.items()])

def volume_info(path):
    import shutil
    p=nearest(Path(path).resolve());d=shutil.disk_usage(p);result=dict(total=d.total,free=d.free,cluster=cluster_size(p),fs='не определена',serial='')
    if os.name=='nt':
        fs=ctypes.create_unicode_buffer(256);name=ctypes.create_unicode_buffer(256);serial=ctypes.c_ulong();length=ctypes.c_ulong();flags=ctypes.c_ulong()
        if ctypes.windll.kernel32.GetVolumeInformationW(str(p.anchor),name,256,ctypes.byref(serial),ctypes.byref(length),ctypes.byref(flags),fs,256):result.update(fs=fs.value,serial=f'{serial.value:08X}',label=name.value)
    return result

def duration(sec):
    if sec is None or sec<0:return '—'
    sec=int(sec);d,sec=divmod(sec,86400);h,sec=divmod(sec,3600);m,s=divmod(sec,60)
    return (f'{d} д ' if d else '')+(f'{h} ч ' if h else '')+(f'{m} мин' if m or h or d else f'{s} с')

class Progress:
    def __init__(self):self.start=time.monotonic();self.phase='';self.samples=collections.deque();self.pause_start=None;self.paused=0;self.mode='create';self.n=self.total=0;self.stage_start=0;self.stage_rates={};self.stage_durations={}
    def active(self):return (self.pause_start or time.monotonic())-self.start-self.paused
    def pause(self,on):
        if on and self.pause_start is None:self.pause_start=time.monotonic()
        elif not on and self.pause_start is not None:self.paused+=time.monotonic()-self.pause_start;self.pause_start=None
    def update(self,phase,n,total):
        if phase!=self.phase:
            if self.phase:self.stage_durations[self.phase]=self.active()-self.stage_start
            self.phase=phase;self.samples.clear();self.stage_start=self.active()
        self.n,self.total=n,total;t=self.active();self.samples.append((t,n))
        while len(self.samples)>2 and t-self.samples[1][0]>60:self.samples.popleft()
    def rate(self):
        if len(self.samples)<2:return 0
        a,b=self.samples[0],self.samples[-1];return max(0,(b[1]-a[1])/max(.001,b[0]-a[0]))
    def remaining(self):
        r=self.rate();return max(0,self.total-self.n)/r if r>0 and self.total and self.samples[-1][0]-self.samples[0][0]>=2 else None
    def total_remaining(self):
        # Never extrapolate from arbitrary stage weights. Unmeasured future stages
        # are unknown; display the current-stage lower bound instead.
        eta=self.remaining()
        final=(self.mode=='verify' and self.phase.startswith('Проверка')) or (self.mode in ('analyze','replan') and self.phase.startswith('Планирование')) or (self.mode in ('create','update') and self.phase.startswith('Проверка'))
        if self.phase=='План готов' and self.mode in ('analyze','replan'):return 0,True
        return eta,final
    def overall(self):
        if self.mode=='verify':return min(100,self.n/self.total*100) if self.total else 0
        stages=[('Индекс INPX',0,4),('Подготовка',4,6),('Анализ книг',10,84 if self.mode in ('analyze','replan') else 55),('Планирование',94 if self.mode in ('analyze','replan') else 65,6 if self.mode in ('analyze','replan') else 5),('План готов',100 if self.mode in ('analyze','replan') else 70,0),('Запись',70,25),('Проверка',95,5)]
        for s,b,w in stages:
            if self.phase.startswith(s):return min(100,b+w*(min(1,self.n/self.total) if self.total else 0))
        return 0
