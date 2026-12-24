"""Short reads for agents: list options, `trk show --brief` and `trk brief`. Imported only by the commands that need it.

An agent pays for every word it reads and works from what it sees. So a long list stops at a limit and says how much is left, a cut text
says that it is cut and how to get the rest, and JSON stays whole unless the caller asks for less.
"""
from trk import cli as C

SHOWN = 30  # rows of a list in text; JSON has no limit unless one is given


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

    def end(self, left, cut=False):
        """The last line of a list: how many rows are left out, and how to see a cut text whole."""
        parts = ['%d more: --limit 0' % left] if left else []
        if cut:
            parts.append('texts are cut at %d characters: --width 0' % self.width if self.width else 'long texts are cut: --width 0')
        if parts:
            print('(%s)' % '; '.join(parts))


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
