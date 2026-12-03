"""منصة أفلام إلكترونية.

Members browse and search films (by name, category, genre), read their details, cast, ratings and
members' opinions, watch a film on their own, or book seats in a «سينما بارتي» screening with a
cinema seat map. The admin adds, edits and deletes films, actors, categories and parties.
The whole backend is in this file: settings, database, helpers and routes.

    python app.py      # creates database.db on the first run and starts the site

The admin account is created automatically:  admin@gmail.com / 12345
"""
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, g
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import urlparse, parse_qs
import sqlite3
import secrets
import uuid
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads')

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'films-platform-change-this-secret-key')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024      # posters and photos up to 5 MB
DATABASE = os.environ.get('DATABASE_PATH', os.path.join(BASE_DIR, 'database.db'))

SITE = {'name': 'منصة أفلام إلكترونية', 'short_name': 'منصة أفلام', 'tagline': 'شاهد · قيّم · احضر سينما بارتي'}

ADMIN_EMAIL = 'admin@gmail.com'
ADMIN_PASSWORD = '12345'
PASSWORD_MIN = 6
MAX_SEATS_PER_MEMBER = 6          # seats one member can hold in one party
IMAGE_TYPES = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

GENRES = {
    'action': 'أكشن', 'drama': 'دراما', 'comedy': 'كوميديا', 'scifi': 'خيال علمي', 'animation': 'رسوم متحركة',
    'romance': 'رومانسي', 'thriller': 'إثارة وتشويق', 'horror': 'رعب', 'adventure': 'مغامرات', 'family': 'عائلي',
}
CATEGORY_ICONS = {
    'fa-mosque': 'عربي', 'fa-flag-usa': 'إنجليزي', 'fa-dragon': 'أنمي', 'fa-pizza-slice': 'إيطالي',
    'fa-om': 'هندي', 'fa-yin-yang': 'كوري', 'fa-wine-glass-alt': 'فرنسي', 'fa-moon': 'تركي',
    'fa-film': 'عام', 'fa-globe': 'عالمي', 'fa-child': 'أطفال', 'fa-video': 'وثائقي',
}
SORTS = {'latest': 'الأحدث إضافة', 'top': 'الأعلى تقييمًا', 'year': 'سنة الإنتاج', 'views': 'الأكثر مشاهدة'}
ARABIC_MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو',
                 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
ARABIC_DAYS = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
ROW_LETTERS = 'ABCDEFGHIJKL'

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    icon TEXT NOT NULL DEFAULT 'fa-film',
    description TEXT,
    created_at TEXT NOT NULL
);

-- «الأفلام»: name, description (summary), image (poster) and the film itself (watch link).
CREATE TABLE IF NOT EXISTS films (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    original_title TEXT,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    genre TEXT NOT NULL,
    year INTEGER NOT NULL,
    duration_min INTEGER NOT NULL,
    summary TEXT NOT NULL,
    poster TEXT,
    trailer_url TEXT,
    watch_url TEXT,
    views INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS actors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    nationality TEXT,
    birth_year INTEGER,
    bio TEXT,
    photo TEXT,
    created_at TEXT NOT NULL
);

-- An actor's works: which films they are in, and their role.
CREATE TABLE IF NOT EXISTS film_actors (
    film_id INTEGER NOT NULL REFERENCES films(id) ON DELETE CASCADE,
    actor_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
    role_name TEXT,
    PRIMARY KEY (film_id, actor_id)
);

-- Members' ratings and opinions (one per member per film), and replies between members.
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    film_id INTEGER NOT NULL REFERENCES films(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (film_id, user_id)
);

CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watchlist (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    film_id INTEGER NOT NULL REFERENCES films(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    PRIMARY KEY (user_id, film_id)
);

-- «سينما بارتي»: a screening in a hall with a seat map (rows × seats per row).
CREATE TABLE IF NOT EXISTS parties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    film_id INTEGER NOT NULL REFERENCES films(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    hall TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    seat_rows INTEGER NOT NULL DEFAULT 6,
    seats_per_row INTEGER NOT NULL DEFAULT 10,
    note TEXT,
    created_at TEXT NOT NULL
);

-- One row per booked seat; a seat can only be booked once in a party.
CREATE TABLE IF NOT EXISTS party_seats (
    party_id INTEGER NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
    seat TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    booked_at TEXT NOT NULL,
    PRIMARY KEY (party_id, seat)
);
'''

# Sample content added on the very first run. Summaries are short descriptions written for this
# platform; the admin can edit everything.
SAMPLE_CATEGORIES = [
    ('عربي', 'fa-mosque', 'أفلام مصرية وعربية من كل الأجيال.'),
    ('إنجليزي', 'fa-flag-usa', 'أفلام هوليوود والسينما البريطانية.'),
    ('أنمي', 'fa-dragon', 'أفلام الرسوم المتحركة اليابانية.'),
    ('إيطالي', 'fa-pizza-slice', 'كلاسيكيات وأفلام السينما الإيطالية.'),
    ('هندي', 'fa-om', 'أفلام بوليوود بالرقص والدراما.'),
    ('كوري', 'fa-yin-yang', 'السينما الكورية وجوائزها العالمية.'),
    ('فرنسي', 'fa-wine-glass-alt', 'أفلام فرنسية رومانسية وفنية.'),
    ('تركي', 'fa-moon', 'دراما وأفلام تركية.'),
]
# (title, original title, category index, genre, year, minutes, summary, watch url, [(actor, role)])
SAMPLE_FILMS = [
    ('الفيل الأزرق', None, 0, 'thriller', 2014, 170,
     'طبيب نفسي يرجع لشغله في مستشفى العباسية، ويلاقي نفسه قدام صديق قديم متهم بجريمة غامضة، وكل ما يقرب من الحقيقة يدخل في متاهة أغرب.',
     None, [('كريم عبد العزيز', 'د. يحيى'), ('نيللي كريم', 'لبنى'), ('خالد الصاوي', 'شريف')]),
    ('الجزيرة', None, 0, 'action', 2007, 150,
     'حكاية صراع على النفوذ في جزيرة بصعيد مصر، وشاب بيكبر لحد ما يبقى الكبير اللي الكل بيخاف منه.',
     None, [('أحمد السقا', 'منصور الحفني'), ('هند صبري', 'كريمة'), ('خالد الصاوي', 'رشدي')]),
    ('عسل أسود', None, 0, 'comedy', 2010, 125,
     'مصري عاش سنين برة بيرجع بلده بجواز سفر مصري بس، وبيكتشف مصر من جديد بكل حلوها ومرّها في مواقف كوميدية.',
     None, [('أحمد حلمي', 'مصري')]),
    ('بين النجوم', 'Interstellar', 1, 'scifi', 2014, 169,
     'الأرض بتموت، ومجموعة رواد فضاء بيعدّوا ثقب دودي بحثًا عن كوكب جديد للبشرية، وبيواجهوا الزمن نفسه.',
     None, [('ماثيو ماكونهي', 'كوبر'), ('آن هاثاواي', 'أميليا براند')]),
    ('استهلال', 'Inception', 1, 'scifi', 2010, 148,
     'لص محترف بيسرق الأسرار من جوّه الأحلام، وبيتطلب منه المرة دي العكس: يزرع فكرة في عقل حد.',
     None, [('ليوناردو دي كابريو', 'كوب'), ('توم هاردي', 'إيمز')]),
    ('فارس الظلام', 'The Dark Knight', 1, 'action', 2008, 152,
     'باتمان بيواجه الجوكر، المجرم اللي عايز يثبت إن أي حد ممكن يتحول للفوضى لو اتضغط كفاية.',
     None, [('كريستيان بيل', 'بروس وين / باتمان'), ('هيث ليدجر', 'الجوكر')]),
    ('تايتانيك', 'Titanic', 1, 'romance', 1997, 195,
     'قصة حب بين شاب فقير وبنت من طبقة غنية على متن السفينة الشهيرة في رحلتها الأولى والأخيرة.',
     None, [('ليوناردو دي كابريو', 'جاك'), ('كيت وينسلت', 'روز')]),
    ('الأرنب الكبير', 'Big Buck Bunny', 1, 'animation', 2008, 10,
     'فيلم قصير مفتوح المصدر عن أرنب طيب بيقرر يرد على ثلاث قوارض بيضايقوا حيوانات الغابة. متاح للمشاهدة كاملًا على المنصة.',
     'https://www.youtube.com/watch?v=aqz-KE-bpKQ', []),
    ('سينتل', 'Sintel', 1, 'adventure', 2010, 15,
     'فيلم قصير مفتوح المصدر عن بنت بتلف العالم تدوّر على تنين صغير ربّته. متاح للمشاهدة كاملًا على المنصة.',
     'https://www.youtube.com/watch?v=eRsGyueVLvQ', []),
    ('المخطوفة', 'Spirited Away', 2, 'animation', 2001, 125,
     'بنت صغيرة بتدخل عالم سحري للأرواح، ولازم تشتغل في حمّام عجيب علشان تنقذ أهلها وترجع لعالمها.',
     None, []),
    ('اسمك', 'Your Name', 2, 'romance', 2016, 106,
     'شاب من طوكيو وبنت من الريف بيصحوا يلاقوا نفسهم بيتبادلوا الأجساد، وبيبدأوا يدوروا على بعض.',
     None, []),
    ('الحياة جميلة', 'La vita è bella', 3, 'drama', 1997, 116,
     'أب بيحوّل أصعب أيام الحرب للعبة علشان يحمي ابنه الصغير من القسوة اللي حواليهم.',
     None, [('روبيرتو بينيني', 'جويدو')]),
    ('سينما باراديسو', 'Nuovo Cinema Paradiso', 3, 'drama', 1988, 155,
     'مخرج مشهور بيرجع لقريته ويفتكر صداقته مع عامل تشغيل الأفلام في السينما الصغيرة اللي حبّب له الفن.',
     None, [('فيليب نواريه', 'ألفريدو')]),
    ('3 أغبياء', '3 Idiots', 4, 'comedy', 2009, 170,
     'صديقين بيدوروا على زميلهم القديم اللي غيّر نظرتهم للتعليم والنجاح أيام كلية الهندسة.',
     None, [('عامر خان', 'رانشو')]),
    ('طفيلي', 'Parasite', 5, 'thriller', 2019, 132,
     'عائلة فقيرة بتتسلل واحد ورا التاني للشغل في بيت عائلة غنية، لحد ما الأمور تخرج عن السيطرة.',
     None, [('سونغ كانغ هو', 'كي تيك')]),
    ('أميلي', 'Amélie', 6, 'romance', 2001, 122,
     'جرسونة خجولة في باريس بتقرر تساعد اللي حواليها في السر وتغيّر حياتهم بلمسات صغيرة.',
     None, [('أودري توتو', 'أميلي')]),
    ('معجزة في الزنزانة 7', '7. Koğuştaki Mucize', 7, 'drama', 2019, 132,
     'أب عنده إعاقة ذهنية بيتسجن ظلم، وبنته الصغيرة وزمايله في الزنزانة بيحاولوا يثبتوا براءته.',
     None, [('آراس بولوت إينيملي', 'ميمو')]),
]
SAMPLE_ACTOR_INFO = {
    'كريم عبد العزيز': ('مصر', 1975), 'نيللي كريم': ('مصر', 1974), 'خالد الصاوي': ('مصر', 1963),
    'أحمد السقا': ('مصر', 1973), 'هند صبري': ('تونس', 1979), 'أحمد حلمي': ('مصر', 1969),
    'ماثيو ماكونهي': ('الولايات المتحدة', 1969), 'آن هاثاواي': ('الولايات المتحدة', 1982),
    'ليوناردو دي كابريو': ('الولايات المتحدة', 1974), 'توم هاردي': ('المملكة المتحدة', 1977),
    'كريستيان بيل': ('المملكة المتحدة', 1974), 'هيث ليدجر': ('أستراليا', 1979), 'كيت وينسلت': ('المملكة المتحدة', 1975),
    'روبيرتو بينيني': ('إيطاليا', 1952), 'فيليب نواريه': ('فرنسا', 1930), 'عامر خان': ('الهند', 1965),
    'سونغ كانغ هو': ('كوريا الجنوبية', 1967), 'أودري توتو': ('فرنسا', 1976), 'آراس بولوت إينيملي': ('تركيا', 1990),
}
# (film index, title, hall, days from today, hour)
SAMPLE_PARTIES = [
    (3, 'ليلة الخيال العلمي: بين النجوم', 'القاعة 1 · IMAX', 3, 20),
    (0, 'سهرة التشويق المصري', 'القاعة 2', 6, 21),
    (9, 'يوم الأنمي العائلي', 'القاعة 3 · عائلي', 10, 17),
]


def get_db():
    """One connection per request, closed at the end of the request."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    db = get_db()
    cursor = db.execute(sql, args)
    db.commit()
    return cursor


def count(sql, args=()):
    return get_db().execute(sql, args).fetchone()[0]


def now_text():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def init_db():
    """Create the tables and the admin account. On the very first run also add sample content."""
    first_run = not os.path.exists(DATABASE)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.executescript(SCHEMA)
    if not db.execute('SELECT 1 FROM users WHERE email = ?', (ADMIN_EMAIL,)).fetchone():
        db.execute('INSERT INTO users (name, email, password_hash, is_admin, created_at) VALUES (?, ?, ?, 1, ?)',
                   ('إدارة المنصة', ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD), now_text()))
    if first_run:
        category_ids = [db.execute('INSERT INTO categories (name, icon, description, created_at) VALUES (?, ?, ?, ?)',
                                   (name, icon, description, now_text())).lastrowid
                        for name, icon, description in SAMPLE_CATEGORIES]
        actor_ids = {}
        for name, (nationality, born) in SAMPLE_ACTOR_INFO.items():
            actor_ids[name] = db.execute('INSERT INTO actors (name, nationality, birth_year, created_at) VALUES (?, ?, ?, ?)',
                                         (name, nationality, born, now_text())).lastrowid
        film_ids = []
        for title, original, cat, genre, year, minutes, summary, watch_url, cast in SAMPLE_FILMS:
            film_id = db.execute('''INSERT INTO films (title, original_title, category_id, genre, year, duration_min,
                                                       summary, watch_url, created_at)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                                 (title, original, category_ids[cat], genre, year, minutes, summary, watch_url,
                                  now_text())).lastrowid
            film_ids.append(film_id)
            for actor, role in cast:
                db.execute('INSERT INTO film_actors (film_id, actor_id, role_name) VALUES (?, ?, ?)',
                           (film_id, actor_ids[actor], role))
        for film_index, title, hall, days, hour in SAMPLE_PARTIES:
            starts = (datetime.now() + timedelta(days=days)).strftime(f'%Y-%m-%d {hour:02d}:00')
            db.execute('''INSERT INTO parties (film_id, title, hall, starts_at, seat_rows, seats_per_row, created_at)
                          VALUES (?, ?, ?, ?, 6, 10, ?)''', (film_ids[film_index], title, hall, starts, now_text()))
    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def form_values(*keys):
    return {key: request.form.get(key, '').strip() for key in keys}


def flash_errors(errors):
    for message in errors:
        flash(message, 'error')


def save_image(file):
    """Save an uploaded picture in static/uploads. Returns (filename, error)."""
    if not file or not file.filename:
        return None, None
    extension = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if extension not in IMAGE_TYPES:
        return None, 'الصورة لازم تكون PNG أو JPG أو WEBP أو GIF.'
    filename = f'{uuid.uuid4().hex}.{extension}'
    file.save(os.path.join(UPLOAD_DIR, filename))
    return filename, None


def delete_image(filename):
    if filename:
        path = os.path.join(UPLOAD_DIR, os.path.basename(filename))
        if os.path.isfile(path):
            os.remove(path)


def parse_moment(text):
    try:
        return datetime.strptime((text or '')[:16].replace('T', ' '), '%Y-%m-%d %H:%M')
    except ValueError:
        return None


def seat_labels(party):
    """All seat codes of a party: A1 … F10."""
    return [f'{ROW_LETTERS[row]}{number}' for row in range(party['seat_rows'])
            for number in range(1, party['seats_per_row'] + 1)]


def booked_seats(party_id):
    return {row['seat']: row['user_id'] for row in query('SELECT seat, user_id FROM party_seats WHERE party_id = ?', (party_id,))}


# ---------------------------------------------------------------------------
# Login, roles and CSRF
# ---------------------------------------------------------------------------

def current_user():
    if 'user' not in g:
        user_id = session.get('user_id')
        g.user = query('SELECT * FROM users WHERE id = ?', (user_id,), one=True) if user_id else None
    return g.user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash('سجّل دخولك الأول عشان تكمّل.', 'error')
            return redirect(url_for('login', next=request.path))
        return view(*args, **kwargs)
    return wrapped


def member_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user()['is_admin']:
            flash('الخاصية دي للأعضاء. حساب الإدارة بيدير المنصة من لوحة التحكم.', 'error')
            return redirect(url_for('admin_dashboard'))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user()['is_admin']:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(16)
    return session['csrf_token']


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
def check_csrf():
    if request.method == 'POST':
        token = session.get('csrf_token')
        if not token or request.form.get('csrf_token') != token:
            abort(400)


# ---------------------------------------------------------------------------
# Template filters and values
# ---------------------------------------------------------------------------

@app.template_filter('nice_date')
def nice_date(value):
    moment = parse_moment(value) or parse_moment((value or '')[:10] + ' 00:00')
    return f'{moment.day} {ARABIC_MONTHS[moment.month - 1]} {moment.year}' if moment else ''


@app.template_filter('show_time')
def show_time(value):
    """'2026-12-01 20:00' → 'الثلاثاء 1 ديسمبر · 8:00 م'."""
    moment = parse_moment(value)
    if not moment:
        return value or ''
    clock = f'{(moment.hour - 1) % 12 + 1}:{moment.minute:02d} {"ص" if moment.hour < 12 else "م"}'
    return f'{ARABIC_DAYS[moment.weekday()]} {moment.day} {ARABIC_MONTHS[moment.month - 1]} · {clock}'


@app.template_filter('duration')
def duration(minutes):
    minutes = int(minutes or 0)
    if minutes < 60:
        return f'{minutes} دقيقة'
    hours, rest = divmod(minutes, 60)
    return f'{hours} س {rest} د' if rest else f'{hours} ساعة'


@app.template_filter('time_ago')
def time_ago(value):
    moment = parse_moment(value)
    if not moment:
        return ''
    seconds = (datetime.now() - moment).total_seconds()
    if seconds < 60:
        return 'دلوقتي'
    if seconds < 3600:
        return f'من {int(seconds // 60)} دقيقة'
    if seconds < 86400:
        return f'من {int(seconds // 3600)} ساعة'
    return nice_date(value)


@app.template_filter('initials')
def initials(name):
    words = (name or '').split()
    return ''.join(word[0] for word in words[:2]) or '؟'


@app.template_filter('first_name')
def first_name(name):
    words = (name or '').split()
    return words[0] if words else ''


@app.template_filter('video_embed')
def video_embed(url):
    """YouTube / Vimeo link → embeddable player URL, or None for other links."""
    try:
        parts = urlparse(url or '')
    except ValueError:
        return None
    host = parts.netloc.lower().removeprefix('www.').removeprefix('m.')
    video_id = None
    if host == 'youtu.be':
        video_id = parts.path.strip('/').split('/')[0]
    elif host in ('youtube.com', 'youtube-nocookie.com'):
        if parts.path == '/watch':
            video_id = parse_qs(parts.query).get('v', [''])[0]
        elif parts.path.startswith(('/shorts/', '/embed/', '/live/')):
            video_id = parts.path.split('/')[2]
    elif host in ('vimeo.com', 'player.vimeo.com'):
        number = parts.path.strip('/').split('/')[-1]
        if number.isdigit():
            return f'https://player.vimeo.com/video/{number}'
    if video_id and re.fullmatch(r'[A-Za-z0-9_-]{6,20}', video_id):
        return f'https://www.youtube-nocookie.com/embed/{video_id}'
    return None


@app.context_processor
def template_values():
    return {'current_user': current_user(), 'SITE': SITE, 'GENRES': GENRES, 'CATEGORY_ICONS': CATEGORY_ICONS,
            'SORTS': SORTS, 'year_now': datetime.now().year, 'now_text': now_text(),
            'nav_categories': query('SELECT id, name, icon FROM categories ORDER BY id')}


FILMS_SQL = '''SELECT f.*, c.name AS category_name, c.icon AS category_icon,
                      ROUND(AVG(r.rating), 1) AS avg_rating, COUNT(r.id) AS reviews_count
               FROM films f LEFT JOIN categories c ON c.id = f.category_id
               LEFT JOIN reviews r ON r.film_id = f.id'''
PARTIES_SQL = '''SELECT p.*, f.title AS film_title, f.poster, f.genre, f.duration_min, f.id AS film_id,
                        (SELECT COUNT(*) FROM party_seats s WHERE s.party_id = p.id) AS booked,
                        p.seat_rows * p.seats_per_row AS capacity
                 FROM parties p JOIN films f ON f.id = p.film_id'''


def film_or_404(film_id):
    film = query(FILMS_SQL + ' WHERE f.id = ? GROUP BY f.id', (film_id,), one=True)
    if film is None or film['id'] is None:
        abort(404)
    return film


# ---------------------------------------------------------------------------
# Public pages: home, browse films, film details, actors, categories, parties
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template(
        'index/index.html',
        featured=query(FILMS_SQL + ' GROUP BY f.id ORDER BY (f.watch_url IS NOT NULL) DESC, avg_rating DESC, f.id LIMIT 1', one=True),
        latest=query(FILMS_SQL + ' GROUP BY f.id ORDER BY f.id DESC LIMIT 8'),
        top=query(FILMS_SQL + ' GROUP BY f.id HAVING reviews_count > 0 ORDER BY avg_rating DESC, reviews_count DESC LIMIT 6'),
        strip=query(FILMS_SQL + ' GROUP BY f.id ORDER BY f.year DESC LIMIT 12'),
        categories=query('''SELECT c.*, COUNT(f.id) AS films_count FROM categories c
                            LEFT JOIN films f ON f.category_id = c.id GROUP BY c.id ORDER BY c.id'''),
        parties=query(PARTIES_SQL + ' WHERE p.starts_at >= ? ORDER BY p.starts_at LIMIT 3', (now_text()[:16],)),
        actors=query('''SELECT a.*, COUNT(fa.film_id) AS works FROM actors a LEFT JOIN film_actors fa ON fa.actor_id = a.id
                        GROUP BY a.id ORDER BY works DESC, a.name LIMIT 8'''),
        reviews=query('''SELECT r.*, u.name, f.title AS film_title, f.id AS film_id FROM reviews r
                         JOIN users u ON u.id = r.user_id JOIN films f ON f.id = r.film_id
                         ORDER BY r.id DESC LIMIT 3'''),
        stats={'films': count('SELECT COUNT(*) FROM films'), 'actors': count('SELECT COUNT(*) FROM actors'),
               'members': count('SELECT COUNT(*) FROM users WHERE is_admin = 0'),
               'reviews': count('SELECT COUNT(*) FROM reviews')},
    )


@app.route('/favicon.ico')
def favicon():
    return redirect(url_for('static', filename='img/logo.svg'))


@app.route('/about')
def about():
    return render_template('about/about.html')


@app.route('/films')
def films():
    q = request.args.get('q', '').strip()
    category_id = request.args.get('category', type=int)
    genre = request.args.get('genre', '')
    sort = request.args.get('sort', 'latest')
    sql, args = FILMS_SQL + ' WHERE 1 = 1', []
    if q:
        sql += ' AND (f.title LIKE ? OR f.original_title LIKE ? OR f.summary LIKE ?)'
        args += [f'%{q}%'] * 3
    if category_id:
        sql += ' AND f.category_id = ?'
        args.append(category_id)
    if genre in GENRES:
        sql += ' AND f.genre = ?'
        args.append(genre)
    order = {'top': 'avg_rating IS NULL, avg_rating DESC, reviews_count DESC', 'year': 'f.year DESC',
             'views': 'f.views DESC'}.get(sort, 'f.id DESC')
    category = query('SELECT * FROM categories WHERE id = ?', (category_id,), one=True) if category_id else None
    return render_template('films/films.html', films=query(sql + ' GROUP BY f.id ORDER BY ' + order, args),
                           q=q, category=category, category_id=category_id, genre=genre, sort=sort,
                           categories=query('SELECT * FROM categories ORDER BY id'))


@app.route('/films/<int:film_id>')
def film(film_id):
    item = film_or_404(film_id)
    me = current_user()
    reviews = query('''SELECT r.*, u.name FROM reviews r JOIN users u ON u.id = r.user_id
                       WHERE r.film_id = ? ORDER BY r.id DESC''', (film_id,))
    replies = {}
    for row in query('''SELECT p.*, u.name, u.is_admin FROM replies p JOIN users u ON u.id = p.user_id
                        JOIN reviews r ON r.id = p.review_id WHERE r.film_id = ? ORDER BY p.id''', (film_id,)):
        replies.setdefault(row['review_id'], []).append(row)
    stars = {n: 0 for n in range(1, 6)}
    for row in reviews:
        stars[row['rating']] += 1
    return render_template(
        'film/film.html', film=item, reviews=reviews, replies=replies, star_counts=stars,
        cast=query('''SELECT a.*, fa.role_name FROM film_actors fa JOIN actors a ON a.id = fa.actor_id
                      WHERE fa.film_id = ? ORDER BY a.name''', (film_id,)),
        parties=query(PARTIES_SQL + ' WHERE p.film_id = ? AND p.starts_at >= ? ORDER BY p.starts_at', (film_id, now_text()[:16])),
        related=query(FILMS_SQL + ' WHERE f.id != ? AND (f.category_id = ? OR f.genre = ?) GROUP BY f.id ORDER BY RANDOM() LIMIT 4',
                      (film_id, item['category_id'] or 0, item['genre'])),
        my_review=query('SELECT * FROM reviews WHERE film_id = ? AND user_id = ?', (film_id, me['id']), one=True) if me else None,
        in_list=bool(me and query('SELECT 1 FROM watchlist WHERE user_id = ? AND film_id = ?', (me['id'], film_id), one=True)),
    )


@app.route('/actors')
def actors():
    q = request.args.get('q', '').strip()
    sql, args = '''SELECT a.*, COUNT(fa.film_id) AS works FROM actors a LEFT JOIN film_actors fa ON fa.actor_id = a.id''', []
    if q:
        sql += ' WHERE a.name LIKE ? OR a.nationality LIKE ?'
        args += [f'%{q}%'] * 2
    return render_template('actors/actors.html', actors=query(sql + ' GROUP BY a.id ORDER BY a.name', args), q=q)


@app.route('/actors/<int:actor_id>')
def actor(actor_id):
    item = query('SELECT * FROM actors WHERE id = ?', (actor_id,), one=True) or abort(404)
    works = query(FILMS_SQL.replace('FROM films f', 'FROM film_actors fa JOIN films f ON f.id = fa.film_id')
                  .replace('SELECT f.*,', 'SELECT f.*, fa.role_name,') + ' WHERE fa.actor_id = ? GROUP BY f.id ORDER BY f.year DESC',
                  (actor_id,))
    return render_template('actor/actor.html', actor=item, works=works)


@app.route('/parties')
def parties():
    return render_template('parties/parties.html',
                           upcoming=query(PARTIES_SQL + ' WHERE p.starts_at >= ? ORDER BY p.starts_at', (now_text()[:16],)),
                           past=query(PARTIES_SQL + ' WHERE p.starts_at < ? ORDER BY p.starts_at DESC LIMIT 6', (now_text()[:16],)))


@app.route('/parties/<int:party_id>', methods=['GET', 'POST'])
def party(party_id):
    item = query(PARTIES_SQL + ' WHERE p.id = ?', (party_id,), one=True) or abort(404)
    is_past = item['starts_at'] < now_text()[:16]
    me = current_user()
    if request.method == 'POST':
        if me is None:
            flash('سجّل دخولك الأول علشان تحجز.', 'error')
            return redirect(url_for('login', next=request.path))
        if me['is_admin']:
            abort(403)
        wanted = list(dict.fromkeys(request.form.getlist('seat')))
        booked = booked_seats(party_id)
        mine = [seat for seat, owner in booked.items() if owner == me['id']]
        valid = set(seat_labels(item))
        error = None
        if is_past:
            error = 'الحفلة دي بدأت أو خلصت.'
        elif not wanted:
            error = 'اختار كرسي واحد على الأقل من الخريطة.'
        elif any(seat not in valid for seat in wanted):
            error = 'في كرسي مش موجود في القاعة.'
        elif len(mine) + len(wanted) > MAX_SEATS_PER_MEMBER:
            error = f'تقدر تحجز {MAX_SEATS_PER_MEMBER} كراسي بالكتير في الحفلة الواحدة (معاك {len(mine)}).'
        elif any(seat in booked for seat in wanted):
            error = 'في كرسي اتحجز من شوية، اختار كراسي تانية.'
        if error:
            flash(error, 'error')
        else:
            try:
                db = get_db()
                with db:
                    db.executemany('INSERT INTO party_seats (party_id, seat, user_id, booked_at) VALUES (?, ?, ?, ?)',
                                   [(party_id, seat, me['id'], now_text()) for seat in wanted])
                flash(f'اتحجزت الكراسي {"، ".join(wanted)}! التذكرة في «مساحتي».', 'success')
                return redirect(url_for('party', party_id=party_id) + '#ticket')
            except sqlite3.IntegrityError:
                flash('في كرسي اتحجز في نفس اللحظة، اختار تاني.', 'error')
        return redirect(url_for('party', party_id=party_id))
    booked = booked_seats(party_id)
    rows = [(ROW_LETTERS[row], [f'{ROW_LETTERS[row]}{n}' for n in range(1, item['seats_per_row'] + 1)])
            for row in range(item['seat_rows'])]
    my_seats = sorted([seat for seat, owner in booked.items() if me and owner == me['id']], key=lambda s: (s[0], int(s[1:])))
    return render_template('party/party.html', party=item, rows=rows, booked=booked, my_seats=my_seats, is_past=is_past,
                           max_seats=MAX_SEATS_PER_MEMBER)


@app.route('/parties/<int:party_id>/cancel', methods=['POST'])
@member_required
def party_cancel(party_id):
    item = query('SELECT * FROM parties WHERE id = ?', (party_id,), one=True) or abort(404)
    if item['starts_at'] < now_text()[:16]:
        flash('مينفعش تلغي بعد ما الحفلة بدأت.', 'error')
    else:
        removed = execute('DELETE FROM party_seats WHERE party_id = ? AND user_id = ?', (party_id, current_user()['id'])).rowcount
        flash('اتلغى حجزك.' if removed else 'ملكش حجز في الحفلة دي.', 'success' if removed else 'error')
    return redirect(request.form.get('back') if (request.form.get('back') or '').startswith('/') and not request.form.get('back').startswith('//')
                    else url_for('party', party_id=party_id))


# ---------------------------------------------------------------------------
# Members: watching, my list, reviews and replies
# ---------------------------------------------------------------------------

@app.route('/films/<int:film_id>/watch')
@login_required
def watch(film_id):
    item = film_or_404(film_id)
    if item['watch_url']:
        execute('UPDATE films SET views = views + 1 WHERE id = ?', (film_id,))
    up_next = query(FILMS_SQL + ' WHERE f.id != ? GROUP BY f.id ORDER BY (f.watch_url IS NOT NULL) DESC, RANDOM() LIMIT 4', (film_id,))
    return render_template('watch/watch.html', film=item, up_next=up_next)


@app.route('/films/<int:film_id>/watchlist', methods=['POST'])
@member_required
def toggle_watchlist(film_id):
    film_or_404(film_id)
    me = current_user()
    if query('SELECT 1 FROM watchlist WHERE user_id = ? AND film_id = ?', (me['id'], film_id), one=True):
        execute('DELETE FROM watchlist WHERE user_id = ? AND film_id = ?', (me['id'], film_id))
        flash('اتشال من قائمتي.', 'success')
    else:
        execute('INSERT INTO watchlist (user_id, film_id, added_at) VALUES (?, ?, ?)', (me['id'], film_id, now_text()))
        flash('اتضاف لقائمتي.', 'success')
    back = request.form.get('back', '')
    return redirect(back if back.startswith('/') and not back.startswith('//') else url_for('film', film_id=film_id))


@app.route('/films/<int:film_id>/review', methods=['POST'])
@member_required
def add_review(film_id):
    film_or_404(film_id)
    me = current_user()
    rating = request.form.get('rating', type=int) or 0
    body = request.form.get('body', '').strip()
    if not 1 <= rating <= 5:
        flash('اختار تقييمك بالنجوم.', 'error')
    elif not 3 <= len(body) <= 1000:
        flash('اكتب رأيك (من 3 لـ 1000 حرف).', 'error')
    else:
        old = query('SELECT id FROM reviews WHERE film_id = ? AND user_id = ?', (film_id, me['id']), one=True)
        if old:
            execute('UPDATE reviews SET rating = ?, body = ?, created_at = ? WHERE id = ?', (rating, body, now_text(), old['id']))
            flash('اتعدّل رأيك.', 'success')
        else:
            execute('INSERT INTO reviews (film_id, user_id, rating, body, created_at) VALUES (?, ?, ?, ?, ?)',
                    (film_id, me['id'], rating, body, now_text()))
            flash('شكرًا! رأيك ظهر للأعضاء.', 'success')
    return redirect(url_for('film', film_id=film_id) + '#reviews')


@app.route('/reviews/<int:review_id>/reply', methods=['POST'])
@login_required
def add_reply(review_id):
    review = query('SELECT * FROM reviews WHERE id = ?', (review_id,), one=True) or abort(404)
    body = request.form.get('body', '').strip()
    if not 2 <= len(body) <= 500:
        flash('اكتب ردّك (من 2 لـ 500 حرف).', 'error')
    else:
        execute('INSERT INTO replies (review_id, user_id, body, created_at) VALUES (?, ?, ?, ?)',
                (review_id, current_user()['id'], body, now_text()))
        flash('اتنشر ردّك.', 'success')
    return redirect(url_for('film', film_id=review['film_id']) + f'#review-{review_id}')


@app.route('/reviews/<int:review_id>/delete', methods=['POST'])
@login_required
def delete_review(review_id):
    review = query('SELECT * FROM reviews WHERE id = ?', (review_id,), one=True) or abort(404)
    me = current_user()
    if review['user_id'] != me['id'] and not me['is_admin']:
        abort(403)
    execute('DELETE FROM reviews WHERE id = ?', (review_id,))      # its replies go with it
    flash('اتحذف الرأي.', 'success')
    return redirect(url_for('film', film_id=review['film_id']) + '#reviews')


@app.route('/replies/<int:reply_id>/delete', methods=['POST'])
@login_required
def delete_reply(reply_id):
    reply = query('''SELECT p.*, r.film_id FROM replies p JOIN reviews r ON r.id = p.review_id WHERE p.id = ?''',
                  (reply_id,), one=True) or abort(404)
    me = current_user()
    if reply['user_id'] != me['id'] and not me['is_admin']:
        abort(403)
    execute('DELETE FROM replies WHERE id = ?', (reply_id,))
    flash('اتحذف الرد.', 'success')
    return redirect(url_for('film', film_id=reply['film_id']) + f'#review-{reply["review_id"]}')


@app.route('/me')
@member_required
def my_space():
    me = current_user()
    tickets = query(PARTIES_SQL.replace('FROM parties p', 'FROM parties p JOIN party_seats ps ON ps.party_id = p.id AND ps.user_id = ?')
                    .replace('SELECT p.*,', "SELECT p.*, GROUP_CONCAT(ps.seat, '، ') AS my_seats, COUNT(ps.seat) AS my_count,")
                    + ' GROUP BY p.id ORDER BY p.starts_at DESC', (me['id'],))
    return render_template(
        'my_space/my_space.html', tickets=tickets,
        watchlist=query(FILMS_SQL.replace('FROM films f', 'FROM watchlist w JOIN films f ON f.id = w.film_id')
                        + ' WHERE w.user_id = ? GROUP BY f.id ORDER BY w.added_at DESC', (me['id'],)),
        my_reviews=query('''SELECT r.*, f.title AS film_title, (SELECT COUNT(*) FROM replies p WHERE p.review_id = r.id) AS replies_count
                            FROM reviews r JOIN films f ON f.id = r.film_id WHERE r.user_id = ? ORDER BY r.id DESC''', (me['id'],)),
    )


# ---------------------------------------------------------------------------
# Register and login
# ---------------------------------------------------------------------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user():
        return redirect(url_for('index'))
    form = form_values('name', 'email')
    if request.method == 'POST':
        password = request.form.get('password', '')
        errors = []
        if not 3 <= len(form['name']) <= 60:
            errors.append('اكتب اسمك (من 3 لـ 60 حرف).')
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', form['email']):
            errors.append('الإيميل مش صحيح.')
        elif query('SELECT 1 FROM users WHERE email = ?', (form['email'],), one=True):
            errors.append('الإيميل ده متسجّل قبل كده.')
        if len(password) < PASSWORD_MIN:
            errors.append(f'كلمة المرور {PASSWORD_MIN} حروف على الأقل.')
        elif password != request.form.get('confirm', ''):
            errors.append('كلمتين المرور مش زي بعض.')
        if errors:
            flash_errors(errors)
        else:
            cursor = execute('INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)',
                             (form['name'], form['email'].lower(), generate_password_hash(password), now_text()))
            session.clear()
            session['user_id'] = cursor.lastrowid
            flash(f'أهلاً بيك يا {first_name(form["name"])}! 🍿 استمتع بالأفلام.', 'success')
            return redirect(url_for('films'))
    return render_template('register/register.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(url_for('index'))
    email = request.form.get('email', '').strip()
    if request.method == 'POST':
        user = query('SELECT * FROM users WHERE email = ?', (email,), one=True)
        if user and check_password_hash(user['password_hash'], request.form.get('password', '')):
            session.clear()
            session['user_id'] = user['id']
            flash(f'أهلاً يا {first_name(user["name"])}!', 'success')
            if user['is_admin']:
                return redirect(url_for('admin_dashboard'))
            next_page = request.args.get('next', '')
            if next_page.startswith('/') and not next_page.startswith('//'):
                return redirect(next_page)
            return redirect(url_for('films'))
        flash('الإيميل أو كلمة المرور غلط.', 'error')
    return render_template('login/login.html', email=email)


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('سجّلت خروجك. نشوفك في الفيلم الجاي!', 'success')
    return redirect(url_for('index'))


# ---------------------------------------------------------------------------
# Admin: dashboard, films, actors, categories, parties, members
# ---------------------------------------------------------------------------

@app.route('/admin')
@admin_required
def admin_dashboard():
    return render_template(
        'admin_dashboard/admin_dashboard.html',
        stats={'films': count('SELECT COUNT(*) FROM films'), 'actors': count('SELECT COUNT(*) FROM actors'),
               'members': count('SELECT COUNT(*) FROM users WHERE is_admin = 0'),
               'reviews': count('SELECT COUNT(*) FROM reviews'), 'views': count('SELECT COALESCE(SUM(views), 0) FROM films'),
               'seats': count('SELECT COUNT(*) FROM party_seats')},
        top_viewed=query(FILMS_SQL + ' GROUP BY f.id ORDER BY f.views DESC LIMIT 5'),
        top_rated=query(FILMS_SQL + ' GROUP BY f.id HAVING reviews_count > 0 ORDER BY avg_rating DESC LIMIT 5'),
        parties=query(PARTIES_SQL + ' WHERE p.starts_at >= ? ORDER BY p.starts_at LIMIT 4', (now_text()[:16],)),
        latest_reviews=query('''SELECT r.*, u.name, f.title AS film_title FROM reviews r JOIN users u ON u.id = r.user_id
                                JOIN films f ON f.id = r.film_id ORDER BY r.id DESC LIMIT 5'''),
        by_category=query('''SELECT c.name, c.icon, COUNT(f.id) AS n FROM categories c LEFT JOIN films f ON f.category_id = c.id
                             GROUP BY c.id ORDER BY n DESC'''),
    )


@app.route('/admin/films')
@admin_required
def admin_films():
    q = request.args.get('q', '').strip()
    sql, args = FILMS_SQL, []
    if q:
        sql += ' WHERE f.title LIKE ? OR f.original_title LIKE ?'
        args += [f'%{q}%'] * 2
    return render_template('admin_films/admin_films.html', films=query(sql + ' GROUP BY f.id ORDER BY f.id DESC', args), q=q)


CAST_ROWS = 6


@app.route('/admin/films/new', methods=['GET', 'POST'])
@app.route('/admin/films/<int:film_id>/edit', methods=['GET', 'POST'])
@admin_required
def admin_film_form(film_id=None):
    editing = query('SELECT * FROM films WHERE id = ?', (film_id,), one=True) if film_id else None
    if film_id and not editing:
        abort(404)
    keys = ('title', 'original_title', 'category_id', 'genre', 'year', 'duration_min', 'summary', 'trailer_url', 'watch_url')
    form = form_values(*keys)
    cast = [(request.form.get(f'actor_{i}', ''), request.form.get(f'role_{i}', '').strip()) for i in range(CAST_ROWS)]
    if request.method == 'POST':
        errors = []
        if not 1 <= len(form['title']) <= 120:
            errors.append('اكتب اسم الفيلم.')
        if form['category_id'] and not query('SELECT 1 FROM categories WHERE id = ?', (form['category_id'],), one=True):
            errors.append('القسم مش موجود.')
        if form['genre'] not in GENRES:
            errors.append('اختار نوع الفيلم.')
        if not form['year'].isdigit() or not 1890 <= int(form['year']) <= datetime.now().year + 2:
            errors.append('سنة الإنتاج مش صحيحة.')
        if not form['duration_min'].isdigit() or not 1 <= int(form['duration_min']) <= 600:
            errors.append('المدة بالدقايق من 1 لـ 600.')
        if not 10 <= len(form['summary']) <= 1500:
            errors.append('اكتب ملخص القصة (من 10 لـ 1500 حرف).')
        for key, label in (('trailer_url', 'الإعلان'), ('watch_url', 'المشاهدة')):
            if form[key] and not form[key].startswith(('http://', 'https://')):
                errors.append(f'رابط {label} لازم يبدأ بـ https://')
        poster, image_error = save_image(request.files.get('poster'))
        if image_error:
            errors.append(image_error)
        if errors:
            delete_image(poster)
            flash_errors(errors)
        else:
            values = (form['title'], form['original_title'] or None, int(form['category_id']) if form['category_id'] else None,
                      form['genre'], int(form['year']), int(form['duration_min']), form['summary'],
                      form['trailer_url'] or None, form['watch_url'] or None)
            db = get_db()
            with db:
                if editing:
                    remove = request.form.get('remove_poster') == '1'
                    new_poster = poster or (None if remove else editing['poster'])
                    db.execute('''UPDATE films SET title = ?, original_title = ?, category_id = ?, genre = ?, year = ?,
                                  duration_min = ?, summary = ?, trailer_url = ?, watch_url = ?, poster = ? WHERE id = ?''',
                               values + (new_poster, editing['id']))
                    the_id = editing['id']
                else:
                    the_id = db.execute('''INSERT INTO films (title, original_title, category_id, genre, year, duration_min,
                                           summary, trailer_url, watch_url, poster, created_at)
                                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', values + (poster, now_text())).lastrowid
                db.execute('DELETE FROM film_actors WHERE film_id = ?', (the_id,))
                for actor_id, role in cast:
                    if actor_id.isdigit():
                        db.execute('INSERT OR IGNORE INTO film_actors (film_id, actor_id, role_name) VALUES (?, ?, ?)',
                                   (the_id, int(actor_id), role[:80] or None))
            if editing and (poster or request.form.get('remove_poster') == '1'):
                delete_image(editing['poster'])
            flash('اتعدّل الفيلم.' if editing else 'اتضاف الفيلم وظهر للأعضاء! 🎬', 'success')
            return redirect(url_for('admin_films'))
    elif editing:
        form = {key: str(editing[key]) if editing[key] is not None else '' for key in keys}
        cast = [(str(row['actor_id']), row['role_name'] or '') for row in
                query('SELECT actor_id, role_name FROM film_actors WHERE film_id = ?', (editing['id'],))]
        cast += [('', '')] * (CAST_ROWS - len(cast))
    else:
        form['year'] = str(datetime.now().year)
    return render_template('admin_film_form/admin_film_form.html', form=form, editing=editing, cast=cast[:CAST_ROWS],
                           categories=query('SELECT * FROM categories ORDER BY id'),
                           actors=query('SELECT id, name FROM actors ORDER BY name'))


@app.route('/admin/films/<int:film_id>/delete', methods=['POST'])
@admin_required
def admin_film_delete(film_id):
    item = query('SELECT * FROM films WHERE id = ?', (film_id,), one=True) or abort(404)
    execute('DELETE FROM films WHERE id = ?', (film_id,))       # its reviews, cast links and parties go with it
    delete_image(item['poster'])
    flash(f'اتحذف «{item["title"]}».', 'success')
    return redirect(url_for('admin_films'))


@app.route('/admin/actors', methods=['GET', 'POST'])
@admin_required
def admin_actors():
    editing = query('SELECT * FROM actors WHERE id = ?', (request.values.get('edit', type=int) or 0,), one=True)
    form = form_values('name', 'nationality', 'birth_year', 'bio')
    if request.method == 'POST':
        errors = []
        if not 2 <= len(form['name']) <= 80:
            errors.append('اكتب اسم الممثل.')
        elif query('SELECT 1 FROM actors WHERE name = ? AND id != ?', (form['name'], editing['id'] if editing else 0), one=True):
            errors.append('في ممثل بنفس الاسم.')
        if form['birth_year'] and (not form['birth_year'].isdigit() or not 1850 <= int(form['birth_year']) <= datetime.now().year):
            errors.append('سنة الميلاد مش صحيحة.')
        photo, image_error = save_image(request.files.get('photo'))
        if image_error:
            errors.append(image_error)
        if errors:
            delete_image(photo)
            flash_errors(errors)
        else:
            values = (form['name'], form['nationality'] or None, int(form['birth_year']) if form['birth_year'] else None,
                      form['bio'][:800] or None)
            if editing:
                remove = request.form.get('remove_photo') == '1'
                execute('UPDATE actors SET name = ?, nationality = ?, birth_year = ?, bio = ?, photo = ? WHERE id = ?',
                        values + (photo or (None if remove else editing['photo']), editing['id']))
                if photo or remove:
                    delete_image(editing['photo'])
                flash('اتعدّلت بيانات الممثل.', 'success')
            else:
                execute('INSERT INTO actors (name, nationality, birth_year, bio, photo, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                        values + (photo, now_text()))
                flash('اتضاف الممثل. تقدر تربطه بأفلامه من صفحة تعديل الفيلم.', 'success')
            return redirect(url_for('admin_actors'))
    elif editing:
        form = {key: str(editing[key]) if editing[key] is not None else '' for key in ('name', 'nationality', 'birth_year', 'bio')}
    rows = query('''SELECT a.*, COUNT(fa.film_id) AS works FROM actors a LEFT JOIN film_actors fa ON fa.actor_id = a.id
                    GROUP BY a.id ORDER BY a.name''')
    return render_template('admin_actors/admin_actors.html', actors=rows, form=form, editing=editing)


@app.route('/admin/actors/<int:actor_id>/delete', methods=['POST'])
@admin_required
def admin_actor_delete(actor_id):
    item = query('SELECT * FROM actors WHERE id = ?', (actor_id,), one=True) or abort(404)
    execute('DELETE FROM actors WHERE id = ?', (actor_id,))
    delete_image(item['photo'])
    flash(f'اتحذف {item["name"]} من الممثلين (أفلامه موجودة زي ما هي).', 'success')
    return redirect(url_for('admin_actors'))


@app.route('/admin/categories', methods=['GET', 'POST'])
@admin_required
def admin_categories():
    editing = query('SELECT * FROM categories WHERE id = ?', (request.values.get('edit', type=int) or 0,), one=True)
    form = form_values('name', 'icon', 'description')
    if request.method == 'POST':
        errors = []
        if not 2 <= len(form['name']) <= 40:
            errors.append('اكتب اسم القسم.')
        elif query('SELECT 1 FROM categories WHERE name = ? AND id != ?', (form['name'], editing['id'] if editing else 0), one=True):
            errors.append('في قسم بنفس الاسم.')
        if form['icon'] not in CATEGORY_ICONS:
            form['icon'] = 'fa-film'
        if errors:
            flash_errors(errors)
        else:
            values = (form['name'], form['icon'], form['description'][:200] or None)
            if editing:
                execute('UPDATE categories SET name = ?, icon = ?, description = ? WHERE id = ?', values + (editing['id'],))
                flash('اتعدّل القسم.', 'success')
            else:
                execute('INSERT INTO categories (name, icon, description, created_at) VALUES (?, ?, ?, ?)', values + (now_text(),))
                flash('اتضاف القسم.', 'success')
            return redirect(url_for('admin_categories'))
    elif editing:
        form = {key: editing[key] or '' for key in ('name', 'icon', 'description')}
    rows = query('''SELECT c.*, COUNT(f.id) AS films_count FROM categories c LEFT JOIN films f ON f.category_id = c.id
                    GROUP BY c.id ORDER BY c.id''')
    return render_template('admin_categories/admin_categories.html', categories=rows, form=form, editing=editing)


@app.route('/admin/categories/<int:category_id>/delete', methods=['POST'])
@admin_required
def admin_category_delete(category_id):
    item = query('SELECT * FROM categories WHERE id = ?', (category_id,), one=True) or abort(404)
    films_count = count('SELECT COUNT(*) FROM films WHERE category_id = ?', (category_id,))
    if films_count:
        flash(f'مينفعش تحذف «{item["name"]}» لأن فيه {films_count} فيلم. انقل الأفلام لقسم تاني الأول.', 'error')
    else:
        execute('DELETE FROM categories WHERE id = ?', (category_id,))
        flash(f'اتحذف قسم «{item["name"]}».', 'success')
    return redirect(url_for('admin_categories'))


@app.route('/admin/parties', methods=['GET', 'POST'])
@admin_required
def admin_parties():
    editing = query('SELECT * FROM parties WHERE id = ?', (request.values.get('edit', type=int) or 0,), one=True)
    form = form_values('film_id', 'title', 'hall', 'starts_at', 'seat_rows', 'seats_per_row', 'note')
    if request.method == 'POST':
        errors = []
        moment = parse_moment(form['starts_at'])
        if not query('SELECT 1 FROM films WHERE id = ?', (form['film_id'] or 0,), one=True):
            errors.append('اختار الفيلم.')
        if not 3 <= len(form['title']) <= 100:
            errors.append('اكتب عنوان الحفلة.')
        if not 2 <= len(form['hall']) <= 60:
            errors.append('اكتب اسم القاعة.')
        if not moment:
            errors.append('اختار ميعاد الحفلة.')
        rows_ok = form['seat_rows'].isdigit() and 1 <= int(form['seat_rows']) <= len(ROW_LETTERS)
        cols_ok = form['seats_per_row'].isdigit() and 2 <= int(form['seats_per_row']) <= 16
        if not rows_ok or not cols_ok:
            errors.append(f'الصفوف من 1 لـ {len(ROW_LETTERS)} والكراسي في الصف من 2 لـ 16.')
        elif editing:
            labels = {f'{ROW_LETTERS[r]}{n}' for r in range(int(form['seat_rows'])) for n in range(1, int(form['seats_per_row']) + 1)}
            if any(seat not in labels for seat in booked_seats(editing['id'])):
                errors.append('في كراسي محجوزة هتخرج برة القاعة الجديدة. كبّر القاعة أو خلّيها زي ما هي.')
        if errors:
            flash_errors(errors)
        else:
            values = (int(form['film_id']), form['title'], form['hall'], moment.strftime('%Y-%m-%d %H:%M'),
                      int(form['seat_rows']), int(form['seats_per_row']), form['note'][:300] or None)
            if editing:
                execute('''UPDATE parties SET film_id = ?, title = ?, hall = ?, starts_at = ?, seat_rows = ?, seats_per_row = ?,
                           note = ? WHERE id = ?''', values + (editing['id'],))
                flash('اتعدّلت الحفلة.', 'success')
            else:
                execute('''INSERT INTO parties (film_id, title, hall, starts_at, seat_rows, seats_per_row, note, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', values + (now_text(),))
                flash('اتضافت الحفلة وظهرت في «سينما بارتي». 🎟', 'success')
            return redirect(url_for('admin_parties'))
    elif editing:
        form = {key: str(editing[key]) if editing[key] is not None else '' for key in
                ('film_id', 'title', 'hall', 'starts_at', 'seat_rows', 'seats_per_row', 'note')}
        form['starts_at'] = form['starts_at'].replace(' ', 'T')
    else:
        form.update(seat_rows=form['seat_rows'] or '6', seats_per_row=form['seats_per_row'] or '10',
                    film_id=request.args.get('film', form['film_id']))
    attendees = {}
    for row in query('''SELECT ps.party_id, u.name, u.email, GROUP_CONCAT(ps.seat, '، ') AS seats, COUNT(*) AS n
                        FROM party_seats ps JOIN users u ON u.id = ps.user_id GROUP BY ps.party_id, ps.user_id'''):
        attendees.setdefault(row['party_id'], []).append(row)
    return render_template('admin_parties/admin_parties.html', form=form, editing=editing, attendees=attendees,
                           parties=query(PARTIES_SQL + ' ORDER BY p.starts_at >= ? DESC, p.starts_at', (now_text()[:16],)),
                           films=query('SELECT id, title FROM films ORDER BY title'))


@app.route('/admin/parties/<int:party_id>/delete', methods=['POST'])
@admin_required
def admin_party_delete(party_id):
    item = query('SELECT * FROM parties WHERE id = ?', (party_id,), one=True) or abort(404)
    execute('DELETE FROM parties WHERE id = ?', (party_id,))     # its seat bookings go with it
    flash(f'اتحذفت حفلة «{item["title"]}» وحجوزاتها.', 'success')
    return redirect(url_for('admin_parties'))


@app.route('/admin/members')
@admin_required
def admin_members():
    rows = query('''SELECT u.*, (SELECT COUNT(*) FROM reviews r WHERE r.user_id = u.id) AS reviews_count,
                           (SELECT COUNT(*) FROM party_seats s WHERE s.user_id = u.id) AS seats_count,
                           (SELECT COUNT(*) FROM watchlist w WHERE w.user_id = u.id) AS list_count
                    FROM users u WHERE u.is_admin = 0 ORDER BY u.id DESC''')
    reviews = query('''SELECT r.*, u.name, f.title AS film_title FROM reviews r JOIN users u ON u.id = r.user_id
                       JOIN films f ON f.id = r.film_id ORDER BY r.id DESC LIMIT 30''')
    return render_template('admin_members/admin_members.html', members=rows, reviews=reviews)


@app.route('/admin/members/<int:user_id>/delete', methods=['POST'])
@admin_required
def admin_member_delete(user_id):
    member = query('SELECT * FROM users WHERE id = ? AND is_admin = 0', (user_id,), one=True) or abort(404)
    execute('DELETE FROM users WHERE id = ?', (user_id,))     # their reviews, replies, list and seats go with them
    flash(f'اتحذف حساب {member["name"]}.', 'success')
    return redirect(url_for('admin_members'))


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

ERRORS = {
    400: ('الطلب مش مكتمل', 'يمكن الصفحة فضلت مفتوحة كتير. حدّث الصفحة وجرّب تاني.'),
    403: ('مش مسموح', 'الصفحة دي مش متاحة لحسابك.'),
    404: ('المشهد ده مش موجود', 'الرابط غلط أو الفيلم اتشال من المنصة.'),
    413: ('الصورة كبيرة', 'أكبر حجم للصورة 5 ميجا.'),
}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def show_error(error):
    title, text = ERRORS[error.code]
    return render_template('error/error.html', code=error.code, title=title, text=text), error.code


init_db()

if __name__ == '__main__':
    app.run(debug=True)
