"""Session-to-item links by evidence. Python 3.9+ stdlib only, no network, no subprocess.

A Claude Code session is linked to a backlog item only when something on record says so: a trk key (trk-42) or an
outside key (ABC-526) in the git branch or the first prompt, or, for the workstream only, a working folder inside the
workstream's local repo. No match, or more than one candidate, leaves the session unlinked.

Nothing here writes to the database or to any file. resolve() returns what it found; the caller stores ids, never text.
"""
import os
import re

READ_MAX = 4096        # bytes read from .git or HEAD
WALK_MAX = 25          # folders climbed looking for .git
TEXT_MAX = 20000       # characters of prompt text looked at
BRANCH_MAX = 255

OUTSIDE = re.compile(r'(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,9}-[0-9]{1,6}(?![A-Za-z0-9])')
LOWER = re.compile(r'(?<![A-Za-z0-9])[a-z][a-z0-9]{1,9}-[0-9]{1,6}(?![A-Za-z0-9])')
TRK_KEY = re.compile(r'(?<![A-Za-z0-9])trk(?:[-:#]\s?|\s+item\s+)([0-9]{1,9})(?![A-Za-z0-9])', re.I)

# the same rule as HIDDEN_SQL in cli.py: a parked flag, or a status that is done, closed or parked
LIVE_WS = "(w.id IS NULL OR (w.parked=0 AND w.status NOT IN ('done','closed','parked')))"


def _outside_keys(text):
    return [k for k in OUTSIDE.findall(text) if not k.startswith('TRK-')]  # TRK-42 is a trk key, counted once


def find_keys(text):
    """Keys in text, in order of appearance, no repeats: 'trk-<id>' (trk-42, trk:42, trk#42, trk item 42, any case) and
    outside keys such as ABC-526 (upper case only). A bare #42 is not a key: it is usually a pull request."""
    if not isinstance(text, str) or not text:
        return []
    text = text[:TEXT_MAX]
    found = [(m.start(), 'trk-%d' % int(m.group(1))) for m in TRK_KEY.finditer(text)]
    found += [(m.start(), m.group(0)) for m in OUTSIDE.finditer(text) if not m.group(0).startswith('TRK-')]
    out = []
    for _, k in sorted(found):
        if k not in out:
            out.append(k)
    return out


def branch_keys(branch, kmap):
    """find_keys(branch) plus lower-case outside keys, which is how Linear and Jira name branches (user/abc-526-fix).
    A lower-case token counts only when an item already claims its upper-case form."""
    out = find_keys(branch)
    if isinstance(branch, str):
        for m in LOWER.finditer(branch[:TEXT_MAX]):
            k = m.group(0).upper()
            if not k.startswith('TRK-') and k in kmap and k not in out:
                out.append(k)
    return out


def item_keys(db):
    """{key: [item_id, ...]} for open or waiting items whose workstream is live. Every item has 'trk-<id>'. An outside
    key is any ABC-526 token in the item's source_link or title. A key claimed by several items maps to all of them."""
    out = {}
    rows = db.execute("SELECT i.id, i.title, i.source_link FROM items i LEFT JOIN workstreams w ON w.id=i.ws_id "
                      "WHERE i.status IN ('open','waiting') AND " + LIVE_WS + " ORDER BY i.id").fetchall()
    for r in rows:
        out.setdefault('trk-%d' % r[0], []).append(r[0])
        for k in _outside_keys('%s %s' % (r[2] or '', r[1] or '')):
            if r[0] not in out.setdefault(k, []):
                out[k].append(r[0])
    return out


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as f:
            return f.read(READ_MAX).decode('utf-8', errors='replace')
    except (OSError, ValueError):
        return None


def git_branch(cwd):
    """The checked-out branch of the repo that holds cwd, read from .git/HEAD with no subprocess; None for a detached
    HEAD, no repo or anything unreadable. Follows a worktree's `.git` file. Never raises."""
    try:
        if not isinstance(cwd, str) or not cwd or '\0' in cwd or not os.path.isabs(cwd):
            return None
        d = os.path.normpath(cwd)
        for _ in range(WALK_MAX):
            g = os.path.join(d, '.git')
            if os.path.isdir(g):
                head = os.path.join(g, 'HEAD')
            elif os.path.isfile(g):
                txt = _read(g)
                first = (txt or '').splitlines()[0] if txt else ''
                if not first.startswith('gitdir:'):
                    return None
                gd = first[7:].strip()
                if not gd:
                    return None
                head = os.path.join(os.path.join(d, gd), 'HEAD')  # a relative gitdir is relative to the .git file's folder
            else:
                parent = os.path.dirname(d)
                if parent == d:
                    return None
                d = parent
                continue
            txt = _read(head)
            first = (txt or '').splitlines()[0] if txt else ''
            if first.startswith('ref: refs/heads/'):
                name = first[16:].strip()
                return name[:BRANCH_MAX] or None
            return None
        return None
    except Exception:
        return None


def _live_repos(db):
    """[(real path, ws_id, title)] for live workstreams whose repo is a local absolute or ~/ path."""
    out = []
    rows = db.execute("SELECT w.id, w.title, w.repo FROM workstreams w WHERE w.repo IS NOT NULL AND w.parked=0 "
                      "AND w.status NOT IN ('done','closed','parked') ORDER BY w.id").fetchall()
    for r in rows:
        repo = (r[2] or '').strip()
        if not repo or '\0' in repo:
            continue
        if repo[0] == '~':
            if repo != '~' and not repo.startswith('~/'):
                continue  # ~name would be another user's home
            repo = os.path.expanduser(repo)
        if not repo.startswith('/'):
            continue  # a GitHub slug or a relative path
        try:
            out.append((os.path.realpath(repo), r[0], r[1]))
        except (OSError, ValueError):
            continue
    return out


def _empty():
    return {'item_id': None, 'ws_id': None, 'source': None, 'candidates': []}


def _matches(keys, kmap, where):
    """[(item_id, key, where)] for the keys that name a live item, one entry per item."""
    seen, out = set(), []
    for k in keys:
        for iid in kmap.get(k, ()):
            if iid not in seen:
                seen.add(iid)
                out.append((iid, k, where))
    return out


def resolve(db, cwd=None, branch=None, text=None, kmap=None):
    """-> {item_id, ws_id, source ('key'|'repo'|None), candidates: [{item_id, ws_id, title, why}]}.
    Keys in the branch win over keys in the text. Exactly one item: an item link. Several: no link, all listed.
    No key at all: the folder rule gives a workstream (never an item) when cwd is inside one live workstream's repo.
    kmap is an item_keys() result to reuse across calls. Never raises."""
    res = _empty()
    try:
        kmap = item_keys(db) if kmap is None else kmap
        hits = []
        for keys, where in ((branch_keys(branch, kmap), 'branch'), (find_keys(text), 'prompt')):
            hits = _matches(keys, kmap, where)
            if hits:
                break
        if hits:
            for iid, key, where in hits:
                r = db.execute('SELECT i.title, i.ws_id FROM items i WHERE i.id=?', (iid,)).fetchone()
                if r:
                    res['candidates'].append({'item_id': iid, 'ws_id': r[1], 'title': r[0], 'why': 'key %s in %s' % (key, where)})
            if len(res['candidates']) == 1:
                c = res['candidates'][0]
                res.update(item_id=c['item_id'], ws_id=c['ws_id'], source='key')
            return res
        if isinstance(cwd, str) and cwd and '\0' not in cwd and os.path.isabs(cwd):
            real = os.path.realpath(cwd)
            best, depth = [], -1
            for path, wid, title in _live_repos(db):
                try:
                    inside = os.path.commonpath([real, path]) == path
                except ValueError:
                    inside = False
                if not inside:
                    continue
                n = len(path)
                if n > depth:
                    best, depth = [(wid, title)], n
                elif n == depth:
                    best.append((wid, title))
            res['candidates'] = [{'item_id': None, 'ws_id': w, 'title': t, 'why': 'folder is inside the workstream repo'}
                                 for w, t in best]
            if len(best) == 1:
                res.update(ws_id=best[0][0], source='repo')
        return res
    except Exception:
        return _empty()
