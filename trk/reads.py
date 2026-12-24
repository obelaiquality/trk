"""Short reads for agents: list options, `trk show --brief` and `trk brief`. Imported only by the commands that need it.

An agent pays for every word it reads and works from what it sees. So a long list stops at a limit and says how much is left, a cut text
says that it is cut and how to get the rest, and JSON stays whole unless the caller asks for less.
"""
from trk import cli as C

SHOWN = 30  # rows of a list in text; JSON has no limit unless one is given
LS_ROWS = 50  # `trk ls` is the overview of the board, so it shows more
FOUND = 10  # rows of a search: the best come first
TEXT = 200  # characters of an event in `trk log` and `trk timeline`


def number(opts, key, default=None):
    """The value of --key as a whole number of 0 or more (0 means no limit), or the default when it is not given."""
    v = opts.get(key)
    if v is None:
        return default
    if not (C.is_id(v) and len(v) <= 9):
        raise C.UsageError('--%s needs a whole number (0 = all), got %r' % (key, v))
    return int(v)


class Short:
    """--limit, --fields and --width of one list command (cli.LIST_VALS)."""

    def __init__(self, opts, limit=SHOWN, width=0):
        self.json = bool(opts.get('json'))
        self.asked = number(opts, 'limit')
        self.limit = self.asked if self.asked is not None else (0 if self.json else limit)
        self.width = number(opts, 'width', width)
        self.own_width = 'width' in opts
        self.fields = None
        if opts.get('fields') is not None:
            self.fields = [f.strip() for f in opts['fields'].split(',') if f.strip()]
            if not self.fields:
                raise C.UsageError('--fields needs names, for example --fields id,title')

    def head(self, rows):
        """-> (the rows to show, how many are left out)."""
        n = self.limit
        return (rows[:n], max(0, len(rows) - n)) if n else (rows, 0)

    def check(self, known, aliases=None):
        """Put the right names in self.fields, or refuse and name the nearest one."""
        if self.fields:
            self.fields = [field_name(f, known, aliases) for f in self.fields]

    def pick(self, row):
        return {f: row.get(f) for f in self.fields} if self.fields else row

    def cuts(self, rows, key='text'):
        """True when --width cuts the text of one of the rows."""
        return bool(self.width) and any(len(C.safe(r[key])) > self.width + 20 for r in rows)

    def end(self, left, cut=False, at_least=False):
        """The last line of a list: how many rows are left out, and how to see a cut text whole."""
        parts = ['%d%s more: --limit 0' % (left, ' or' if at_least else '')] if left else ['there can be more: --limit 0'] if at_least else []
        if cut:
            parts.append('a text with \u2026 is cut: --width 0')
        if parts:
            print('(%s)' % '; '.join(parts))


def table(rows, short, names=None, widths=None, left=0, at_least=False):
    """A list as a table: the asked fields, else `names`. --width counts for every column, else `widths` wins for its columns."""
    cut = C.table_print(rows, short.fields or names, None if short.own_width else widths, short.width)
    short.end(left, cut, at_least)


def field_name(name, known, aliases=None):
    import difflib
    known = list(known)
    if name in known:
        return name
    alias = (aliases or {}).get(name)
    if alias in known:
        return alias
    near = difflib.get_close_matches(name, known, 1, 0.6)
    raise C.UsageError('unknown field %r%s (fields: %s)' % (name, '; did you mean %r?' % near[0] if near else '', ', '.join(known)))


# ---------------------------------------------------------------- trk show --brief and --fields

EXTRA = ('open_items', 'blocked_by', 'last_event')  # what --fields can name next to the columns of a workstream


def last_event(db, wid):
    """The newest event that says something: a field change is bookkeeping, so it counts only when there is nothing else."""
    r = db.execute("SELECT id, ts, actor, kind, text FROM events WHERE ws_id=? ORDER BY kind='field', id DESC LIMIT 1", (wid,)).fetchone()
    return dict(r, ref=C.event_ref(r['id'])) if r else None


def short_row(db, wid):
    w = db.execute('SELECT * FROM workstreams WHERE id=?', (wid,)).fetchone()
    if not w:
        raise C.TrkError('workstream %s not found' % wid)
    return dict(w, last_event=last_event(db, wid), blocked_by=C.open_dependencies(db, wid).get(wid, []),
                open_items=db.execute("SELECT count(*) FROM items WHERE ws_id=? AND status IN ('open','waiting')", (wid,)).fetchone()[0])


BRIEF = ('id', 'title', 'status', 'stage', 'priority', 'health', 'parked', 'parked_reason', 'next_step', 'waiting_on', 'waiting_reason') + EXTRA


def event_line(e, width, how):
    return '%s %s %s: %s' % (e['ref'], C.timeline_when(e['ts']), C.safe(e['actor'] or '-'), C.clip(e['text'], width, how))


def state_words(w):
    """'in_progress P1 amber', with the stage's label and `parked` when they say more."""
    stage = C.config()['stage_labels'][w['stage']] if w['stage'] else None
    return ' '.join(C.safe(x) for x in ('parked' if w['parked'] else None, w['status'], stage and '(%s)' % stage, w['priority'], w['health']) if x)


def hold_text(w):
    """Who or what the row waits for, or '' when nothing holds it."""
    out = []
    if w['waiting_on']:
        out.append(C.safe(w['waiting_on']) + (' (%s)' % C.safe(w['waiting_reason']) if w['waiting_reason'] else ''))
    return '; '.join(out + [C.blocker_text(b) for b in w['blocked_by']])


def print_brief(w):
    print('#%d %s [%s]' % (w['id'], C.safe(w['title']), state_words(w)))
    print('  next: %s' % (C.safe(w['next_step']) or '(none)'))
    hold = hold_text(w)
    if hold:
        print('  waits on: %s' % hold)
    if w['parked'] and w['parked_reason']:
        print('  parked: %s' % C.clip(w['parked_reason'], 160, '--full'))
    print('  open items: %d' % w['open_items'])
    if w['last_event']:
        print('  last: %s' % event_line(w['last_event'], 160, '--full'))


def value_text(k, v):
    if k == 'last_event':
        return event_line(v, 0, None) if v else ''
    if k == 'blocked_by':
        return '; '.join(C.blocker_text(b) for b in v)
    return C.safe(v)


def show_short(db, ids, opts):
    """`trk show ID ... --brief`: about five lines each. `--fields a,b`: one line for each field, whole."""
    short = Short(opts)
    if short.fields:
        known = [c for c in C.cols(db, 'workstreams')] + list(EXTRA)
        short.check(known, C.FIELD_ALIASES['workstreams'])
    names = short.fields or BRIEF
    rows, missing = [], []
    for i in ids:
        try:
            rows.append(short_row(db, i))
        except C.TrkError as e:
            missing.append(str(e))
    if short.json:
        if missing:
            raise C.TrkError('; '.join(missing))
        out = [dict({'id': w['id']}, **{k: w[k] for k in names}) for w in rows]
        return C.jprint(out[0] if len(ids) == 1 else out)
    for w in rows:
        if short.fields:
            for k in names:
                print('#%d %s: %s' % (w['id'], k, value_text(k, w[k])))
        else:
            print_brief(w)
    if missing:
        raise C.TrkError('; '.join(missing))
