"""Pictures and videos in markdown text: ![caption](NAME/rel/path.png), where NAME is a media folder (config media_dirs, or
`media`: the folder `media` next to the database). Imported only when used. trk/ui/js/md.js holds the same path rule."""
import hashlib, os, re

TYPES = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp', 'gif': 'image/gif',
         'mp4': 'video/mp4', 'webm': 'video/webm', 'mov': 'video/quicktime'}
MAX_BYTES = 500 * 1024 * 1024
CHUNK = 64 * 1024
NAME_RE = re.compile(r'[a-z0-9-]{1,30}')
SEG_RE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.,@+=~-]*')
# bounded on both sides, so a scan of hostile text stays linear
EMBED_RE = re.compile(r'!\[([^\]\n]{0,300})\]\(([^()\s]{1,300})\)')


def valid(path):
    """(NAME, rel) of a well-formed media path, else None. It says nothing about the file."""
    if not isinstance(path, str) or len(path) > 300:
        return None
    segs = path.split('/')
    if len(segs) < 2 or not NAME_RE.fullmatch(segs[0]) or not all(SEG_RE.fullmatch(s) for s in segs[1:]):
        return None
    return (segs[0], '/'.join(segs[1:])) if ctype(path) else None


def ctype(path):
    return TYPES.get(path.rsplit('.', 1)[-1].lower()) if '.' in path.rsplit('/', 1)[-1] else None


def find(path, dirs):
    """The real file behind a media path, or None: it must stay inside its folder after every symlink is followed."""
    v = valid(path)
    if not v or v[0] not in dirs:
        return None
    base = os.path.realpath(dirs[v[0]])
    real = os.path.realpath(os.path.join(base, v[1]))
    return real if real.startswith(base + os.sep) and ctype(real) and os.path.isfile(real) else None


def embeds(text):
    """[(caption, target)] of every ![..](..) in the text, valid path or not."""
    return EMBED_RE.findall(text) if text and '![' in text else []


def first(text):
    """The first valid media path in the text, or None."""
    return next((p for _, p in embeds(text) if valid(p)), None)


def byte_range(header, size):
    """One `Range: bytes=` request -> (start, end), both included; None: send it all; False: cannot be met (416)."""
    m = re.fullmatch(r'bytes=(\d{0,18})-(\d{0,18})', (header or '').strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    if not m.group(1):
        n = min(int(m.group(2)), size)
        return (size - n, size - 1) if n else False
    start, end = int(m.group(1)), int(m.group(2)) if m.group(2) else size - 1
    if start >= size:
        return False
    return (start, min(end, size - 1)) if start <= end else None


def store(src, folder, name=None):
    """Copy a file into folder under a cleaned name that carries a hash of the content, so nothing is overwritten.
    Returns the stored file's name."""
    base = name or os.path.basename(src)
    stem, ext = os.path.splitext(base)
    if ext[1:].lower() not in TYPES:  # --as may leave the extension out
        stem, ext = base, os.path.splitext(src)[1]
    ext = ext.lower()
    if ext[1:] not in TYPES:
        raise ValueError('only %s can be attached' % ', '.join(sorted(TYPES)))
    if os.path.getsize(src) > MAX_BYTES:
        raise ValueError('the file is larger than %d MB' % (MAX_BYTES >> 20))
    stem = re.sub(r'[^a-z0-9]+', '-', stem.lower())[:60].strip('-') or 'picture'
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, '.%d.tmp' % os.getpid())
    h = hashlib.sha256()
    try:
        with open(src, 'rb') as f, open(tmp, 'xb') as out:
            for block in iter(lambda: f.read(CHUNK), b''):
                h.update(block)
                out.write(block)
        for n in (8, 64):  # the whole hash if 8 characters of it ever name another content
            final = '%s-%s%s' % (stem, h.hexdigest()[:n], ext)
            p = os.path.join(folder, final)
            if not os.path.lexists(p):
                os.replace(tmp, p)
                return final
            if os.path.isfile(p) and digest(p) == h.hexdigest():
                return final
        raise ValueError('%s exists with other content' % final)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(CHUNK), b''):
            h.update(block)
    return h.hexdigest()


def matches_attachment(path):
    """Verify store()'s digest suffix when present. Legacy names have no checksum."""
    suffix = re.search(r'-([0-9a-f]{8}|[0-9a-f]{64})$', os.path.splitext(path)[0])
    if not suffix:
        return True
    try:
        return os.path.getsize(path) <= MAX_BYTES and digest(path).startswith(suffix[1])
    except OSError:
        return False
