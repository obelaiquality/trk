"""Read-only OpenSpec support for trk. Python 3.9+ stdlib only, no network.

spec_root() decides whether a workstream's repo holds an openspec/ folder. summary() reads it in plain Python.
validate() is the one optional call to the openspec CLI, and it only ever runs `openspec validate`.
Nothing here writes to the database or to any file.
"""
import os
import re

# trk never runs init, update, archive, feedback, install or store: they write files, post to the internet or
# download code. `validate` only reads. Anything not in this tuple is refused before a process starts.
ALLOWED = ('validate',)

SAFE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
READ_MAX = 256 * 1024
MAX_CHANGES = 200
MAX_SPECS = 500
MAX_ARCHIVE = 10000
TITLE_MAX = 120
OUT_MAX = 1024 * 1024
TASK_LINE = re.compile(r'^\s*[-*]\s+\[( |x|X)\]\s')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')


def _safe(name):
    return isinstance(name, str) and SAFE_NAME.fullmatch(name) is not None


def spec_root(repo):
    """The real path of the repo folder when it holds a real openspec/ folder, else None. Never raises."""
    try:
        if not isinstance(repo, str):
            return None
        repo = repo.strip()
        if not repo or '\0' in repo:
            return None
        if repo[0] == '~':
            if repo != '~' and not repo.startswith('~/'):
                return None  # ~name would look in another user's home
            repo = os.path.expanduser(repo)
        if not repo.startswith('/'):
            return None  # a GitHub slug, a relative path or an unexpanded ~
        real = os.path.realpath(repo)
        if not os.path.isdir(real):
            return None
        spec = os.path.join(real, 'openspec')
        if os.path.islink(spec) or not os.path.isdir(spec):
            return None
        inside = os.path.realpath(spec)
        if os.path.commonpath([real, inside]) != real or inside == real:
            return None
        return real
    except (OSError, ValueError, TypeError):
        return None


def _read(path):
    """Up to READ_MAX bytes of a regular, non-symlink file as text, or None."""
    try:
        st = os.lstat(path)
        if not os.path.isfile(path) or os.path.islink(path) or (st.st_mode & 0o170000) != 0o100000:
            return None
        # O_NOFOLLOW: a symlink swapped in after the checks above is refused, not followed.
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as f:
            if (os.fstat(f.fileno()).st_mode & 0o170000) != 0o100000:
                return None
            data = f.read(READ_MAX)
        return data.decode('utf-8', errors='replace')
    except (OSError, ValueError):
        return None


def _dirs(path):
    """Names of the real (non-symlink) subfolders of path, safe names only. May raise OSError."""
    out = []
    if os.path.islink(path):
        return out
    with os.scandir(path) as it:
        for e in it:
            try:
                if e.is_symlink() or not e.is_dir(follow_symlinks=False) or not _safe(e.name):
                    continue
                out.append(e.name)
            except OSError:
                continue
    return out


def _title(text, fallback):
    if text:
        for line in text.splitlines():
            s = line.strip()
            if s.startswith('#'):
                t = CONTROL.sub(' ', s.lstrip('#')).strip()
                if t:
                    return t[:TITLE_MAX]
                break
    return fallback[:TITLE_MAX]


def _tasks(text):
    done = total = 0
    for line in (text or '').splitlines():
        m = TASK_LINE.match(line)
        if m:
            total += 1
            if m.group(1) in ('x', 'X'):
                done += 1
    return done, total


def _mtime(paths):
    best = 0.0
    for p in paths:
        try:
            best = max(best, os.lstat(p).st_mtime)
        except OSError:
            continue
    if not best:
        return ''
    import time
    return time.strftime('%Y-%m-%d', time.localtime(best))


def _change(cdir, name):
    proposal = os.path.join(cdir, 'proposal.md')
    design = os.path.join(cdir, 'design.md')
    tasks = os.path.join(cdir, 'tasks.md')
    sdir = os.path.join(cdir, 'specs')
    done, total = _tasks(_read(tasks))
    has_specs = False
    try:
        has_specs = bool(_dirs(sdir))
    except OSError:
        pass

    def has(p):
        return os.path.isfile(p) and not os.path.islink(p)

    status = 'planning' if total == 0 else ('complete' if done == total else 'in-progress')
    return {'name': name, 'title': _title(_read(proposal), name), 'tasks_done': done, 'tasks_total': total,
            'status': status,
            'has': {'proposal': has(proposal), 'design': has(design), 'tasks': has(tasks), 'specs': has_specs},
            'updated': _mtime([cdir, proposal, design, tasks])}


def summary(root):
    """What is in <root>/openspec, read in plain Python. Bad entries are skipped; a missing folder gives empty counts."""
    base = os.path.join(root, 'openspec')
    out = {'root': root, 'changes': [], 'specs': 0, 'archived': 0, 'last_archived': None, 'ready': [], 'truncated': False}
    cdir = os.path.join(base, 'changes')
    try:
        names = sorted(n for n in _dirs(cdir) if n != 'archive')
    except OSError:
        names = []
    if len(names) > MAX_CHANGES:
        names = names[:MAX_CHANGES]
        out['truncated'] = True
    for n in names:
        try:
            c = _change(os.path.join(cdir, n), n)
        except (OSError, ValueError):
            continue
        out['changes'].append(c)
        if c['tasks_total'] > 0 and c['tasks_done'] == c['tasks_total']:
            out['ready'].append(n)
    try:
        arch = _dirs(os.path.join(cdir, 'archive'))
        if len(arch) > MAX_ARCHIVE:
            arch = sorted(arch)[-MAX_ARCHIVE:]
            out['truncated'] = True
        out['archived'] = len(arch)
        out['last_archived'] = max(arch) if arch else None
    except OSError:
        pass
    try:
        n = 0
        for cap in _dirs(os.path.join(base, 'specs')):
            sp = os.path.join(base, 'specs', cap, 'spec.md')
            if os.path.isfile(sp) and not os.path.islink(sp):
                n += 1
                if n >= MAX_SPECS + 1:
                    out['truncated'] = True
                    n = MAX_SPECS
                    break
        out['specs'] = n
    except OSError:
        pass
    return out


def _issue_text(i):
    if isinstance(i, dict):
        msg = str(i.get('message') or i.get('msg') or '')
        path = i.get('path')
        s = '%s: %s' % (path, msg) if path and msg else (msg or str(path or ''))
    else:
        s = str(i)
    return CONTROL.sub(' ', s)[:300]


def validate(root, name=None, timeout=30):
    """Run `openspec validate` for one change, or for everything when name is None. Never raises.
    Returns {"ok": True|False, "passed", "failed", "items"} or {"ok": None, "error": "..."}."""
    import shutil
    import subprocess
    import json
    sub = 'validate'
    if sub not in ALLOWED:
        return {'ok': None, 'error': 'subcommand not allowed'}
    try:
        exe = shutil.which('openspec')
        if not exe:
            return {'ok': None, 'error': 'openspec CLI not found'}
        if not isinstance(root, str) or not os.path.isdir(os.path.join(root, 'openspec')):
            return {'ok': None, 'error': 'no openspec folder in the repo'}
        if name is None:
            argv = [exe, sub, '--all', '--strict', '--json', '--no-interactive']
        else:
            if not _safe(name) or name == 'archive':
                return {'ok': None, 'error': 'not a valid change name'}
            cpath = os.path.join(root, 'openspec', 'changes', name)
            if os.path.islink(cpath) or not os.path.isdir(cpath):
                return {'ok': None, 'error': 'no such change: %s' % name}
            argv = [exe, sub, name, '--strict', '--json', '--no-interactive']
        env = dict(os.environ)
        env.update({'DO_NOT_TRACK': '1', 'OPENSPEC_TELEMETRY': '0', 'CI': '1'})
        try:
            p = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=env, timeout=timeout, shell=False)
        except subprocess.TimeoutExpired:
            return {'ok': None, 'error': 'openspec validate timed out after %ss' % timeout}
        except (OSError, ValueError) as e:
            return {'ok': None, 'error': 'could not run openspec: %s' % e.__class__.__name__}
        raw = (p.stdout or b'')[:OUT_MAX]
        try:
            data = json.loads(raw.decode('utf-8', errors='replace'))
            totals = data['summary']['totals']
            failed = int(totals['failed'])
            passed = int(totals['passed'])
        except (ValueError, KeyError, TypeError):
            return {'ok': None, 'error': 'openspec validate did not print the expected JSON'}
        items = []
        for it in (data.get('items') or [])[:MAX_CHANGES + MAX_SPECS]:
            if not isinstance(it, dict):
                continue
            issues = it.get('issues') if isinstance(it.get('issues'), list) else []
            items.append({'id': CONTROL.sub(' ', str(it.get('id', '')))[:120], 'valid': bool(it.get('valid')),
                          'issues': [_issue_text(i) for i in issues[:20]]})
        return {'ok': failed == 0, 'passed': passed, 'failed': failed, 'items': items}
    except Exception as e:  # never let a check break the board
        return {'ok': None, 'error': 'validate failed: %s' % e.__class__.__name__}
