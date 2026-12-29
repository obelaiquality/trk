"""Playtests (docs/PLAYTESTS.md): one card of at most 7 short questions about one build. Imported only by the commands that need it.

A card holds questions. A question names the rows that wait for its answer. A person answers on the page (`#/play/<id>`), or an
agent relays the exact words with `trk play answer`. Nothing happens to a row when an answer comes in, because a person can change
the answer. `finish` writes one event for each answered row and moves the rows on, in one transaction.

The tables are written only here. They are not in C.TABLES, so `trk set` and `trk add` cannot mark a card done without finish.
`want` (what the team hopes for) stays out of every JSON that a player could read, until the card is done: card_json is the only
place that decides it.
"""
import json
import os
import re

from trk import cli as C

MAX_QUESTIONS = 7
MAX_ASK, MAX_LOOK, MAX_PLACE = 120, 160, 60
MAX_BUILD, MAX_START, MAX_INTRO = 80, 200, 200
MAX_WORDS, MAX_PLAYER, MAX_LABEL = 1000, 40, 24
DEFAULT_OPTIONS = ['Yes', 'No']
NOT_SURE = 'Not sure'
OPEN_CARD = ('draft', 'ready')       # a card that still asks: a row on it is not moved by another card
GONE = ('done', 'closed')            # rows in these statuses count as closed
FIELD_KEYS = ('rows', 'place', 'look', 'picture', 'options', 'want', 'at', 'start', 'intro', 'words', 'player')
CTRL = re.compile('[\x00-\x08\x0b-\x1f\x7f-\x9f]')


def word():
    """What the profile calls a card: `game` shows Playtest, `software` shows Acceptance check. Commands and routes are the same."""
    return 'Playtest' if C.config().get('stage_profile') == 'game' else 'Acceptance check'


def one_line(s):
    return ' '.join(C.plain(s).split())


def clean_words(s):
    """The player's own words: line breaks stay, control characters go."""
    s = CTRL.sub('', (s or '').replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' '))
    return '\n'.join(line.rstrip() for line in s.strip().split('\n'))


def short(s, field, limit, required=False):
    s = one_line(s)
    if not s:
        if required:
            raise C.UsageError('%s is needed' % field)
        return None
    if len(s) > limit:
        raise C.UsageError('%s has %d characters; the limit is %d. Say it shorter' % (field, len(s), limit))
    return s


# ---------------------------------------------------------------- checks

def check_ask(text):
    ask = short(text, 'the question', MAX_ASK, True)
    if not ask.endswith('?') or ask.count('?') != 1:
        raise C.UsageError('a question has one question mark, at the end: "%s"' % C.trunc(ask, 60))
    return ask


def check_options(raw):
    if raw is None or not str(raw).strip():
        return list(DEFAULT_OPTIONS)
    labels = [one_line(x) for x in str(raw).split('|')]
    if not 2 <= len(labels) <= 3 or not all(labels):
        raise C.UsageError('options needs 2 or 3 short labels split by |, for example options="Yes|Almost|No"')
    if any(len(x) > MAX_LABEL for x in labels):
        raise C.UsageError('an option label has more than %d characters; use short words' % MAX_LABEL)
    low = [x.casefold() for x in labels]
    if len(set(low)) != len(low) or NOT_SURE.casefold() in low:
        raise C.UsageError('option labels must differ from each other, and "%s" is always there already' % NOT_SURE)
    return labels


def check_want(raw, options):
    if raw is None or not str(raw).strip():
        return None
    hit = next((o for o in options if o.casefold() == one_line(raw).casefold()), None)
    if hit is None:
        raise C.UsageError('want=%r is not one of the options: %s' % (one_line(raw), ' | '.join(options)))
    return hit


def check_picture(path):
    """A media path (as trk attach keeps it) or a file that trk copies into media/play."""
    if path is None or not str(path).strip():
        return None
    from trk import media
    path = str(path).strip()
    if media.valid(path):
        if not media.find(path, C.media_dirs()):
            raise C.UsageError('picture %r is not in a media folder: save the file there first (trk attach copies it)' % path)
        return path
    if os.path.isfile(os.path.expanduser(path)):
        try:
            name = media.store(os.path.expanduser(path), os.path.join(C.media_dirs()['media'], 'play'))
        except (OSError, ValueError) as e:
            raise C.UsageError('picture %s: %s' % (path, getattr(e, 'strerror', None) or e))
        return 'media/play/' + name
    raise C.UsageError('picture %r is neither a picture in a media folder (NAME/file.png) nor a file' % path)


def parse_ids(raw):
    ids = []
    for part in re.split(r'[,\s]+', str(raw or '').strip()):
        if not part:
            continue
        if not C.is_id(part):
            raise C.UsageError('rows=%r: %r is not a row number' % (raw, part))
        if int(part) not in ids:
            ids.append(int(part))
    if not ids:
        raise C.UsageError('a question needs rows=ID,ID: the rows that wait for its answer')
    return ids


def card_row(db, pid):
    r = db.execute('SELECT * FROM playtests WHERE id=?', (pid,)).fetchone() if C.is_id(str(pid)) else None
    if r is None:
        raise C.TrkError('there is no %s card %s (see: trk play)' % (word().lower(), pid))
    return r


def question_row(db, qid):
    r = db.execute('SELECT * FROM play_questions WHERE id=?', (qid,)).fetchone() if C.is_id(str(qid)) else None
    if r is None:
        raise C.TrkError('there is no question %s (see: trk play <card>)' % qid)
    return r


def board_event(db, actor, text):
    C.add_event(db, None, None, actor, None, 'note', text)


# ---------------------------------------------------------------- writes (the caller owns the transaction)

def do_new(db, build, start, intro, actor):
    row = {'build': short(build, 'the build', MAX_BUILD, True), 'start': short(start, 'start', MAX_START),
           'intro': short(intro, 'intro', MAX_INTRO), 'actor': actor}
    pid = C.create_row(db, 'playtests', row, actor, event=False)
    board_event(db, actor, '%s card %d created for %s' % (word(), pid, row['build']))
    return pid


def do_ask(db, pid, ask, rows, actor, place=None, look=None, picture=None, options=None, want=None, at=None):
    card = card_row(db, pid)
    if card['status'] == 'done':
        raise C.TrkError('card %d is done and takes no new question: trk play reopen %d first' % (pid, pid))
    n = db.execute('SELECT count(*) FROM play_questions WHERE play_id=?', (pid,)).fetchone()[0]
    if n >= MAX_QUESTIONS:
        raise C.TrkError('card %d already has %d questions, the most a card holds: split the card or drop a question' % (pid, MAX_QUESTIONS))
    ask = check_ask(ask)
    ids = parse_ids(rows)
    found = {r['id']: r for r in db.execute('SELECT id, status FROM workstreams WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}
    missing = [i for i in ids if i not in found]
    if missing:
        raise C.TrkError('rows=%s: no such row' % ','.join(map(str, missing)))
    if all(found[i]['status'] in GONE for i in ids):
        raise C.TrkError('every row of this question is done or closed: a question needs at least one open row')
    opts = check_options(options)
    want = check_want(want, opts)
    pos = n + 1
    if at not in (None, ''):
        if not C.is_id(str(at)) or not 1 <= int(at) <= n + 1:
            raise C.UsageError('at=%s is not a place from 1 to %d' % (at, n + 1))
        pos = int(at)
    row = {'play_id': pid, 'pos': pos, 'place': short(place, 'place', MAX_PLACE), 'ask': ask, 'look': short(look, 'look', MAX_LOOK),
           'picture': check_picture(picture), 'options': json.dumps(opts), 'want': want}
    db.execute('UPDATE play_questions SET pos=pos+1 WHERE play_id=? AND pos>=?', (pid, pos))
    qid = C.create_row(db, 'play_questions', row, actor, event=False)
    db.executemany('INSERT INTO play_question_rows(question_id, ws_id) VALUES(?,?)', [(qid, i) for i in ids])
    return qid


def do_drop(db, qid, actor):
    q = question_row(db, qid)
    card = card_row(db, q['play_id'])
    if card['status'] == 'done':
        raise C.TrkError('card %d is done: trk play reopen %d first' % (card['id'], card['id']))
    if db.execute('SELECT 1 FROM play_answers WHERE question_id=?', (q['id'],)).fetchone():
        raise C.TrkError('question %d has an answer, so it cannot be dropped' % q['id'])
    # create_row and update_row cannot delete: the one delete in this module, for a question that nobody has answered
    db.execute('DELETE FROM play_question_rows WHERE question_id=?', (q['id'],))
    db.execute('DELETE FROM play_questions WHERE id=?', (q['id'],))
    db.execute('UPDATE play_questions SET pos=pos-1 WHERE play_id=? AND pos>?', (q['play_id'], q['pos']))
    return q['play_id']


def do_ready(db, pid, actor):
    card = card_row(db, pid)
    if card['status'] != 'draft':
        raise C.TrkError('card %d is already %s' % (pid, card['status']))
    if not db.execute('SELECT 1 FROM play_questions WHERE play_id=?', (pid,)).fetchone():
        raise C.TrkError('card %d has no question yet: trk play ask %d "<question>" rows=ID' % (pid, pid))
    C.update_row(db, 'playtests', pid, {'status': 'ready', 'ready_at': C.now_ts()}, actor, event=False)
    board_event(db, actor, '%s card %d is ready: %s' % (word(), pid, card['build']))


def do_reopen(db, pid, actor):
    card = card_row(db, pid)
    if card['status'] != 'done':
        raise C.TrkError('card %d is %s: only a done card can be opened again' % (pid, card['status']))
    C.update_row(db, 'playtests', pid, {'status': 'ready', 'done_at': None, 'report': None}, actor, event=False)
    board_event(db, actor, '%s card %d opened again: %s' % (word(), pid, card['build']))


def do_answer(db, qid, answer, words, player, via, actor):
    q = question_row(db, qid)
    card = card_row(db, q['play_id'])
    if card['status'] == 'done':
        raise C.TrkError('card %d is done and takes no answer: trk play reopen %d first' % (card['id'], card['id']))
    if card['status'] != 'ready':
        raise C.TrkError('card %d is a draft: mark it ready first (trk play ready %d)' % (card['id'], card['id']))
    options = json.loads(q['options']) + [NOT_SURE]
    label = one_line(answer)
    hit = next((o for o in options if o.casefold() == label.casefold()), None)
    if hit is None:
        raise C.UsageError('answer %r is not one of: %s' % (label, ' | '.join(options)))
    words = clean_words(words)
    if len(words) > MAX_WORDS:
        raise C.UsageError('the words have %d characters; the limit is %d' % (len(words), MAX_WORDS))
    if via == 'relay' and not words:
        raise C.UsageError('an answer written for a person needs words="<their exact words>"; an agent must not guess what they said')
    player = short(player, 'player', MAX_PLAYER) or 'me'
    last = db.execute('SELECT * FROM play_answers WHERE question_id=? AND player=? ORDER BY id DESC LIMIT 1', (qid, player)).fetchone()
    if last and last['answer'] == hit and (last['words'] or '') == words and last['via'] == via:
        return last['id']  # the same answer again (a blur with no change): nothing new is stored
    return C.create_row(db, 'play_answers', {'question_id': qid, 'player': player, 'answer': hit, 'words': words or None,
                                             'actor': actor, 'via': via}, actor, event=False)


# ---------------------------------------------------------------- reading

def latest(db, qid):
    """The last answer of each player, oldest player first. An earlier answer of the same player stays stored."""
    out = {}
    for a in db.execute('SELECT * FROM play_answers WHERE question_id=? ORDER BY id', (qid,)):
        out[a['player']] = a
    return list(out.values())


def row_info(db, ids):
    if not ids:
        return {}
    q = 'SELECT id, title, status, stage FROM workstreams WHERE id IN (%s)' % ','.join('?' * len(ids))
    return {r['id']: dict(r) for r in db.execute(q, list(ids))}


def questions_of(db, pid):
    out = []
    for q in db.execute('SELECT * FROM play_questions WHERE play_id=? ORDER BY pos, id', (pid,)):
        d = dict(q)
        d['options'] = json.loads(q['options'])
        d['row_ids'] = [r[0] for r in db.execute('SELECT ws_id FROM play_question_rows WHERE question_id=? ORDER BY ws_id', (q['id'],))]
        d['answers'] = [dict(a) for a in latest(db, q['id'])]
        out.append(d)
    return out


def summary(answers):
    """'Yes' for one player; 'Yes 2, No 1' for several."""
    if len(answers) <= 1:
        return answers[0]['answer'] if answers else ''
    counts = {}
    for a in answers:
        counts[a['answer']] = counts.get(a['answer'], 0) + 1
    return ', '.join('%s %d' % (k, v) for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def open_elsewhere(db, ws_id, pid):
    return db.execute('SELECT 1 FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id JOIN playtests p ON p.id=q.play_id '
                      "WHERE r.ws_id=? AND p.id<>? AND p.status IN ('draft','ready')", (ws_id, pid)).fetchone() is not None


def plan_finish(db, pid):
    """What finish would do, and what it will do: the page preview and the real finish read this one function.
    {moves: [{ws_id, set, title}], event_only: [ws_id], touched: {ws_id: [question]}, open_questions: n, answered_questions: n}."""
    from trk import reads
    qs = questions_of(db, pid)
    touched = {}
    for q in qs:
        if q['answers']:
            for w in q['row_ids']:
                touched.setdefault(w, []).append(q)
    info = row_info(db, touched)
    moves, event_only, held = [], [], []
    for w in sorted(touched):
        r = info[w]
        change = None
        reason = reads.review_stop(db, w) if r['status'] not in GONE else None
        if reason:
            held.append(dict(ws_id=w, reason=reason))
        elif r['status'] in GONE or open_elsewhere(db, w, pid):
            change = None
        elif r['stage'] == 'playtest':
            change = {'stage': 'ready', 'waiting_on': None}
        elif r['stage'] is None and r['status'] == 'waiting':
            change = {'status': 'in_progress', 'waiting_on': None, 'waiting_reason': None}
        if change is None:
            event_only.append(w)
        else:
            moves.append({'ws_id': w, 'title': r['title'], 'set': change})
    return {'moves': moves, 'event_only': event_only, 'held': held, 'touched': touched, 'info': info,
            'answered_questions': sum(1 for q in qs if q['answers']), 'open_questions': sum(1 for q in qs if not q['answers'])}


def do_finish(db, pid, actor):
    card = card_row(db, pid)
    if card['status'] != 'ready':
        raise C.TrkError('card %d is %s: only a ready card can be finished' % (pid, card['status']))
    plan = plan_finish(db, pid)
    if not plan['answered_questions']:
        raise C.TrkError('card %d has no answer yet, so there is nothing to finish' % pid)
    by_move = {m['ws_id']: m for m in plan['moves']}
    for w, qs in plan['touched'].items():
        bits = []
        for q in qs:
            line = '"%s" %s' % (q['ask'], summary(q['answers']))
            said = [a['words'] for a in q['answers'] if a['words']]
            bits.append(line + (' (%s)' % ' / '.join('"%s"' % one_line(x) for x in said) if said else ''))
        C.add_event(db, w, None, actor, None, 'note', '%s %s, card %d: %s' % (word(), card['build'], pid, '; '.join(bits)))
        if w in by_move:
            first = qs[0]
            fields = dict(by_move[w]['set'], next_step='Act on the playtest answer: "%s" %s' % (first['ask'], summary(first['answers'])))
            C.update_row(db, 'workstreams', w, fields, actor)
    report = {'moved': [m['ws_id'] for m in plan['moves']], 'event_only': plan['event_only'], 'unanswered': plan['open_questions']}
    if plan['held']:
        report['held'] = plan['held']
    C.update_row(db, 'playtests', pid, {'status': 'done', 'done_at': C.now_ts(), 'report': json.dumps(report)}, actor, event=False)
    board_event(db, actor, '%s card %d finished: %d rows moved, %d with an event only, %d questions with no answer'
                % (word(), pid, len(report['moved']), len(report['event_only']), report['unanswered']))
    return report


def tx(db, fn, *a, **k):
    with C.board_change(db):
        return fn(db, *a, **k)


# ---------------------------------------------------------------- the one serializer (CLI --json, the API, the row panel)

def hoped(q, answer):
    if not q['want'] or answer['answer'] == NOT_SURE:
        return None  # "Not sure" is neither as hoped nor not as hoped
    return answer['answer'] == q['want']


def card_json(db, pid, reveal=False):
    """One card as plain data. `want` is in it only when the card is done, or when reveal is true (trk play --all)."""
    card = card_row(db, pid)
    done = card['status'] == 'done'
    show = done or reveal
    qs = questions_of(db, pid)
    ids = {w for q in qs for w in q['row_ids']}
    info = row_info(db, ids)
    out_q = []
    for q in qs:
        counts = {}
        for a in q['answers']:
            counts[a['answer']] = counts.get(a['answer'], 0) + 1
        answers = [{'id': a['id'], 'ts': a['ts'], 'player': a['player'], 'answer': a['answer'], 'words': a['words'], 'via': a['via'],
                    **({'as_hoped': hoped(q, a)} if show and q['want'] else {})} for a in q['answers']]
        d = {'id': q['id'], 'pos': q['pos'], 'place': q['place'], 'ask': q['ask'], 'look': q['look'], 'picture': q['picture'],
             'options': q['options'], 'rows': [info[w] for w in q['row_ids'] if w in info], 'answers': answers, 'counts': counts,
             'players': len(q['answers'])}
        if show:
            d['want'] = q['want']
        out_q.append(d)
    out = {'id': card['id'], 'ts': card['ts'], 'build': card['build'], 'start': card['start'], 'intro': card['intro'],
           'status': card['status'], 'ready_at': card['ready_at'], 'done_at': card['done_at'], 'word': word(), 'questions': out_q,
           'answered': sum(1 for q in out_q if q['answers']), 'total': len(out_q)}
    if done:
        rep = json.loads(card['report'] or '{}')
        out['report'] = rep
        out['moved'] = [dict(info2) for info2 in row_info(db, set(rep.get('moved', [])) | set(rep.get('event_only', []))).values()]
        for m in out['moved']:
            m['moved'] = m['id'] in rep.get('moved', [])
    else:
        plan = plan_finish(db, pid)
        out['plan'] = {'moves': len(plan['moves']), 'event_only': len(plan['event_only']), 'open_questions': plan['open_questions']}
        if plan['held']:
            out['plan']['held'] = plan['held']
    return out


def rows_waiting(db, qs):
    return {w for q in qs for w in q['row_ids'] if q.get('_info', {}).get(w)}


def list_cards(db):
    out = []
    for c in db.execute('SELECT * FROM playtests ORDER BY CASE status WHEN \'ready\' THEN 0 WHEN \'draft\' THEN 1 ELSE 2 END, id DESC'):
        qs = questions_of(db, c['id'])
        rows = {w for q in qs for w in q['row_ids']}
        out.append({'id': c['id'], 'ts': c['ts'], 'build': c['build'], 'intro': c['intro'], 'status': c['status'],
                    'questions': len(qs), 'answered': sum(1 for q in qs if q['answers']), 'rows': len(rows)})
    return out


def api_list(db):
    cards = list_cards(db)
    return {'word': word(), 'playtests': cards,
            'open_questions': sum(c['questions'] - c['answered'] for c in cards if c['status'] == 'ready')}


def api_card(db, pid):
    return card_json(db, pid) if db.execute('SELECT 1 FROM playtests WHERE id=?', (pid,)).fetchone() else None


def api_answer(db, data, actor):
    extra = set(data) - {'question_id', 'answer', 'words', 'player'}
    if extra:
        raise C.TrkError('POST /api/play/answers takes question_id, answer, words and player, not %s' % ', '.join(sorted(extra)))
    qid, answer = data.get('question_id'), data.get('answer')
    if isinstance(qid, bool) or not isinstance(qid, int) or not isinstance(answer, str):
        raise C.TrkError('question_id must be a number and answer must be text')
    for k in ('words', 'player'):
        if data.get(k) is not None and not isinstance(data[k], str):
            raise C.TrkError('%s must be text' % k)
    with C.board_change(db):
        q = question_row(db, qid)
        do_answer(db, qid, answer, data.get('words'), data.get('player'), 'ui', actor)  # the page writes via ui, and only the page
    return card_json(db, q['play_id'])


def api_patch(db, pid, data, actor):
    extra = set(data) - {'status'}
    if extra or data.get('status') not in ('done', 'ready'):
        raise C.TrkError('PATCH /api/play/<id> takes status: "done" or "ready"')
    report = None
    with C.board_change(db):
        card = card_row(db, pid)
        if data['status'] == 'done':
            report = do_finish(db, pid, actor)
        elif card['status'] == 'done':
            do_reopen(db, pid, actor)
        else:
            do_ready(db, pid, actor)
    out = card_json(db, pid)
    if report is not None:
        out['finished'] = report
    return out


def for_ws(db, ws_id):
    """The questions that name a row, with the answers: the section of the row panel. `want` is never in it."""
    out = []
    q = ('SELECT q.id, q.play_id, q.ask, q.pos, p.build, p.status FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id '
         'JOIN playtests p ON p.id=q.play_id WHERE r.ws_id=? ORDER BY p.id DESC, q.pos')
    for r in db.execute(q, (ws_id,)):
        ans = latest(db, r['id'])
        out.append({'play_id': r['play_id'], 'build': r['build'], 'status': r['status'], 'question_id': r['id'], 'ask': r['ask'],
                    'answer': summary(ans) or None, 'words': next((a['words'] for a in ans if a['words']), None)})
    return out


# ---------------------------------------------------------------- gaps, today, lint

def waiting_rows(db):
    """Rows that wait for play: the stage `playtest` (the page shows it as Awaiting playtest or Awaiting validation)."""
    return db.execute("SELECT id, title, priority FROM workstreams WHERE stage='playtest' AND parked=0 "
                      "AND status NOT IN ('done','closed','parked') ORDER BY id").fetchall()


def gaps(db):
    asked = {r[0] for r in db.execute("SELECT DISTINCT r.ws_id FROM play_question_rows r JOIN play_questions q ON q.id=r.question_id "
                                      "JOIN playtests p ON p.id=q.play_id WHERE p.status IN ('draft','ready')")}
    return [dict(r) for r in waiting_rows(db) if r['id'] not in asked]


def today_cards(db):
    """One action for each ready card: the questions with no answer and the open rows that wait for them."""
    out = []
    for c in db.execute("SELECT id, build FROM playtests WHERE status='ready' ORDER BY id"):
        qs = [q for q in questions_of(db, c['id'])]
        left = [q for q in qs if not q['answers']]
        ids = {w for q in left for w in q['row_ids']}
        open_rows = [r['id'] for r in row_info(db, ids).values() if r['status'] not in GONE]
        out.append({'id': c['id'], 'build': c['build'], 'questions': len(left), 'rows': len(open_rows), 'answered': len(qs) - len(left)})
    return out


# ---------------------------------------------------------------- command line

def split_fields(rest):
    """(positional words, {key: value}) of `<words...> key=value ...`: only the known keys are fields, so a question may hold an equals sign."""
    pos, f = [], {}
    for a in rest:
        m = re.match(r'(%s)=(.*)\Z' % '|'.join(FIELD_KEYS), a, re.S)
        if m:
            f[m.group(1)] = m.group(2)
        else:
            pos.append(a)
    return pos, f


def cmd_play(args):
    usage = ('usage: trk play [<id> [--all] [--json]]\n'
             '       trk play new "<build>" [start=".."] [intro=".."]\n'
             '       trk play ask <id> "<question>" rows=12,15 [place=".."] [look=".."] [picture=FILE] [options="Short|Long"] [want=".."] [at=N]\n'
             '       trk play drop <question> | ready <id> | finish <id> | reopen <id>\n'
             '       trk play answer <question> "<option>" words="<exact words>" [player=P1]\n'
             '       trk play gaps [--json]')
    pos, opts = C.parse(args, vals=('actor', 'session'), bools=('json', 'all'))
    if pos and pos[0] in ('new', 'ask', 'drop', 'ready', 'finish', 'reopen', 'answer', 'gaps'):
        sub, rest = pos[0], pos[1:]
        rest, f = split_fields(rest)
        return COMMANDS[sub](rest, f, opts, usage)
    if len(pos) > 1 or (pos and not C.is_id(pos[0])):
        raise C.UsageError(usage)
    db = C.connect()
    try:
        if not pos:
            return list_print(db, opts)
        return show_print(db, int(pos[0]), opts)
    finally:
        db.close()


def list_print(db, opts):
    cards = list_cards(db)
    if opts.get('json'):
        return C.jprint({'word': word(), 'playtests': cards})
    if not cards:
        return print('(no %s card yet: trk play new "<build>")' % word().lower())
    C.table_print([{'id': c['id'], 'build': c['build'], 'status': c['status'], 'answered': '%d / %d' % (c['answered'], c['questions'])} for c in cards],
                  ['id', 'build', 'status', 'answered'], {'build': 50})


def show_print(db, pid, opts):
    d = card_json(db, pid, reveal=bool(opts.get('all')))
    if opts.get('json'):
        return C.jprint(d)
    print('%s %d: %s [%s] %d of %d answered' % (d['word'], d['id'], C.safe(d['build']), d['status'], d['answered'], d['total']))
    for k in ('start', 'intro'):
        if d[k]:
            print('%s: %s' % (k, C.safe(d[k])))
    for q in d['questions']:
        print('%d. (q%d) %s%s' % (q['pos'], q['id'], '[%s] ' % C.safe(q['place']) if q['place'] else '', C.safe(q['ask'])))
        print('     rows %s; options %s%s' % (','.join(str(r['id']) for r in q['rows']), C.safe(' | '.join(q['options'])),
                                             '; want %s' % C.safe(q['want']) if q.get('want') else ''))
        if q['look']:
            print('     look: %s' % C.safe(q['look']))
        if q['picture']:
            print('     picture: %s' % C.safe(q['picture']))
        for a in q['answers']:
            print('     %s: %s%s via %s' % (C.safe(a['player']), C.safe(a['answer']), ' ("%s")' % C.safe(C.trunc(a['words'], 100)) if a['words'] else '', a['via']))
    if d['status'] == 'done':
        print('finished: %d rows moved, %d with an event only, %d questions with no answer'
              % (len(d['report'].get('moved', [])), len(d['report'].get('event_only', [])), d['report'].get('unanswered', 0)))
    elif d.get('plan'):
        print('finish would move %d rows, write an event on %d, and leave %d questions open'
              % (d['plan']['moves'], d['plan']['event_only'], d['plan']['open_questions']))
    show_holds(d.get('report') or d.get('plan', {}))


def show_holds(report):
    for hold in report.get('held', []):
        print('  #%d evidence only · %s' % (hold['ws_id'], hold['reason']))


def need_id(rest, what, usage):
    if len(rest) != 1 or not C.is_id(rest[0]):
        raise C.UsageError(usage)
    return int(rest[0])


def run(opts, fn, *a, **k):
    actor, _ = C.get_actor(opts)
    db = C.connect()
    try:
        with C.board_change(db):
            return fn(db, *a, actor=actor, **k) if 'actor' in fn.__code__.co_varnames else fn(db, *a, **k)
    finally:
        db.close()


def sub_new(rest, f, opts, usage):
    if len(rest) != 1 or set(f) - {'start', 'intro'}:
        raise C.UsageError(usage)
    pid = run(opts, do_new, rest[0], f.get('start'), f.get('intro'))
    print('ok card %d' % pid)


def sub_ask(rest, f, opts, usage):
    if len(rest) != 2 or not C.is_id(rest[0]) or set(f) - {'rows', 'place', 'look', 'picture', 'options', 'want', 'at'}:
        raise C.UsageError(usage)
    qid = run(opts, do_ask, int(rest[0]), rest[1], f.get('rows'), place=f.get('place'), look=f.get('look'), picture=f.get('picture'),
              options=f.get('options'), want=f.get('want'), at=f.get('at'))
    print('ok question %d' % qid)


def sub_drop(rest, f, opts, usage):
    qid = need_id(rest, 'question', usage)
    if f:
        raise C.UsageError(usage)
    pid = run(opts, do_drop, qid)
    print('ok question %d dropped from card %d' % (qid, pid))


def sub_ready(rest, f, opts, usage):
    pid = need_id(rest, 'card', usage)
    if f:
        raise C.UsageError(usage)
    run(opts, do_ready, pid)
    print('ok card %d is ready' % pid)


def sub_reopen(rest, f, opts, usage):
    pid = need_id(rest, 'card', usage)
    if f:
        raise C.UsageError(usage)
    run(opts, do_reopen, pid)
    print('ok card %d is open again' % pid)


def sub_finish(rest, f, opts, usage):
    pid = need_id(rest, 'card', usage)
    if f:
        raise C.UsageError(usage)
    rep = run(opts, do_finish, pid)
    print('ok card %d finished: %d rows moved, %d with an event only, %d questions with no answer'
          % (pid, len(rep['moved']), len(rep['event_only']), rep['unanswered']))
    show_holds(rep)


def sub_answer(rest, f, opts, usage):
    if len(rest) != 2 or not C.is_id(rest[0]) or set(f) - {'words', 'player'}:
        raise C.UsageError(usage)
    aid = run(opts, do_answer, int(rest[0]), rest[1], f.get('words'), f.get('player'), 'relay')
    print('ok answer %d (relayed)' % aid)


def sub_gaps(rest, f, opts, usage):
    if rest or f:
        raise C.UsageError(usage)
    db = C.connect()
    try:
        found = gaps(db)
    finally:
        db.close()
    if opts.get('json'):
        return C.jprint(found)
    if not found:
        return print('(no row waits for play without a card)')
    C.table_print([{'id': r['id'], 'priority': r['priority'], 'title': r['title']} for r in found], ['id', 'priority', 'title'], {'title': 80})
    print('%d row%s wait for play and no open card asks about %s' % (len(found), '' if len(found) == 1 else 's', 'it' if len(found) == 1 else 'them'))


COMMANDS = {'new': sub_new, 'ask': sub_ask, 'drop': sub_drop, 'ready': sub_ready, 'finish': sub_finish, 'reopen': sub_reopen,
            'answer': sub_answer, 'gaps': sub_gaps}


# ---------------------------------------------------------------- demo data (invented: a small platform game)

def demo_picture(folder):
    """A flat 640 x 360 picture of an invented level, made with the standard library (no file ships with trk)."""
    import struct
    import tempfile
    import zlib
    w, h = 640, 360
    sky, ground, plat, lava, hero, flag = (214, 226, 240), (70, 78, 92), (120, 132, 150), (222, 128, 70), (63, 91, 216), (76, 160, 110)
    rows = [bytearray(sky * w) for _ in range(h)]

    def box(x0, y0, x1, y1, c):
        for y in range(max(0, y0), min(h, y1)):
            rows[y][x0 * 3:x1 * 3] = bytes(c) * (x1 - x0)
    box(0, 300, 640, 360, ground)
    box(90, 300, 250, 340, lava)
    for x0, y0, x1 in ((40, 240, 110), (230, 220, 320), (400, 180, 500), (520, 240, 600)):
        box(x0, y0, x1, y0 + 14, plat)
    box(52, 212, 68, 240, hero)
    box(560, 190, 566, 240, plat)
    box(566, 190, 590, 206, flag)
    raw = b''.join(b'\x00' + bytes(r) for r in rows)

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')
    from trk import media
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'lava-room.png')
        with open(src, 'wb') as f:
            f.write(png)
        return 'media/play/' + media.store(src, folder)


def demo_play(db):
    """Two cards about an invented platform game: one ready with 4 questions and no answer, one done. Caller owns the transaction."""
    A = 'demo'
    mk = lambda title, step: C.create_row(db, 'workstreams', {'title': title, 'category': C.config()['categories'][0], 'priority': 'P2',
                                                              'stage': 'playtest', 'status': 'waiting', 'waiting_on': 'Playtest',
                                                              'next_step': step}, A, 'demo-session-1', proof=False)
    jump = mk('Double jump feels floaty', 'Play the first gap and answer the card')
    flag = mk('Checkpoint flags are easy to miss', 'Run the bridge and say if you saw the flag')
    lava = mk('Lava room 3: the far ledge is hard to reach', 'Try the room three times')
    wall = mk('Wall slide stops too soon', 'Play the lava room and say how the slide feels')
    coin = mk('Coin counter is hard to read', 'Look at the counter while you play')
    pause = mk('Pause button overlaps the coin counter', 'Check the top right corner')
    slide = mk('Slide button is too sensitive', 'Done in build 0.3')
    spike = mk('Spikes hurt before they touch you', 'Done in build 0.3')
    music = mk('Title music loops with a gap', 'Done in build 0.3')
    pic = demo_picture(os.path.join(C.media_dirs()['media'], 'play'))
    old = do_new(db, 'Tumble Park build 0.3', './tumble --build 0.3', 'Five minutes in level 1.', A)
    for ask, rows, want in (('Does the slide start when you press it once?', [slide], 'Yes'), ('Do the spikes hurt only when you touch them?', [spike], 'Yes'),
                            ('Does the title music loop without a gap?', [music], 'Yes')):
        do_ask(db, old, ask, ','.join(map(str, rows)), A, place='Level 1' if rows != [music] else 'Title screen', want=want)
    do_ready(db, old, A)
    qs = [r[0] for r in db.execute('SELECT id FROM play_questions WHERE play_id=? ORDER BY pos', (old,))]
    for q, p, a, words in ((qs[0], 'P1', 'Yes', 'It starts at once.'), (qs[0], 'P2', 'No', 'I slid by accident twice.'), (qs[1], 'P1', 'Not sure', ''),
                           (qs[2], 'P1', 'No', 'A short pause at the loop.')):
        do_answer(db, q, a, words, p, 'ui', A)
    do_finish(db, old, A)
    new = do_new(db, 'Tumble Park build 0.4', './tumble --build 0.4', 'About ten minutes. Play levels 1 to 3, then answer four questions.', A)
    do_ask(db, new, 'Does the double jump feel too floaty?', str(jump), A, place='Level 1, the first gap', look='Jump twice over the first gap, three times.', want='No')
    do_ask(db, new, 'Did you see the checkpoint flag before you passed it?', str(flag), A, place='Level 2, the bridge',
           look='Run over the bridge without stopping.', picture=pic, want='Yes')
    do_ask(db, new, 'Can you reach the far ledge on your first try?', '%d,%d' % (lava, wall), A, place='Level 3, the lava room',
           look='Cross the lava and reach the ledge on the right.', options='Yes|Almost|No', want='Yes')
    do_ask(db, new, 'Is the coin counter easy to read while you play?', '%d,%d' % (coin, pause), A, place='Any level', want='Yes')
    do_ready(db, new, A)
