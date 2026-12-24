"""Facts: small, clean notes that outlive tasks (docs/FACTS.md). Imported only by the commands that need it.

A fact is one row in `facts` and no row in `events`. The tool keeps the log clean: it refuses a part that is not in the
config, a missing proof, a long text, and a text that is almost the same as a current fact. A new fact replaces the old
one, so only what is true now shows; older facts stay one step away (`--all`, `trk fact show`).
"""
import math
import re
import sys

from trk import cli as C

MAX_WORDS = 25        # words in the text of one fact
MAX_SEARCH_WORDS = 8  # search words (the `words` field)
MAX_CHARS = 300       # a guard against 25 enormous words
SAME = 0.5            # Jaccard overlap of content words from which a new fact counts as a repeat
MAX_FLAT = 8          # parts a sidebar shows as one flat list; above it, with no groups, it shows one line for all notes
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


def print_fact(r, full=False, indent='', mark=None, width=0, part=False):
    print('%sf%-4d %s  %s%-8s %s%s' % (indent, r['id'], r['ts'][:10], C.safe(r['part']) + '  ' if part else '', r['kind'],
                                       C.clip(r['text'], width), '  [%s]' % mark if mark else ''))
    if full:
        print('%s      part: %s | proof: %s' % (indent, C.safe(r['part']), C.safe(r['proof'])))
        for k in ('words', 'picture'):
            if r[k]:
                print('%s      %s: %s' % (indent, k, C.safe(r[k])))
        if r['ws_id']:
            print('%s      task: %d' % (indent, r['ws_id']))
        if r['retired_why'] is not None or r['replaced_by'] is not None:
            print('%s      %s' % (indent, state(r)))


def facts_of(db, part, older=False):
    where = 'part=? AND NOT (%s)' % CURRENT if older else 'part=? AND %s' % CURRENT
    return [dict(r) for r in db.execute('SELECT * FROM facts WHERE %s ORDER BY ts DESC, id DESC' % where, (part,))]


FOUND = 10  # facts that a word finds, in text


def search_facts(db, q):
    """The current facts that a question finds, best first: all its words (as prefixes), then the most different words as whole words
    (or another name of a part, config part_words). Only facts are searched, so a busy log cannot push a fact out."""
    def run(db, match, limit):
        try:
            return [dict(r) for r in db.execute("SELECT kind, ref, bm25(search, 0.0, 0.0, 1.0, 2.0) AS rk FROM search "
                                                "WHERE search MATCH ? AND kind='fact' ORDER BY rk LIMIT ?", (match, limit))]
        except C.sqlite3.OperationalError:  # words that FTS5 cannot read find nothing
            return []
    try:
        ids = [int(r['ref']) for r in run(db, C.fts_query(q), 1000)]
    except C.TrkError:  # no words at all
        return []
    ids += [int(r['ref']) for _, _, r in sorted(or_search(db, q, run, 1000), key=lambda e: (-e[0], e[1]))]
    rows = {r['id']: dict(r) for r in db.execute('SELECT * FROM facts WHERE %s' % CURRENT)}
    return [rows[i] for i in dict.fromkeys(ids) if i in rows]


def search_older(db, q):
    """Replaced and retired facts (they are not in the index) that hold all the content words of the question."""
    want = stems(q)
    rows = db.execute('SELECT * FROM facts WHERE NOT (%s) ORDER BY ts DESC, id DESC' % CURRENT)
    return [dict(r) for r in rows if want and want <= stems('%s %s %s' % (r['part'], r['text'], r['words'] or ''))]


def by_part(found, older, word):
    """The answer to a word in the shape of a part list ([{part, facts, older}]), the part of the best fact first."""
    out = {}
    for key, rows in (('facts', found), ('older', older)):
        for r in rows:
            out.setdefault(r['part'], {'part': r['part'], 'facts': [], 'older': [], 'search': word})[key].append(r)
    return list(out.values())


def cmd_facts(args):
    from trk import reads
    pos, opts = C.parse(args, vals=('n',) + C.LIST_VALS, bools=('all', 'json', 'suggest'))
    if pos and pos[0] == 'groups' and len(pos) == 1:
        return cmd_groups(opts)
    if pos[:1] == ['groups'] or opts.get('n') is not None or opts.get('suggest'):
        raise C.UsageError('usage: trk facts ["<part>" | <word> ...] [--all] [--limit N] [--fields a,b] [--width N] [--json]\n'
                           '       trk facts groups [--json]\n       trk facts groups --suggest [--n K] [--json]')
    word, everything = ' '.join(pos), bool(opts.get('all'))
    short = reads.Short(opts, limit=0 if everything else reads.SHOWN)
    db = C.connect()
    try:
        short.check(C.cols(db, 'facts'))
        name = canon_part(db, word)
        if pos and name is None:
            return find_facts(db, word, short, everything)
        if not pos and not everything and not short.json and short.asked is None and not short.fields:
            return overview(db)
        out = []
        for n in [name] if pos else part_names(db):
            out.append({'part': n, 'facts': facts_of(db, n), 'older': facts_of(db, n, older=True) if everything else []})
    finally:
        db.close()
    left = limit_parts(out, short)
    if short.json:
        return C.jprint(shorter(out, short))
    if short.fields:
        rows = [r for p in out for r in p['facts'] + p['older']]
        C.table_print(rows, short.fields, limit=short.width)
        return short.end(left)
    shown = False
    for p in out:
        if not p['facts'] and not p['older'] and not pos:
            continue
        shown = True
        print('%s (%d)' % (C.safe(p['part']), p['count']))
        for r in p['facts']:
            print_fact(r, indent='  ', width=short.width)
        for r in p['older']:
            print_fact(r, indent='  ', mark=state(r), width=short.width)
        if not p['facts'] and not p['older']:
            print('  (none)')
    if not shown:
        print('(no facts)')
    short.end(left)


def limit_parts(out, short):
    """Keep the first --limit facts over all parts, in place. -> how many are left out."""
    room, left = short.limit, 0
    for p in out:
        p['count'] = len(p['facts'])
        for key in ('facts', 'older'):
            if short.limit:
                keep = p[key][:room]
                left += len(p[key]) - len(keep)
                room -= len(keep)
                p[key] = keep
    return left


def shorter(out, short):
    """JSON of the parts: whole as it always was, or with the asked fields and without the parts that --limit emptied."""
    for p in out:
        p.pop('count', None)
        p['facts'], p['older'] = [short.pick(r) for r in p['facts']], [short.pick(r) for r in p['older']]
    return [p for p in out if p['facts'] or p['older']] if short.asked else out


def find_facts(db, word, short, everything):
    """`trk facts WORD` when no part has that name: the facts that the word finds, one line each, best first."""
    import difflib
    found, older = search_facts(db, word), search_older(db, word) if everything else []
    names = part_names(db)
    if not found and not older:
        near = next(iter(difflib.get_close_matches(word.lower(), [n.lower() for n in names], 1, 0.6)), None)
        near = canon_part(db, near) if near else None
        raise C.TrkError('no part %r and no fact with that word%s; %s' % (
            word, '; did you mean "%s"?' % near if near else '', 'trk facts lists the %d parts' % len(names) if names else 'no parts are set (see "parts" in the config)'))
    if short.asked is None and not short.json and not everything:
        short.limit = FOUND
    rows, left = short.head(found + older)
    if short.json:
        old = {r['id'] for r in older}
        return C.jprint(shorter(by_part([r for r in rows if r['id'] not in old], [r for r in rows if r['id'] in old], word), short))
    if short.fields:
        C.table_print(rows, short.fields, limit=short.width)
        return short.end(left)
    low, counts = word.lower(), part_counts(db)
    like = [n for n in names if low in n.lower()] or [canon_part(db, n) for n in difflib.get_close_matches(low, [n.lower() for n in names], 1, 0.8)]
    print('no part "%s"%s; %d fact%s with that word, best first:' % (
        C.safe(word), ', but ' + ', '.join('"%s" (%d)' % (C.safe(n), counts.get(n, 0)) for n in like[:3]) if like else '', len(found), '' if len(found) == 1 else 's'))
    for r in rows:
        current = r['replaced_by'] is None and r['retired_why'] is None
        print_fact(r, width=short.width, part=True, mark=None if current else state(r))
    short.end(left)


def overview(db):
    """`trk facts`: which parts exist, how many facts each holds, and how to read on. The texts of all parts cost far more than a reader needs."""
    counts, names = part_counts(db), part_names(db)
    if not counts:
        return print('(no facts)')
    print('%d current facts in %d parts' % (sum(counts.values()), len(counts)))
    for g in group_list(db) or [{'name': None, 'parts': names}]:
        line = C.safe(g['name']) + ': ' if g['name'] else ''
        for p in [p for p in g['parts'] if counts.get(p)]:
            word = '%s (%d), ' % (C.safe(p), counts[p])
            if len(line) + len(word) > 120:
                print(line.rstrip())
                line = '  '
            line += word
        if line.endswith(', '):
            print(line[:-2])
    empty = [C.safe(n) for n in names if not counts.get(n)]
    if empty:
        print('no facts yet: %s%s' % (', '.join(empty[:8]), ' and %d more' % (len(empty) - 8) if len(empty) > 8 else ''))
    print('one part: trk facts "%s" | a word: trk facts <word> | every text: trk facts --all' % C.safe(next(n for n in names if counts.get(n))))


# ---------------------------------------------------------------- groups (config part_groups) and a suggestion

OTHER = 'Other'  # the group of the parts that no group names


def part_counts(db):
    return {r[0]: r[1] for r in db.execute('SELECT part, count(*) FROM facts WHERE %s GROUP BY part' % CURRENT)}


def group_list(db):
    """[{name, parts, count}] in config order, then Other (the parts in no group, when there are any). [] when no part_groups are set."""
    cfg = C.config()['part_groups']
    if not cfg:
        return []
    counts = part_counts(db)
    names = part_names(db)
    homed = {p for ps in cfg.values() for p in ps}
    out = [{'name': g, 'parts': list(ps), 'count': sum(counts.get(p, 0) for p in ps)} for g, ps in cfg.items()]
    rest = [p for p in names if p not in homed]
    if rest:
        out.append({'name': OTHER, 'parts': rest, 'count': sum(counts.get(p, 0) for p in rest)})
    return out


def ungrouped_parts(db):
    """Parts in no group when there are more than MAX_FLAT parts (the case where the sidebar needs groups), else []."""
    names = part_names(db)
    if len(names) <= MAX_FLAT:
        return []
    homed = {p for ps in C.config()['part_groups'].values() for p in ps}
    return [p for p in names if p not in homed]


def cmd_groups(opts):
    if opts.get('suggest'):
        return groups_suggest(opts)
    if opts.get('n') is not None:
        raise C.UsageError('--n goes with --suggest')
    db = C.connect()
    try:
        groups = group_list(db)
        counts = part_counts(db)
        if not groups:
            names = part_names(db)
            groups = [{'name': OTHER, 'parts': names, 'count': sum(counts.values())}] if names else []
        out = [dict(g, parts=[{'name': p, 'count': counts.get(p, 0)} for p in g['parts']]) for g in groups]
        configured = bool(C.config()['part_groups'])
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint(out)
    if not out:
        return print('(no parts are set; see "parts" in the config)')
    if not configured:
        print('no part_groups are set: every part is under Other. `trk facts groups --suggest` proposes groups.')
    for g in out:
        print('%s (%d parts, %d notes)' % (g['name'], len(g['parts']), g['count']))
        for p in g['parts']:
            print('  %s (%d)' % (p['name'], p['count']))


def tokens(text, shown=None):
    """Stemmed content words of a text, repeats kept (so the count means something), words of fewer than 3 letters left out.
    `shown` (stem -> set of whole words) collects the spellings, so a group name can read as a word."""
    out = []
    for w in re.findall(r'[a-z]+', (text or '').lower()):
        if w not in STOP and len(w) >= 3:
            out.append(stem(w))
            if shown is not None:
                shown.setdefault(out[-1], set()).add(w)
    return out


def part_documents(db, names):
    """({part: [tokens]}, {stem: whole words}) from the part name, its part_words and its current facts (text and search words)."""
    words, shown = C.config()['part_words'], {}
    docs = {n: tokens(n, shown) + tokens(' '.join(words.get(n, [])), shown) for n in names}
    for r in db.execute('SELECT part, text, words FROM facts WHERE %s ORDER BY id' % CURRENT):
        if r['part'] in docs:
            docs[r['part']] += tokens(r['text'], shown) + tokens((r['words'] or '').replace(',', ' '), shown)
    return docs, shown


def tfidf(docs):
    """One L2-normalised {term: weight} per document: (1 + log count) times a smoothed idf, so a word that every part uses weighs nothing."""
    n = len(docs)
    df = {}
    for d in docs:
        for t in set(d):
            df[t] = df.get(t, 0) + 1
    vecs = []
    for d in docs:
        v = {}
        for t in d:
            v[t] = v.get(t, 0) + 1
        v = {t: (1 + math.log(c)) * math.log((1 + n) / (1 + df[t])) for t, c in v.items()}
        norm = math.sqrt(sum(x * x for x in v.values()))
        vecs.append({t: x / norm for t, x in v.items() if x} if norm else {})
    return vecs


def cosine(a, b):
    if len(b) < len(a):
        a, b = b, a
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def average_link(sim, k, cap=None):
    """Merge the two clusters with the highest average similarity until k remain. A merge that would make a cluster larger than
    `cap` is skipped (average-link on short notes chains: a few common words pull most parts into one group); when no pair fits,
    the two smallest merge. Ties go to the lower indexes, so the same input always gives the same clusters.
    -> lists of indexes, each ascending, ordered by their first index."""
    clusters = [[i] for i in range(len(sim))]
    while len(clusters) > k:
        best = small = None
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                size = len(clusters[i]) + len(clusters[j])
                if small is None or size < small[0]:
                    small = (size, i, j)
                if cap is not None and size > cap:
                    continue
                s = sum(sim[a][b] for a in clusters[i] for b in clusters[j]) / (len(clusters[i]) * len(clusters[j]))
                if best is None or s > best[0] + 1e-12:
                    best = (s, i, j)
        _, i, j = best or small
        clusters[i] = sorted(clusters[i] + clusters[j])
        del clusters[j]
    return sorted(clusters, key=lambda c: c[0])


def suggest_groups(docs, names, k=None, shown=None):
    """Propose groups of the parts (k of them, default round(sqrt(parts)); none larger than twice the average). Pure: no database, no config.
    -> ({'groups': [{'name', 'words', 'parts'}], 'left_out': [parts]}). A part that shares no word with any other part has nothing
    to go on: it is left out of the proposal (it then shows under Other) and does not count toward k."""
    n = len(names)
    vecs = tfidf([docs[p] for p in names])
    sim = [[cosine(vecs[i], vecs[j]) if i != j else 1.0 for j in range(n)] for i in range(n)]
    kept = [i for i in range(n) if any(sim[i][j] > 1e-9 for j in range(n) if j != i)]
    left = [names[i] for i in range(n) if i not in kept]
    if not kept:
        return {'groups': [], 'left_out': left}
    k = max(1, min(len(kept), k if k else int(round(math.sqrt(n)))))
    shown = shown or {}
    out, used = [], set()
    for c in average_link([[sim[i][j] for j in kept] for i in kept], k, 2 * len(kept) // k):
        c = [kept[x] for x in c]
        weight = {}
        for i in c:
            for t, x in vecs[i].items():
                weight[t] = weight.get(t, 0.0) + x
        top = [t for t, _ in sorted(weight.items(), key=lambda tx: (-round(tx[1], 9), tx[0]))[:2]]
        words = [min(shown.get(t, {t}), key=lambda w: (len(w), w)) for t in top]
        name = ' and '.join(words).capitalize() if words else names[c[0]]
        base, i = name, 2
        while name.lower() in used:
            name, i = '%s %d' % (base, i), i + 1
        used.add(name.lower())
        out.append({'name': name, 'words': words, 'parts': [names[i] for i in c]})
    return {'groups': out, 'left_out': left}


def groups_suggest(opts):
    n = opts.get('n')
    if n is not None and (not str(n).isdigit() or int(n) < 1):
        raise C.UsageError('--n takes a whole number of groups, 1 or more')
    db = C.connect()
    try:
        names = part_names(db)
        if not names:
            raise C.TrkError('no parts are set (see "parts" in the config)')
        if n is not None and int(n) > len(names):
            raise C.UsageError('--n %s is more than the %d parts' % (n, len(names)))
        docs, shown = part_documents(db, names)
        res = suggest_groups(docs, names, int(n) if n is not None else None, shown)
        groups = res['groups']
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint({'part_groups': {g['name']: g['parts'] for g in groups}, 'name_words': {g['name']: g['words'] for g in groups}, 'left_out': res['left_out']})
    lines = ['    %s: %s' % (C.json.dumps(g['name'], ensure_ascii=False), C.json.dumps(g['parts'], ensure_ascii=False)) for g in groups]
    print('{\n  "part_groups": {\n%s\n  }\n}' % ',\n'.join(lines))
    print('Proposal only: nothing is written. Each name is its two most typical words; rename them, then paste this into the config.', file=sys.stderr)
    if res['left_out']:
        print('Left out (no word in common with another part, so they stay under Other): %s' % ', '.join(res['left_out']), file=sys.stderr)


# ---------------------------------------------------------------- duplicates: `trk dupes` only prints

def near_pairs(items):
    """items: [(key, stem set)] -> [(score, key a, key b, shared stems)] for every pair that passes the test of `trk fact add`
    (Jaccard >= SAME), best first, then by key. Stems are made once for each item, not for each pair."""
    out = []
    for i, (ka, sa) in enumerate(items):
        for kb, sb in items[i + 1:]:
            j = jaccard(sa, sb)
            if j >= SAME:
                out.append((j, ka, kb, sorted(sa & sb)))
    return sorted(out, key=lambda p: (-round(p[0], 9), p[1], p[2]))


def spell(shared, *texts):
    """The shared stems as whole words (the shortest spelling in the texts), so a reason reads as words."""
    words = [w for t in texts for w in content_words(t)]
    return [min((w for w in words if stem(w) == st), key=lambda w: (len(w), w), default=st) for st in shared]


def dupes(db):
    """{'workstreams': [{ids, titles, score, shared}], 'facts': [{part, ids, texts, score, shared}]}: live workstreams whose titles,
    and current facts of one part whose texts, say nearly the same."""
    live = "parked=0 AND status NOT IN ('done','closed','parked')"
    rows = db.execute('SELECT id, title FROM workstreams WHERE %s ORDER BY id' % live).fetchall()
    titles = {r['id']: r['title'] for r in rows}
    ws = [{'ids': [a, b], 'titles': [titles[a], titles[b]], 'score': round(j, 2), 'shared': spell(sh, titles[a], titles[b])}
          for j, a, b, sh in near_pairs([(r['id'], stems(r['title'])) for r in rows])]
    fs = []
    for part in part_names(db):
        texts = {r['id']: r['text'] for r in db.execute('SELECT id, text FROM facts WHERE part=? AND %s ORDER BY id' % CURRENT, (part,))}
        fs += [{'part': part, 'ids': [a, b], 'texts': [texts[a], texts[b]], 'score': round(j, 2), 'shared': spell(sh, texts[a], texts[b])}
               for j, a, b, sh in near_pairs([(i, stems(t)) for i, t in texts.items()])]
    return {'workstreams': ws, 'facts': fs}


def cmd_dupes(args):
    pos, opts = C.parse(args, bools=('json',))
    if pos:
        raise C.UsageError('usage: trk dupes [--json]')
    db = C.connect()
    try:
        found = dupes(db)
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint(found)
    for d in found['workstreams']:
        print('workstreams %d and %d: "%s" / "%s" (%d%% the same words: %s)'
              % (d['ids'][0], d['ids'][1], C.trunc(C.plain(d['titles'][0]), 50), C.trunc(C.plain(d['titles'][1]), 50), round(d['score'] * 100), ', '.join(d['shared'])))
    for d in found['facts']:
        print('%s: facts f%d and f%d: "%s" / "%s" (%d%% the same words: %s)'
              % (d['part'], d['ids'][0], d['ids'][1], C.trunc(C.plain(d['texts'][0]), 50), C.trunc(C.plain(d['texts'][1]), 50), round(d['score'] * 100), ', '.join(d['shared'])))
    if not (found['workstreams'] or found['facts']):
        print('(no near copies)')
    else:
        print('Only listed: nothing is changed. Merge a pair with trk park / trk done, or trk fact add ... replaces=ID.', file=sys.stderr)


# ---------------------------------------------------------------- lint, API, demo

def crowded_parts(db):
    """[(part, count)] of the parts with more than CROWDED current facts."""
    return [(r[0], r[1]) for r in db.execute('SELECT part, count(*) FROM facts WHERE %s GROUP BY part HAVING count(*) > ? ORDER BY part'
                                             % CURRENT, (CROWDED,))]


def api_facts(db, q):
    """GET /api/facts: the parts with their counts and covers. GET /api/facts?part=NAME: one part. Read only."""
    name = (q.get('part', [''])[0] or '').strip()
    if not name:
        counts = part_counts(db)
        covers, newest = {}, {}
        for r in db.execute("SELECT part, picture FROM facts WHERE %s AND picture IS NOT NULL ORDER BY ts DESC, id DESC" % CURRENT):
            covers.setdefault(r[0], r[1])
        for r in db.execute('SELECT part, id, ts, text FROM facts WHERE %s ORDER BY ts DESC, id DESC' % CURRENT):
            newest.setdefault(r[0], {'id': r[1], 'ts': r[2], 'text': r[3]})
        words = C.config()['part_words']
        return {'parts': [{'name': n, 'count': counts.get(n, 0), 'cover': covers.get(n), 'newest': newest.get(n), 'words': words.get(n, [])}
                          for n in part_names(db)],
                'groups': group_list(db)}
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
