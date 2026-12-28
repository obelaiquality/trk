"""The worktrees of a ticket (docs/AGENT-BOARD.md). Imported only by the commands that need it.

A row says: this folder was made for this ticket. While it is open the trigger tg_ws_worktree_gate (ddl_v15 in cli.py) refuses to end
the ticket, whoever writes. trk makes and removes no folder and runs no command of a repository: git only reads, for a few seconds.
"""
import os
import re
import shlex
import stat
import subprocess
from contextlib import closing, contextmanager, nullcontext

from trk import cli as C
from trk import who as W

GIT_S = 5  # seconds for one git read
SHOWN = ('path', 'ws_id', 'repo', 'branch', 'base', 'head', 'state', 'reason', 'into', 'how', 'origin', 'holder', 'created_at', 'updated_at', 'removed_at')
USAGE = ('usage: trk wt [N] [--state open|kept|removed] [--json]\n'
         '       trk wt add N PATH [--repo R] [--branch B] [--base SHA] [--how made|seen] [--as NAME]\n'
         '       trk wt keep PATH "why" | landed PATH into=REF how=".." | removed PATH | scan REPO [--json]\n'
         '       trk wt review [ROOT --marker BASENAME] [--json]')


# ---------------------------------------------------------------- git, read only

def git(at, *words):
    """The output of one git read, or None when git or the folder is missing, git is slow, or git says no."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}  # a hook sets GIT_DIR: it names another repository
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        r = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-C', at] + list(words), env=env, timeout=GIT_S,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None


def look(path):
    """{path, repo, branch, head} of a folder as git sees it; the values that git does not give are None."""
    path = os.path.realpath(os.path.expanduser(path))
    out = {'path': path, 'repo': None, 'branch': None, 'head': None}
    said = git(path, 'rev-parse', '--show-toplevel', '--git-common-dir')
    if said is None or said.count('\n') != 2:
        return out
    top, common = said.splitlines()
    out['path'] = os.path.realpath(top)
    common = os.path.realpath(os.path.join(path, common))  # it can be relative to the folder
    out['repo'] = os.path.dirname(common) if os.path.basename(common) == '.git' else common
    for key, words in (('branch', ('symbolic-ref', '-q', '--short', 'HEAD')), ('head', ('rev-parse', '-q', '--verify', 'HEAD'))):
        out[key] = (git(path, *words) or '').strip() or None
    return out


def changes(row):
    """Why the folder of a row may hold work that is not finished, or None. What git cannot say counts as work."""
    if not os.path.isdir(row['path']):
        return None
    dirty = git(row['path'], 'status', '--porcelain')
    if dirty is None:
        return 'git cannot read it'
    if dirty.strip():
        return '%d changed files' % len(dirty.splitlines())
    if row['landed_into']:
        return None
    if row['base']:
        ahead = git(row['path'], 'rev-list', '--count', '%s..HEAD' % row['base'])
    elif git(row['path'], 'remote'):
        ahead = git(row['path'], 'rev-list', '--count', 'HEAD', '--not', '--remotes')
    else:
        return None
    if ahead is None:
        return 'git cannot read it'
    return None if ahead.strip() == '0' else '%s commits of its own' % ahead.strip()


# ---------------------------------------------------------------- rows

def rows_of(db, path):
    """The rows of a folder, one for each ticket. The path as given counts too: the link that led to it can be gone."""
    given = os.path.abspath(os.path.expanduser(path))
    real = os.path.realpath(given)
    found = db.execute('SELECT * FROM worktrees WHERE path IN (?,?) ORDER BY id', (real, given)).fetchall()
    if not found:
        raise C.TrkError('no ticket has the worktree %s; record it with: trk wt add N %s' % (real, shlex.quote(real)))
    return found


def note(db, row, who, new, more=''):
    """One event on the ticket. It has the folder's name and not its path: a redacted export carries events."""
    C.add_event(db, row['ws_id'], None, who, C.default_session(), 'field', 'worktree: %s -> %s (%s%s)%s' % (
        row['state'] or 'none', new, os.path.basename(row['path']), ', ' + row['branch'] if row['branch'] else '', ': ' + W.line(more) if more else ''))


def refusal(db, ws_id):
    """The one line that update_row gives for the trigger's refusal: the folders, and the command to run next."""
    rows = db.execute('SELECT * FROM worktrees t WHERE t.ws_id=? AND %s ORDER BY t.id' % C.WT_HOLDS, (ws_id,)).fetchall()
    said = '; '.join('%s (%s%s)' % (C.plain(r['path']), r['branch'] or 'no branch', ', landed in ' + r['landed_into'] if r['landed_into'] else '') for r in rows)
    first = shlex.quote(rows[0]['path'])
    return 'ws %d cannot end: open worktree %s. %s: trk wt removed %s (or, if it must stay: trk wt keep PATH "<why>")' % (
        ws_id, said, 'Remove the folder when its work has landed, then run' if os.path.isdir(rows[0]['path']) else 'The folder is gone, so run', first)


# ---------------------------------------------------------------- commands

def words_of(rest, keys):
    """(positional words, {key: value}): only the known keys are fields, so a reason may hold an equals sign."""
    pos, f = [], {}
    for a in rest:
        k, eq, v = a.partition('=')
        if eq and k in keys:
            f[k] = v
        else:
            pos.append(a)
    return pos, f


def add(pos, opts):
    if len(pos) != 2 or not C.is_id(pos[0]) or opts.get('how', 'seen') not in ('made', 'seen'):
        raise C.UsageError(USAGE)
    n, who, seen = int(pos[0]), W.whoami(opts.get('as'))[0], look(pos[1])
    given = {k: opts[k] for k in ('repo', 'branch', 'base') if opts.get(k)}
    f = dict(seen, **given)
    db = C.connect()
    with C.Tx(db):
        if not db.execute('SELECT 1 FROM workstreams WHERE id=?', (n,)).fetchone():
            raise C.TrkError('workstream %d not found' % n)
        old = db.execute('SELECT * FROM worktrees WHERE ws_id=? AND path=?', (n, f['path'])).fetchone()
        made = opts.get('how') == 'made'
        f = {k: v for k, v in f.items() if v is not None}
        if old is None or old['state'] == 'removed' or opts.get('as'):  # a clean-up tool that sees the folder does not become its holder
            f['holder'] = who
        if old is None:
            C.create_row(db, 'worktrees', dict(f, ws_id=n, origin=opts.get('how', 'seen')), who, event=False)
            note(db, {'ws_id': n, 'state': None, 'path': f['path'], 'branch': f.get('branch')}, who, 'open')
            state = 'open'
        else:
            state = 'kept' if old['state'] == 'kept' and not made else 'open'  # to see a folder again takes no reason away
            if state != old['state']:
                f.update(state='open', reason=None, removed_at=None)
            if state != old['state'] or f.get('head', old['head']) != old['head']:
                f.update(landed_into=None, landed_how=None)  # what landed was the old head
            if made:
                f['origin'] = 'made'
            f.pop('path')
            C.update_row(db, 'worktrees', old['id'], f, who, event=False)
            if state != old['state']:
                note(db, old, who, state)
    print('ok #%d %s %s (%s)' % (n, state, C.plain(seen['path']), f.get('branch') or 'no branch'))
    if not os.path.isdir(seen['path']):
        print('note: there is no folder at that path now')


def keep(pos, opts):
    if len(pos) != 2 or not pos[1].strip():
        raise C.UsageError(USAGE)
    change(pos[0], opts, {'state': 'kept', 'reason': W.harmless(pos[1])}, 'kept', pos[1])


def landed(pos, opts):
    pos, f = words_of(pos, ('into', 'how'))
    if len(pos) != 1 or not f.get('into', '').strip() or not f.get('how', '').strip():
        raise C.UsageError(USAGE)
    into, how = W.line(f['into'], 200), W.harmless(f['how'])
    change(pos[0], opts, {'landed_into': into, 'landed_how': how}, 'landed in ' + into, how)


def removed(pos, opts):
    if len(pos) != 1:
        raise C.UsageError(USAGE)
    change(pos[0], opts, {'state': 'removed', 'removed_at': C.now_ts()}, 'removed', gone=True)


def change(path, opts, fields, new, more='', gone=False):
    """One change of a folder: it holds for each ticket that has the folder."""
    who = W.whoami(opts.get('as'))[0]
    db = C.connect()
    with C.Tx(db):
        rows = rows_of(db, path)
        if gone and os.path.lexists(rows[0]['path']):
            raise C.TrkError('%s is still there: remove the folder first (git worktree remove), or run: trk wt keep %s "<why>"' % (
                rows[0]['path'], shlex.quote(rows[0]['path'])))
        todo = [r for r in rows if r['state'] != 'removed']
        if not todo and not gone:
            raise C.TrkError('%s was removed; if it is there again, record it with: trk wt add N %s' % (rows[0]['path'], shlex.quote(rows[0]['path'])))
        for r in todo:
            C.update_row(db, 'worktrees', r['id'], dict(fields), who, event=False)
            note(db, r, who, new, more)
    print('ok %s %s %s' % (' '.join('#%d' % r['ws_id'] for r in rows), new if todo else 'was removed before:', rows[0]['path']))


def as_json(r):
    d = dict(r, into=r['landed_into'], how=r['landed_how'])
    return {k: d[k] for k in SHOWN}


def show(pos, opts):
    if len(pos) > 1 or (pos and not C.is_id(pos[0])) or opts.get('state', 'open') not in C.ENUMS[('worktrees', 'state')]:
        raise C.UsageError(USAGE)
    where, par = [], []
    for sql, v in (('ws_id=?', int(pos[0]) if pos else None), ('state=?', opts.get('state'))):
        if v is not None:
            where.append(sql)
            par.append(v)
    db = C.connect()
    rows = db.execute("SELECT * FROM worktrees %s ORDER BY CASE state WHEN 'open' THEN 0 WHEN 'kept' THEN 1 ELSE 2 END, ws_id, id"
                      % ('WHERE ' + ' AND '.join(where) if where else ''), par).fetchall()
    db.close()
    if opts.get('json'):
        return C.jprint([as_json(r) for r in rows])
    old = [r for r in rows if r['state'] == 'removed'] if 'state' not in opts else []
    for r in rows:
        if r in old:
            continue
        more = [r['holder'] or '', 'landed in %s' % W.line(r['landed_into'], 60) if r['landed_into'] else '', W.line(r['reason'], 80) if r['state'] == 'kept' else '',
                'the folder is gone' if r['state'] != 'removed' and not os.path.isdir(r['path']) else '']
        print('#%d %-7s %s  %s  (%s)' % (r['ws_id'], r['state'], C.plain(r['path']), r['branch'] or 'no branch', '; '.join(x for x in more if x)))
    if old:
        print('+ %d removed (--state removed)' % len(old))
    elif not rows:
        print('(none)')


def scan(pos, opts):
    """The worktrees of a repository that no ticket has, with the ticket that the end of the branch's name suggests. Writes nothing."""
    if len(pos) != 1:
        raise C.UsageError(USAGE)
    at = os.path.realpath(os.path.expanduser(pos[0]))
    said = git(at, 'worktree', 'list', '--porcelain')
    if said is None:
        raise C.TrkError('git cannot list the worktrees of %s: is it a repository, and is git installed?' % at)
    db = C.connect()
    known = {r[0] for r in db.execute("SELECT path FROM worktrees WHERE state<>'removed'")}
    out = []
    for block in said.strip().split('\n\n')[1:]:  # the first one is the main checkout
        d = dict((x.split(' ', 1) + [''])[:2] for x in block.splitlines())
        path = os.path.realpath(d.get('worktree', ''))
        if path in known:
            continue
        branch = re.sub('^refs/heads/', '', d.get('branch', '')) or None
        m = re.search(r'-([0-9]{1,9})\Z', branch or '')
        w = db.execute('SELECT id, title, status FROM workstreams WHERE id=?', (int(m.group(1)),)).fetchone() if m else None
        out.append({'path': path, 'branch': branch, 'head': d.get('HEAD'), 'ws_id': w['id'] if w else None, 'title': w['title'] if w else None,
                    'status': w['status'] if w else None, 'missing': not os.path.isdir(path)})
    db.close()
    if opts.get('json'):
        return C.jprint(out)
    for r in out:
        print('%s  %s  %s%s' % ('#%d?' % r['ws_id'] if r['ws_id'] else '-', C.plain(r['path']), r['branch'] or 'no branch', '  (the folder is gone)' if r['missing'] else ''))
    print('%d worktrees with no ticket%s' % (len(out), '; to record one: trk wt add N PATH' if out else ''))


@contextmanager
def directory(path, parent=None):
    """Open each component relative to an existing descriptor. Never follow a replaced link."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(os.sep, flags) if parent is None else os.dup(parent)
    try:
        for part in path.split(os.sep):
            if part:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
        yield fd
    finally:
        os.close(fd)


def folder_status(path, parent, marker):
    if not os.path.isabs(path):
        return 'unchecked'
    try:
        with directory(os.path.basename(path) if parent is not None else path, parent) as fd:
            if marker:
                try:
                    if not stat.S_ISREG(os.stat(marker, dir_fd=fd, follow_symlinks=False).st_mode):
                        return 'no_marker'
                except FileNotFoundError:
                    return 'no_marker'
            return 'present'
    except FileNotFoundError:
        return 'missing'
    except OSError:
        return 'unchecked'


def same_folder(path, other):
    """Case or Unicode variants can be one folder or two. Verify before grouping."""
    try:
        with directory(path) as a, directory(other) as b:
            return os.path.sameopenfile(a, b)
    except OSError:
        return False


def review(args):
    """Join the board once, then compare direct children of an optional local folder."""
    from pathlib import PurePath
    from trk import claims
    from unicodedata import normalize
    pos, opts = C.parse(args, vals=('marker',), bools=('json',))
    marker = opts.get('marker')
    if pos or marker is not None:
        if (len(pos) != 1 or not pos[0] or not marker or marker in ('.', '..')
                or os.path.basename(marker) != marker or W.harmless(marker) != marker):
            raise C.UsageError(USAGE)
    if not hasattr(os, 'O_NOFOLLOW') or os.open not in os.supports_dir_fd or os.listdir not in os.supports_fd:
        raise C.TrkError('wt review needs support for opening local directories without following links')
    root = os.path.abspath(os.path.expanduser(pos[0])) if pos else None
    sql = """SELECT t.path,t.ws_id,t.state,t.landed_into,w.status,c.holder,h.last,(%s) AS visible
             FROM worktrees t LEFT JOIN workstreams w ON w.id=t.ws_id
             LEFT JOIN (SELECT ws_id,holder FROM claims WHERE %s) c ON c.ws_id=t.ws_id
             LEFT JOIN (SELECT ws_id,max(id) AS last FROM events WHERE kind='handback' AND item_id IS NULL
                        GROUP BY ws_id) h ON h.ws_id=t.ws_id ORDER BY t.ws_id""" % (C.SHARE_SQL, claims.LIVE)
    records, hidden = [], set()

    def key(path):
        return normalize('NFC', path.lstrip(os.sep)).casefold()

    def restricted(path):
        # A child path also names every parent. Suppress aliases on case-insensitive disks.
        p = PurePath(path)
        return any(key(str(folder)) in hidden for folder in (p, *p.parents))

    with closing(C.connect(readonly=True)) as db:
        for r in db.execute(sql, (C.now_ts(),)):
            path = os.path.normpath(r['path'])
            if not r['visible']:
                hidden.add(key(path))
            elif not root or key(os.path.dirname(path)) == key(root):
                ticket = dict(ws_id=r['ws_id'], status=r['status'], state=r['state'], claim=r['holder'],
                              landed=bool(r['landed_into']), handback=r['last'] and C.event_ref(r['last']))
                records.append((path, ticket))
    out = []
    try:
        with directory(root) if root and not restricted(root) else nullcontext() as fd:
            groups = {} if fd is None else {os.path.join(root, name): [] for name in os.listdir(fd)}
            variants = {key(path): path for path in groups}
            for path, ticket in records:
                if hidden and restricted(path):
                    continue
                if fd is not None:
                    base, name = os.path.split(path)
                    if base != root and not same_folder(base, root):
                        continue
                    path = os.path.join(root, name)
                match = variants.setdefault(key(path), path)
                if path != match and same_folder(path, match):
                    path = match
                groups.setdefault(path, []).append(ticket)
            for path, tickets in sorted(groups.items()):
                if hidden and restricted(path):
                    continue
                finding = folder_status(path, fd, marker)
                if not any(t['state'] != 'removed' for t in tickets):
                    if finding != 'present':
                        continue
                    finding = 'returned' if tickets else 'unregistered'
                out.append(dict(path=path, finding=finding, tickets=tickets))
    except OSError:
        raise C.TrkError('use a readable local root with no symbolic links')
    if opts.get('json'):
        return C.jprint(out)
    for row in out:
        labels = []
        for t in row['tickets']:
            label = '#%(ws_id)d %(status)s %(state)s' % t
            if t['claim']:
                label += ' held by ' + C.safe(t['claim'])
            if t['landed']:
                label += ' landing recorded'
            if t['handback']:
                label += ' hand-back ' + t['handback']
            labels.append(label)
        print('%s  %s  %s' % (row['finding'], C.safe(row['path']), ', '.join(labels)))
    print('%d paths, %d ticket records, %d unregistered. Work not checked. No changes.' %
          (len(out), sum(len(r['tickets']) for r in out), sum(not r['tickets'] for r in out)))


COMMANDS = {'add': add, 'keep': keep, 'landed': landed, 'removed': removed, 'scan': scan}


def cmd_wt(args):
    if args[:1] == ['review']:
        return review(args[1:])
    pos, opts = C.parse(args, vals=('repo', 'branch', 'base', 'how', 'as', 'state'), bools=('json',))
    if pos and pos[0] in COMMANDS:
        return COMMANDS[pos[0]](pos[1:], opts)
    show(pos, opts)
