"""Facts: small, clean notes that outlive tasks (docs/FACTS.md). Imported only by the commands that need it.

A fact is one row in `facts` and no row in `events`. The tool keeps the log clean: it refuses a part that is not in the
config, a missing proof, a long text, and a text that is almost the same as a current fact. A new fact replaces the old
one, so only what is true now shows; older facts stay one step away (`--all`, `trk fact show`).
"""
import re

from trk import cli as C

MAX_WORDS = 25        # words in the text of one fact
MAX_SEARCH_WORDS = 8  # search words (the `words` field)
MAX_CHARS = 300       # a guard against 25 enormous words
SAME = 0.5            # Jaccard overlap of content words from which a new fact counts as a repeat
CROWDED = 25          # current facts in one part, above which lint says merge or split
KEYS = ('part', 'kind', 'proof', 'words', 'picture', 'ws', 'on', 'replaces')
STOP = frozenset((
    'a an the is are was were be been being am do does did of to in on at for with by from and or not no it its this that these '
    'those we you i my our your what why how when where which who whom should can could would will shall may might must has have '
    'had as if so than then there here about into over also just only any some all more most very us they them he she his her').split())
CURRENT = 'replaced_by IS NULL AND retired_why IS NULL'


# ---------------------------------------------------------------- words and likeness

def stem(w):
    """A crude stem: enough to see that 'stored' and 'stores' are one word. Not a language tool."""
    for suf, keep in (('ing', 3), ('ed', 3), ('es', 3), ('ly', 3), ('s', 3)):
        if w.endswith(suf) and len(w) - len(suf) >= keep and not w.endswith('ss'):
            return w[:-len(suf)]
    return w


def content_words(text):
    """Lower-case words of the text without stopwords, in order, without repeats (plain words only)."""
    seen = []
    for w in re.findall(r'\w+', (text or '').lower()):
        if w not in STOP and w not in seen:
            seen.append(w)
    return seen


def stems(text):
    return {stem(w) for w in content_words(text)}


def jaccard(a, b):
    """Overlap of two sets, 0 when either is empty (so nothing divides by zero)."""
    return len(a & b) / len(a | b) if a and b else 0.0


# ---------------------------------------------------------------- parts

def part_names(db):
    """Parts in config order, then any part that only the data knows (after a config change), by name."""
    names = list(C.config()['parts'])
    low = {n.lower() for n in names}
    extra = sorted({r[0] for r in db.execute('SELECT DISTINCT part FROM facts')
                    if r[0].lower() not in low}, key=str.lower)
    return names + extra


def canon_part(db, name):
    """The stored spelling of a part for a name matched without case, or None."""
    low = (name or '').strip().lower()
    return next((n for n in part_names(db) if n.lower() == low), None) if low else None


def require_part(db, name):
    parts = C.config()['parts']
    if not (name or '').strip():
        raise C.UsageError('a fact needs part=..; ' + ('parts: %s' % ', '.join(parts) if parts else no_parts_hint()))
    if not parts:
        raise C.UsageError(no_parts_hint())
    hit = next((p for p in parts if p.lower() == name.strip().lower()), None)
    if hit is None:
        raise C.UsageError('part %r is not one of: %s. Use one of them, or add it to "parts" in the config' % (name.strip(), ', '.join(parts)))
    return hit


def no_parts_hint():
    return 'no parts are set. Add a list to the config file, for example {"parts": ["Checkout", "Sync"]}, then use one as part=..'


# ---------------------------------------------------------------- checks for trk fact add

def one_line(s):
    return ' '.join(C.plain(s).split())


def check_text(text):
    text = one_line(text)
    n = len(text.split())
    if not n:
        raise C.UsageError('a fact needs its text: trk fact add "<text>" part=.. kind=.. proof=..')
    if n > MAX_WORDS:
        raise C.UsageError('the text has %d words; the limit is %d. Say it shorter, or save two facts' % (n, MAX_WORDS))
    if len(text) > MAX_CHARS:
        raise C.UsageError('the text has %d characters; the limit is %d. Say it shorter' % (len(text), MAX_CHARS))
    return text


def check_words(raw):
    if raw is None or not raw.strip():
        return None
    ws = [one_line(w) for w in raw.split(',')]
    ws = [w for w in ws if w]
    if len(ws) > MAX_SEARCH_WORDS:
        raise C.UsageError('there are %d search words; the limit is %d. Keep the ones a reader would type' % (len(ws), MAX_SEARCH_WORDS))
    if any(len(w) > 40 for w in ws):
        raise C.UsageError('a search word is longer than 40 characters; use short words')
    return ', '.join(ws)


def check_picture(path):
    if path is None or not path.strip():
        return None
    from trk import media
    path = path.strip()
    if not media.valid(path):
        raise C.UsageError('picture %r is not a picture or video path (NAME/file.png, one of: %s)' % (path, ', '.join(sorted(media.TYPES))))
    if not media.find(path, C.media_dirs()):
        raise C.UsageError('picture %r is not in a media folder: save the file there first (trk attach copies it)' % path)
    return path


def check_ws(db, v):
    if v is None or not v.strip():
        return None
    if not C.is_id(v.strip()) or not db.execute('SELECT 1 FROM workstreams WHERE id=?', (int(v),)).fetchone():
        raise C.TrkError('ws=%s: no such workstream' % v.strip())
    return int(v)


def check_day(v):
    if v is None or not v.strip():
        return None
    v = v.strip()
    if v == 'today':
        v = C.today()
    if not C.is_date(v):
        raise C.UsageError('on=%r is not a date (YYYY-MM-DD)' % v)
    if v > C.today():
        raise C.UsageError('on=%s is in the future' % v)
    return v


def check_replaces(db, v, part):
    if v is None or not v.strip():
        return None
    if not C.is_id(v.strip()):
        raise C.UsageError('replaces=%r is not a fact id' % v)
    old = db.execute('SELECT * FROM facts WHERE id=?', (int(v),)).fetchone()
    if old is None:
        raise C.TrkError('replaces=%s: there is no fact %s (see: trk facts)' % (v, v))
    if old['replaced_by'] is not None:
        raise C.TrkError('fact %d is already replaced by fact %d: use replaces=%d' % (old['id'], old['replaced_by'], old['replaced_by']))
    if old['retired_why'] is not None:
        raise C.TrkError('fact %d is retired: save a new fact without replaces=' % old['id'])
    if old['part'].lower() != part.lower():
        raise C.TrkError('fact %d is in part %s, not %s: a fact can only replace one of its own part' % (old['id'], old['part'], part))
    return old['id']


def find_same(db, part, text, skip=None):
    """The current fact of the part that says almost the same (Jaccard >= SAME on content stems), else None."""
    mine = stems(text)
    best = None
    for r in db.execute('SELECT id, text FROM facts WHERE part=? AND %s ORDER BY id' % CURRENT, (part,)):
        if r['id'] == skip:
            continue
        j = jaccard(mine, stems(r['text']))
        if j >= SAME and (best is None or j > best[0]):
            best = (j, r)
    return best[1] if best else None


# ---------------------------------------------------------------- commands

def cmd_fact(args):
    usage = ('usage: trk fact add "<text>" part=.. kind=decided|learned|dropped proof=".." [words="a, b"] [picture=NAME/file.png] '
             '[ws=ID] [on=YYYY-MM-DD] [replaces=ID] [--new]\n       trk fact retire <id> why=".."\n       trk fact show <id> [--json]')
    pos, opts = C.parse(args, vals=('actor', 'session'), bools=('new', 'json'))
    if not pos or pos[0] not in ('add', 'retire', 'show'):
        raise C.UsageError(usage)
    sub, rest = pos[0], pos[1:]
    if sub == 'add':
        return fact_add(rest, opts, usage)
    if sub == 'retire':
        return fact_retire(rest, opts, usage)
    return fact_show(rest, opts, usage)


def fact_fields(rest, usage):
    """(text, {key: value}) of the words after `add`. The text comes first and may hold an equals sign."""
    if not rest:
        raise C.UsageError(usage)
    f = C.kv(rest[1:])
    bad = set(f) - set(KEYS)
    if bad:
        raise C.UsageError('unknown field(s): %s (fields: %s)' % (', '.join(sorted(bad)), ', '.join(KEYS)))
    return rest[0], f


def fact_add(rest, opts, usage):
    raw, f = fact_fields(rest, usage)
    actor, session = C.get_actor(opts)
    db = C.connect()
    try:
        text = check_text(raw)
        part = require_part(db, f.get('part'))
        kind = (f.get('kind') or '').strip()
        if not kind or kind not in C.ENUMS[('facts', 'kind')]:
            raise C.UsageError('a fact needs kind=%s' % '|'.join(C.ENUMS[('facts', 'kind')]))
        proof = one_line(f.get('proof') or '')
        if not proof:
            raise C.UsageError('a fact needs proof=".." (the test, the decision or the trial that shows it)')
        if len(proof) > 300:
            raise C.UsageError('proof is %d characters; the limit is 300. Name where the proof is' % len(proof))
        words, picture = check_words(f.get('words')), check_picture(f.get('picture'))
        ws_id, day = check_ws(db, f.get('ws')), check_day(f.get('on'))
        old = check_replaces(db, f.get('replaces'), part)
        if not opts.get('new'):
            same = find_same(db, part, text, skip=old)
            if same:
                raise C.TrkError('almost the same as fact %d in %s: "%s". Use replaces=%d to replace it, or --new when it is really different'
                                 % (same['id'], part, C.trunc(same['text'], 120), same['id']))
        row = {'part': part, 'kind': kind, 'text': text, 'words': words, 'proof': proof, 'picture': picture, 'ws_id': ws_id,
               'actor': actor, 'session_id': session}
        if day:
            row['ts'] = day + 'T00:00:00Z'
        with C.Tx(db):
            new = C.create_row(db, 'facts', row, actor, session, event=False)
            if old:
                C.update_row(db, 'facts', old, {'replaced_by': new}, actor, session, event=False)
    finally:
        db.close()
    print('ok fact %d (%s, %s)%s' % (new, part, kind, ' replaces %d' % old if old else ''))


def fact_retire(rest, opts, usage):
    if not rest or not C.is_id(rest[0]):
        raise C.UsageError(usage)
    f = C.kv(rest[1:])
    if set(f) - {'why'}:
        raise C.UsageError('unknown field(s): %s; retire takes why=".."' % ', '.join(sorted(set(f) - {'why'})))
    why = one_line(f.get('why') or '')
    if not why:
        raise C.UsageError('a retired fact needs why=".." (so a reader knows it is not just forgotten)')
    if len(why) > 300:
        raise C.UsageError('why is %d characters; the limit is 300' % len(why))
    actor, session = C.get_actor(opts)
    db = C.connect()
    try:
        with C.Tx(db):
            old = db.execute('SELECT * FROM facts WHERE id=?', (int(rest[0]),)).fetchone()
            if old is None:
                raise C.TrkError('there is no fact %s (see: trk facts)' % rest[0])
            if old['replaced_by'] is not None:
                raise C.TrkError('fact %d is already replaced by fact %d' % (old['id'], old['replaced_by']))
            if old['retired_why'] is not None:
                raise C.TrkError('fact %d is already retired' % old['id'])
            C.update_row(db, 'facts', old['id'], {'retired_why': why}, actor, session, event=False)
    finally:
        db.close()
    print('ok fact %d retired' % old['id'])


def state(r):
    return 'replaced by f%d' % r['replaced_by'] if r['replaced_by'] is not None else (
        'retired: %s' % C.trunc(r['retired_why'], 80) if r['retired_why'] is not None else 'current')


def chain(db, fid):
    """The facts that fid replaced, nearest first (each fact replaces at most one, so this is a line)."""
    out, seen = [], {fid}
    cur = fid
    while True:
        r = db.execute('SELECT * FROM facts WHERE replaced_by=?', (cur,)).fetchone()
        if r is None or r['id'] in seen:
            return out
        out.append(dict(r))
        seen.add(r['id'])
        cur = r['id']


def fact_show(rest, opts, usage):
    if len(rest) != 1 or not C.is_id(rest[0]):
        raise C.UsageError(usage)
    db = C.connect()
    try:
        r = db.execute('SELECT * FROM facts WHERE id=?', (int(rest[0]),)).fetchone()
        if r is None:
            raise C.TrkError('there is no fact %s (see: trk facts)' % rest[0])
        d = dict(r, state=state(r), replaced=chain(db, r['id']))
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint(d)
    print_fact(d, full=True)
    for o in d['replaced']:
        print('  replaced:')
        print_fact(o, full=True, indent='    ')


def print_fact(r, full=False, indent='', mark=None):
    print('%sf%-4d %s  %-8s %s%s' % (indent, r['id'], r['ts'][:10], r['kind'], C.plain(r['text']), '  [%s]' % mark if mark else ''))
    if full:
        print('%s      part: %s | proof: %s' % (indent, r['part'], C.plain(r['proof'])))
        for k in ('words', 'picture'):
            if r[k]:
                print('%s      %s: %s' % (indent, k, C.plain(r[k])))
        if r['ws_id']:
            print('%s      task: %d' % (indent, r['ws_id']))
        if r['retired_why'] is not None or r['replaced_by'] is not None:
            print('%s      %s' % (indent, state(r)))


def facts_of(db, part, older=False):
    where = 'part=? AND NOT (%s)' % CURRENT if older else 'part=? AND %s' % CURRENT
    return [dict(r) for r in db.execute('SELECT * FROM facts WHERE %s ORDER BY ts DESC, id DESC' % where, (part,))]


def cmd_facts(args):
    pos, opts = C.parse(args, bools=('all', 'json'))
    if len(pos) > 1:
        raise C.UsageError('usage: trk facts ["<part>"] [--all] [--json]')
    db = C.connect()
    try:
        if pos:
            name = canon_part(db, pos[0])
            if name is None:
                known = part_names(db)
                raise C.TrkError('no part %r%s' % (pos[0], '; parts: ' + ', '.join(known) if known else '; no parts are set (see "parts" in the config)'))
            names = [name]
        else:
            names = part_names(db)
        out = []
        for n in names:
            cur = facts_of(db, n)
            old = facts_of(db, n, older=True) if opts.get('all') else []
            out.append({'part': n, 'facts': cur, 'older': old})
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint(out)
    shown = False
    for p in out:
        if not p['facts'] and not p['older'] and not pos:
            continue
        shown = True
        print('%s (%d)' % (p['part'], len(p['facts'])))
        for r in p['facts']:
            print_fact(r, indent='  ')
        for r in p['older']:
            print_fact(r, indent='  ', mark=state(r))
        if not p['facts'] and not p['older']:
            print('  (none)')
    if not shown:
        print('(no facts)')


# ---------------------------------------------------------------- lint, API, demo

def crowded_parts(db):
    """[(part, count)] of the parts with more than CROWDED current facts."""
    return [(r[0], r[1]) for r in db.execute('SELECT part, count(*) FROM facts WHERE %s GROUP BY part HAVING count(*) > ? ORDER BY part'
                                             % CURRENT, (CROWDED,))]


def api_facts(db, q):
    """GET /api/facts: the parts with their counts and covers. GET /api/facts?part=NAME: one part. Read only."""
    name = (q.get('part', [''])[0] or '').strip()
    if not name:
        counts = {r[0]: r[1] for r in db.execute('SELECT part, count(*) FROM facts WHERE %s GROUP BY part' % CURRENT)}
        covers = {}
        for r in db.execute("SELECT part, picture FROM facts WHERE %s AND picture IS NOT NULL ORDER BY ts DESC, id DESC" % CURRENT):
            covers.setdefault(r[0], r[1])
        return {'parts': [{'name': n, 'count': counts.get(n, 0), 'cover': covers.get(n)} for n in part_names(db)]}
    part = canon_part(db, name)
    if part is None:
        raise C.UsageError('no part %r' % name)
    tasks = [dict(r) for r in db.execute('SELECT id, title, status FROM workstreams WHERE id IN '
                                         '(SELECT ws_id FROM facts WHERE part=? AND ws_id IS NOT NULL) ORDER BY id', (part,))]
    return {'part': part, 'facts': facts_of(db, part), 'older': facts_of(db, part, older=True), 'tasks': tasks}


DEMO_FACTS = (
    # part, kind, text, proof, words, days ago, workstream index (1-based, None for none)
    ('Checkout', 'decided', 'Prices are stored in whole cents, never as decimals.', 'Rounding test on 1,000 sample baskets', 'price, cents, rounding', 30, None),
    ('Checkout', 'learned', 'The card form fails on the second try when autofill is on.', 'Repeated in a clean browser, three runs', 'card, autofill', 12, 2),
    ('Checkout', 'dropped', 'A single-page checkout was tried and dropped.', 'Test group converted worse than the two-step form', 'one page, conversion', 9, None),
    ('Sync', 'decided', 'Conflicts keep the newest edit and save the other as a copy.', 'Agreed in review; conflict suite passes', 'conflict, merge, copy', 14, 1),
    ('Sync', 'learned', 'A full sync of 5,000 rows takes about four seconds on a mid phone.', 'Timing test on the staging build', 'speed, rows', 6, 1),
    ('Onboarding', 'decided', 'The tour has two steps, not three.', 'Variant B held for two weeks', 'tour, steps', 3, 3),
)


def demo_facts(db, workstream_ids):
    """Six invented facts in three parts, one of them replaced by a newer one. Caller owns the transaction."""
    first = None
    for part, kind, text, proof, words, ago, wi in DEMO_FACTS:
        row = {'part': part, 'kind': kind, 'text': text, 'proof': proof, 'words': words, 'actor': 'demo',
               'ts': C.add_days(-ago) + 'T09:00:00Z'}
        if wi and wi <= len(workstream_ids):
            row['ws_id'] = workstream_ids[wi - 1]
        new = C.create_row(db, 'facts', row, 'demo', 'demo-session-1', event=False)
        first = first or new
    newer = C.create_row(db, 'facts', {'part': 'Sync', 'kind': 'learned', 'text': 'A full sync of 5,000 rows now takes about two seconds.',
                                       'proof': 'Timing test after the batch change', 'words': 'speed, rows', 'actor': 'demo',
                                       'ts': C.add_days(-1) + 'T09:00:00Z'}, 'demo', 'demo-session-1', event=False)
    old = db.execute("SELECT id FROM facts WHERE part='Sync' AND text LIKE 'A full sync of 5,000 rows takes%' ORDER BY id DESC").fetchone()
    C.update_row(db, 'facts', old[0], {'replaced_by': newer}, 'demo', 'demo-session-1', event=False)


# ---------------------------------------------------------------- search, second stage

ALIAS_WEIGHT = 0.5  # a word that is only another name for a part counts half of a direct match
OR_WORDS = 12


def alias_parts(word):
    """Parts that have `word` among their other words (config part_words), compared by stem."""
    st = stem(word)
    return [p for p, ws in C.config()['part_words'].items() if any(stem(x.lower()) == st for x in ws)]


def or_search(db, q, run, fetch):
    """[(score, rk, row)] for the content words of q: each word as a whole word in title or body (1 point), or, when it is
    another name for a part, the facts of that part (half a point; a word counts once, at its better weight). `run` is
    cli.search_rows. Score is the sum over the different words; rk is the best bm25 rank seen."""
    words = [w for w in content_words(q) if len(w) <= 60][:OR_WORDS]
    found = {}
    for w in words:
        hits = {}
        for r in run(db, '{title body} : "%s"' % w, fetch):
            hits[(r['kind'], r['ref'])] = (1.0, r)
        for part in alias_parts(w):
            for r in run(db, '{title} : "%s"' % part.replace('"', ' '), fetch):
                if r['kind'] == 'fact':
                    hits.setdefault((r['kind'], r['ref']), (ALIAS_WEIGHT, r))
        for key, (weight, r) in hits.items():
            e = found.setdefault(key, [0.0, r['rk'], r])
            e[0] += weight
            e[1] = min(e[1], r['rk'])
    return [tuple(e) for e in found.values()]
