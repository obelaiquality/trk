"""Help for each command, other names that agents type, and the nearest right name after a mistake. Imported only for help and errors.

HELP is the one table: `trk help COMMAND`, `trk help --all` and the form in an error message all read it. An entry is
(what it does, [forms], [notes]). A command with no entry still works; tests/test_short_reads.py asks for one.
"""
import difflib
import os
import sys

from trk import cli as C

LIST = '[--limit N] [--fields a,b] [--width N] [--json]'
LIST_NOTE = '--limit 0 = all rows, --width 0 = whole texts. --json is whole unless you give a limit or fields.'
AGENTS = 'See docs/AGENT-BOARD.md'

HELP = {
    'ls': ('the live workstreams, one line each', ['trk ls [--cat X] [--status S] [--stage S] [--pri P1] [--all] ' + LIST],
           ['--all adds done, closed and parked rows. [dep 2] after a title: two open dependencies.', LIST_NOTE]),
    'show': ('one or more workstreams', ['trk show <id> [<id> ...] [--brief | --full] [--fields a,b] [--json]'],
             ['--brief: at most six short lines each. Read many rows in one call: trk show 5 6 7 --brief',
              '--fields next_step,status prints only these, whole. Also: open_items, blocked_by, last_event.',
              'A cut text ends with [+N: --full]. For one item: trk brief item:<id>']),
    'brief': ('what a worker needs to start on a row or an item', ['trk brief <id|item:id> [--as NAME] [--json]',
               'trk brief <id> [--context] [--if-claim eID] [--as NAME] [--json]'],
              ['Goal, next step, what holds it, a few facts of its part, the last notes, and the commands that write to this board.',
               '--context adds the current decision and up to three open commitments. Keep the worker brief out of blind tests.',
               'After an edit, use refresh_command from the original JSON brief. --if-claim checks that the same assignment is still live.',
               'Paste it into the prompt of the worker. trk work item:N --brief is the same in one short line.']),
    'wait': ('register or revise a delivery wait', [
        'trk wait ID source=ID key=".." ref=REV then=ready|playtest|decision [on=NAME] next=".." [--if-event eID] [--as NAME] [--json]',
        'trk wait ID source=ID key=".." ref=REV --reaffirm eBINDING --if-event eID [--as NAME] [--json]',
        'trk wait ID source=ID key=".." ref=REV [next=".."] --replace eBINDING --if-event eTARGET '
        '--if-source eOLD [--if-destination eNEW] [--as NAME] [--json]'],
        ['Give the exact revision. Use on=NAME for a review or decision or on=@NAME for a local inbox notice.',
         'If either delivery has a matching receipt, inspect its proof before proceeding.',
         'Use --reaffirm after a note if the plan still applies. Use --replace for a different delivery.',
         'Give the original source revision with --if-source. Add --if-destination only when the source changes.',
         'Both keep the hold, review stage and reviewer. See docs/BOARD-SWEEP.md.']),
    'deliver': ('preview delivery or record proof and advance matching waits', [
        'trk deliver SOURCE key=".." [proof=".."] [refs=REV,REV] [--if-event eID] [--bindings eID,eID|none] [--apply] [--as NAME] [--json]'],
        ['Only --apply with proof writes. Confirm exact references. A delivery never closes work or decides for someone.']),
    'lesson': ('record what happened when using a learned fact', [
        'trk lesson ID FACT applied|contradicted|unclear proof=".." [--if-event eID] [--as NAME] [--json]',
        'trk lesson summary [FACT] [--json]'], ['A contradiction prompts review. Only an explicit fact can replace another.']),
    'q': ('a view: a ready-made list', ['trk q <view> ' + LIST, 'trk q brief --json', 'trk q run:ID --json'],
          ['A run gives its ID, name, attempt and outcome. Missing or restricted runs give {}.',
           'views: needs_me my_backlog due_soon waiting_on_others stale parked ready backlog unclear',
           '  drafts_pending sent_no_reply approvals_pending decisions_open commitments_open',
           '  review_rows checks_due autopilot cost_by_ws', 'what to work on next: trk q ready --limit 5', LIST_NOTE]),
    'search': ('find rows, facts and events by words', ['trk search "<text>" ' + LIST],
               ['Facts come first, events last. Only facts: trk facts <word>', LIST_NOTE]),
    'timeline': ('the events of one workstream, newest first', ['trk timeline <ws-id> [--all] ' + LIST],
                 ['--all adds the field changes. Each line starts with its reference e<id>.', LIST_NOTE]),
    'log': ('the newest events of the whole board', ['trk log [--ws ID] [--all] ' + LIST],
            ['A run of field changes is one line; --all lists each. The JSON has the newest 100 events unless you give a limit.', LIST_NOTE]),
    'history': ('the whole old and new value of a change that the log cut short', ['trk history <ws-id> [field] [--json]'], []),
    'today': ('your top actions for today', ['trk today [--max N] [--json]'], []),
    'add': ('a new row', ['trk add ws "<title>" [field=value ...]', 'trk add item <ws> "<title>" [field=value ...]',
                          'trk add msg <ws> to=<person> channel=<c> subject=".." body_path=drafts/<file>.md',
                          'trk add ref <ws> ref=<id> kind=<k> [state=<s>] [source=..] [url=..]', 'trk add <table> [<ws>] field=value ...'],
            ['tables: stakeholder approval decision dep deploy risk commitment session run',
             'item fields: kind=ask|todo|followup|approval|decision|review priority=P1|P2|P3 owner= due=YYYY-MM-DD']),
    'set': ('change fields of a row', ['trk set <id|table:id> field=value ...', 'trk set <id|table:id> field+="<text>"',
                                        'trk set ID field=value ... --if-event eID',
                                        'trk set item:ID ws_id=N --parent OLD --if-event eID --if-destination eID [--actor NAME]'],
            ['workstream: status=in_progress|blocked|waiting|stale|parked|done|closed next_step= waiting_on= priority= category= target_date=',
             'item:12 status=open|waiting|done|dropped due= priority= owner=. Also msg: approval: decision: dep: ref: risk:',
             'field= with no value clears the field. field+= adds a line at the end. Workers that append at the same time all keep their text.',
             'Use the revision from trk brief ID --json to skip a changed ticket or another worker’s live claim.',
             'To move an item from an ended ticket, use the revision from trk brief item:ID for --if-event and the receiving ticket revision for --if-destination.',
             'A change of status or stage does not release a claim.',
             'For a waiting ticket in reviewed_areas, use the project adapter to start work. Manual stage=ready is blocked.']),
    'done': ('end an item or a workstream that is delivered', ['trk done <id|item:id> ["<reason>"]', 'trk done <id> --items close|move=<id>',
             'trk done ID "verification evidence" --if-event eID [--actor NAME]',
             'trk done item:ID "verification evidence" --parent N|none --if-event eID [--actor NAME]',
             'trk done item:ID "verification evidence" --ended-parent --parent N --if-event eID [--actor NAME]'],
             ['--items: the open items of the workstream are dropped, or moved to another one. It also works on a row that has ended already.',
              'Use the revision in trk brief ID --json to finish active work without holds and clear its completed next step. Read a new brief after any change.',
              'For an item, copy both --parent and --if-event from trk brief item:ID. A moved item needs a new brief.',
              'Use --ended-parent only for one verified item on a shared done or closed ticket. The ticket stays as it was.',
              'Dropped or superseded work is not done: trk set <id> status=closed status_reason="<why>"']),
    'park': ('put a workstream away with a reason', ['trk park <id> "<reason>" [--by NAME]'], []),
    'unpark': ('take a parked workstream back', ['trk unpark <id>'], []),
    'event': ('a dated note on a workstream or an item', ['trk event <id|item:id> "<text>" [--kind K] [--actor X] [--session S]',
              'trk event ID "progress" --if-event eID [--actor NAME]',
              'trk event item:ID "progress" --parent N|none --if-event eID [--actor NAME]',
              'trk event ID "change and proof" --decision NUMBER --if-event eID [--actor X]'],
              ['kinds: note status field created closed sent reply deploy decision import (default note)',
               'Read trk brief ID for the current decision and revision. Record application only after checking the change.',
               'A note is not a state: change next_step or status in the same pass with trk set.']),
    'attach': ('copy a picture or video to the history of a row', ['trk attach <id> <file> "<caption>" [--as NAME]'], []),
    'nudge': ('record that you nudged a sent message (sends nothing)', ['trk nudge msg:<id> [--date YYYY-MM-DD] [--json]'], []),
    'check': ('save one direct read of a ref', ['trk check <ws> <ref> state=".." via=".." [source=..] [kind=..] [url=..] [title=..]',
              'trk check ID REF state=".." via=".." source=.. --if-changed --if-event eID [--actor NAME]'],
              ['Use the source state. Give the read method in via.',
               'If you omit source=, TRK refuses a source name alone in via.',
               'For an existing ref and source, use the revision from trk brief ID --json. An unchanged state and matching latest check, including via, skip the write.',
               'Use trk q checks_due to find stale checks.']),
    'miss': ('record a wrong claim that the user corrected', ['trk miss <ws> "<wrong claim>" truth=".." type=<t> source=<s> [item=<id>] [since=YYYY-MM-DD] [caught_by=user|check]'],
             ['types: already_done missed_reply stale_state wrong_person wrong_fact other']),
    'misses': ('the known blind spots', ['trk misses [--json]'], []),
    'fact': ('save, retire or show one fact', ['trk fact add "<text>" part=.. kind=decided|learned|dropped proof=".." [words="a, b"] [ws=ID] [replaces=ID] [--new]',
                                               'trk fact retire <id> why=".."', 'trk fact show <id> [--json]'],
             ['At most 25 words. The parts: trk facts. Also: [picture=NAME/file.png] [on=YYYY-MM-DD]. See docs/FACTS.md']),
    'facts': ('small clean notes that outlive tasks', ['trk facts', 'trk facts "<part>" | <word> ... [--all] ' + LIST, 'trk facts groups [--suggest [--n K]] [--json]'],
              ['With no argument: the parts and their counts. A word that is no part searches the facts.',
               '--all: every fact, the replaced and retired ones too.', LIST_NOTE]),
    'play': ('a card of questions about one build', ['trk play [<id> [--all] [--json]]', 'trk play new "<build>" [start=..] [intro=..]',
                                                    'trk play ask <id> "<question>" rows=12,15 [place=..] [look=..] [picture=FILE] [options="A|B"] [want=..] [at=N]',
                                                    'trk play drop <question> | ready <id> | finish <id> | reopen <id> | gaps [--json]',
                                                    'trk play answer <question> "<option>" words="<exact words>" [player=P1]'],
             ['See docs/PLAYTESTS.md']),
    'claim': ('take a ticket, so that no other agent does', ['trk claim N [--for 4h] [--take] [--as NAME] [--json]', 'trk claim --next [--for 4h] [--as NAME] [--json]',
              'trk claim N|--next --brief [--for 4h] [--as NAME] [--json]',
              'trk claim N --as NAME --if-event eID [--for TIME] [--brief] [--json]'],
              ['A lease of 4 hours, or --for 5m to 7d. Use --as, TRK_ACTOR, or the folder of your worktree for your name.',
               'Each write renews all your claims by default. With claim_renewal set to ticket, work renews only that live ticket. Claim it again after expiry.',
               '--brief: return the worker brief with the claim, pending mail and relevant facts. No inbox cursor moves.',
               'Use renew_command from the JSON brief to extend only a live assignment at its current revision.',
               '--next: the first visible ready ticket that nobody holds. --take: also when the worktree of an ended lease has work in it. ' + AGENTS]),
    'release': ('give a ticket back with no report', ['trk release N [--as NAME] [--if-event eID] [--because REASON]'],
                ['Workers use release_command from the original JSON brief. A reused name requires a current revision.',
                 'For operator recovery, record a reason with --because. It cannot override a stale revision or a different live holder.']),
    'claims': ('who holds which ticket', ['trk claims [--json]'], []),
    'resume': ('preview your claims, open holds, mail and next ticket', ['trk resume --as NAME [--json]',
                'trk resume --as NAME --since UTC [--until UTC] [--json]'],
               ['Names are self-declared. Use the original spelling and case. This read does not claim work, renew a lease or mark mail read.',
                'Use --since to group activity by visible ticket. Dates use UTC. The end is exclusive. Check current holds and owners before acting.',
                'Inspect open worktrees and read each hold. Claim new or expired work before starting. ' + AGENTS]),
    'tell': ('a message to a ticket or to an agent', ['trk tell N "<text>" [--as NAME]', 'trk tell @NAME "<text>" [--as NAME]'],
             ['Messages are advisory. Use trk pause to hold a ticket until review.',
              'Mail to a ticket that nobody holds goes to its next holder. For done or closed tickets use @NAME. ' + AGENTS]),
    'pause': ('hold a ticket for review', ['trk pause N "reason" --if-event eID [--as NAME]'],
              ['Use the current revision from trk brief N --json. Save the returned message ID.',
               'Reading the message leaves the hold in place. Resolve it before progressing or finishing the ticket. ' + AGENTS]),
    'resolve': ('clear one message hold', ['trk resolve N eMESSAGE "reason" --if-event eID [--as NAME]'],
                ['Only the sender or live claim holder can resolve a pause. Give the original message ID and the latest ticket revision.',
                 'Explain what you checked. Other holds remain. Resolution grants no approval. ' + AGENTS]),
    'inbox': ('what is new for you since your last look', ['trk inbox [--as NAME] [--peek [--recent]] [--full] [--json]', 'trk inbox e45 [e46 ...]',
              'trk inbox --as NAME --ack RECEIPT [--json]', 'trk inbox --finished N --full --as NAME [--peek] [--json]'],
              ['Use --recent --peek to preview the newest visible unread mail first. Omit message IDs and --finished.',
               'A preview or an ID read leaves mail unread. Read the ordinary inbox to advance from the oldest page.',
               'For restartable work save the oldest --peek --json page before --ack. A receipt never clears a pause.',
               '--finished reviews messages left on a visible done ticket for this reader only.']),
    'handback': ('report progress or give a ticket back to its lead',
                 ['trk handback N head=SHA|none proved=".." red=".." lead=".." [next=".."] [status=S] [to=NAME] [--as NAME]',
                  'trk handback N head=FULLSHA proved=".." red=none lead=".." next=".." source=ID key=".." then=ready|playtest|decision [on=NAME] [--if-event eID] [--as NAME]',
                  'trk handback show ID [--json]'],
                 ['The default status=waiting ends your claim. Other options are blocked, done and closed.',
                  'status=in_progress keeps your claim even with to=LEAD. To end it later, run trk release N --as HOLDER --if-event eID.',
                  'Ordinary hand-back on a parked, finished or held ticket saves the report alone.',
                  'For a release hand-back all steps succeed together or none is saved. Use --if-event eID from the last brief to check for edits.',
                  'lead= is what the lead must do. Write none where there is nothing. ' + AGENTS]),
    'handbacks': ('the hand-backs, newest first', ['trk handbacks [--new [--peek]] [--limit N] [--json] [--as NAME]'], []),
    'wt': ('the worktrees of a ticket; an open one holds the ticket', ['trk wt [N] [--state open|kept|removed] [--json]',
                                                                      'trk wt add N PATH [--repo R] [--branch B] [--base SHA] [--how made|seen] [--as NAME]',
                                                                      'trk wt removed PATH', 'trk wt landed PATH into=REF how=".."', 'trk wt keep PATH "<why>"',
                                                                      'trk wt scan REPO [--json]', 'trk wt review [ROOT --marker BASENAME] [--json]'],
           ['Review groups ticket records and can list marked direct children. It checks no work or Git history. ' + AGENTS]),
    'work': ('start a Claude Code session on an item', ['trk work <item:N|N> [--print | --brief] [--actor NAME]'],
             ['--brief prints only the prompt and writes nothing. --print makes the session and prints the command.']),
    'sessions': ('the sessions, newest first', ['trk sessions [--unlinked] [--limit N] [--json]'], []),
    'trace': ('local archive links for one ticket', ['trk trace ID [--json] [--if-board HEX]', 'trk trace --anchors --json'],
              ['An optional local index supplies the links. Unknown means there is no verified link.',
               'Keep --if-board from the ticket overview to check the board and index before lookup.',
               'Give provider:session:version:first-last to your archive reader. See docs/SESSIONS.md.',
               '--anchors gives an indexer visible event IDs, ticket IDs, UTC times and hashes only.']),
    'link': ('link a session to an item or a workstream', ['trk link <session_id> <item:N | ws id>', 'trk link <session_id> --clear'], []),
    'groom': ('preview choices or put rows first in their priority band',
              ['trk groom ID [ID ...]', 'trk groom --suggest [--spare-hours HOURS] [--json]'],
              ['--suggest only reads. It shows the first free ticket, a comparable alternative and one research question.',
               'Give --spare-hours only for independent work. See docs/ROA.md.']),
    'sweep': ('ids of rows that need attention', ['trk sweep [--enable | --disable | --due | --last] [--json]'], ['See docs/BOARD-SWEEP.md']),
    'lint': ('warnings about the state of the board', ['trk lint [--draft-days N] [--state-grace-min N] [--json]'], []),
    'dupes': ('live workstreams, and facts of one part, that say nearly the same', ['trk dupes [--json]'], ['Only lists; changes nothing.']),
    'roa': ('open items ranked by return on attention', ['trk roa [--json]'], ['See docs/ROA.md']),
    'learn': ('how your hour guesses compare with what happened', ['trk learn [--json]'], []),
    'tick': ('refresh the suggestions', ['trk tick [--dry-run] [--record] [--json]'], ['See docs/AUTOPILOT.md']),
    'route': ('which model should do a job', ['trk route <class|text> [--pri P1] [--attempt N] [--profiles FILE] [--requires TAG,...] [--json]'], []),
    'spec': ('OpenSpec progress of rows with a local repo', ['trk spec [<ws-id>] [--validate] [--json]'], []),
    'usage-sync': ('read transcripts and record tokens and cost', ['trk usage-sync [--since YYYY-MM-DD] [--dry-run] [--json]'], []),
    'session-usage': ('record the usage report of a session', ['trk session-usage [FILE|-] [--dry-run] [--json]'], ['See docs/SESSION-USAGE.md']),
    'ingest': ('a bulk update in one transaction', ['trk ingest <file.json> [--actor X] [--session S] [--no-render]'], []),
    'render': ('write the markdown snapshot', ['trk render [--out F]'], []),
    'export': ('the whole board as JSON', ['trk export --json [--redact]'], []),
    'stats': ('rows of each table and the size of the database', ['trk stats [--json]'], []),
    'ui': ('the web page on 127.0.0.1', ['trk ui [--port N] [--open] [--url]'], ['--url prints the sign-in link and stops.']),
    'init': ('make or upgrade the database', ['trk init [--default]'], ['Safe to repeat. --default records this board as the default.']),
    'demo': ('fill a board with invented work', ['trk demo [--force]'], []),
    'doctor': ('check the setup: which board, schema, hook', ['trk doctor [--json]', 'trk doctor --board PATH [--json]'],
               ['--board checks only the selected database. PATH must match its absolute path.']),
    'hook': ('the Claude Code hook (reads stdin)', ['trk hook', 'trk hook --install'], ['--install prints the settings snippet. See docs/SESSIONS.md']),
}

# Another name that can only mean one command. cli.main runs them.
ALIASES = {'note': 'event', 'list': 'ls', 'update': 'set', 'close': 'done', 'events': 'timeline'}
# Words that are no command and have one good answer.
INSTEAD = {'next': 'trk q ready --limit 5', 'decisions': 'trk q decisions_open', 'comment': 'trk event <id> "<text>"', 'status': 'trk show <id> --brief',
           'get': 'trk show <id>', 'view': 'trk show <id>', 'edit': 'trk set <id> field=value', 'new': 'trk add ws "<title>"',
           'create': 'trk add ws "<title>"', 'find': 'trk search "<text>"', 'items': 'trk show <id>', 'delete': 'trk set <id> status=closed status_reason="<why>"'}
# A wrong value -> the right one, where the letters alone do not show it.
VALUES = {('workstreams', 'status'): {'merged': 'done', 'complete': 'done', 'completed': 'done', 'finished': 'done', 'open': 'in_progress', 'active': 'in_progress',
                                      'doing': 'in_progress', 'dropped': 'closed', 'cancelled': 'closed', 'superseded': 'closed'},
          ('items', 'status'): {'merged': 'done', 'complete': 'done', 'completed': 'done', 'closed': 'done', 'in_progress': 'open', 'todo': 'open', 'cancelled': 'dropped'},
          ('items', 'kind'): {'task': 'todo', 'bug': 'todo', 'question': 'ask'},
          ('refs', 'state'): {'merged': 'done'}, ('refs', 'kind'): {'pr': 'change', 'pull_request': 'change', 'commit': 'change', 'issue': 'work_item', 'ticket': 'work_item'},
          ('events', 'kind'): {'comment': 'note', 'progress': 'note', 'update': 'note', 'result': 'note'}}
for _k in (('workstreams', 'priority'), ('items', 'priority')):
    VALUES[_k] = {'high': 'P1', 'medium': 'P2', 'normal': 'P2', 'low': 'P3'}


def near(name, known, cutoff=0.7):
    """The known name closest to what was typed (case, '-' and '_' ignored), or None."""
    low = {}
    for k in known:
        low.setdefault(k.lower().replace('-', '_'), k)
    hit = difflib.get_close_matches(str(name).lower().replace('-', '_').replace(' ', '_'), list(low), 1, cutoff)
    return low[hit[0]] if hit else None


def value_hint(table, col, val, allowed):
    """'; did you mean 'done'?' for a value outside a fixed list, or ''."""
    hit = VALUES.get((table, col), {}).get(str(val).lower().replace('-', '_').replace(' ', '_'))
    hit = hit if hit in allowed else near(val, allowed)
    return '; did you mean %r?' % hit if hit else ''


def unknown_command(name):
    """The message for a word that is no command, with the right command when there is one."""
    msg = 'unknown command %r' % name
    if C.is_id(name):
        return msg + '; use: trk show %s --brief' % name
    if name in C.view_names():
        return msg + '; use: trk q %s' % name
    hit = name if name in INSTEAD else near(name, list(C.COMMANDS) + list(ALIASES) + list(INSTEAD))
    if hit in INSTEAD:
        return msg + '; use: ' + INSTEAD[hit]
    return msg + ('; did you mean %r? form: %s' % (hit, HELP[ALIASES.get(hit, hit)][1][0]) if hit and ALIASES.get(hit, hit) in HELP else '')


def form(argv):
    """The form of the command in argv that shares its options and the most first words with it, or None."""
    name = ALIASES.get(argv[0], argv[0]) if argv else None
    if name not in HELP:
        return None

    def same(f):
        n = sum(10 for a in argv[1:] if a[:2] == '--' and a.split('=')[0] in f or '+=' in a and '+=' in f)
        for a, b in zip(f.split()[2:], argv[1:]):
            if a != b:
                break
            n += 1
        return n
    return max(HELP[name][1], key=same)


def with_form(argv, msg):
    """A usage error in one line, with the right form of the command when the message does not have it."""
    msg = ' | '.join(ln.strip() for ln in msg.split('\n') if ln.strip())
    f = None if 'usage:' in msg else form(argv)
    return msg + (' (form: %s)' % f if f else '')


def command_help(name):
    """At most 12 lines about one command."""
    real = ALIASES.get(name, name)
    if real not in HELP:
        return 'trk %s: no help is written for this command yet; see docs/USER-GUIDE.md' % real if real in C.COMMANDS else None
    what, forms, notes = HELP[real]
    head = 'trk %s: %s' % (real, what)
    if name != real:
        head += ' (%s is another name for it)' % name
    return '\n'.join([head] + ['  ' + f for f in forms] + notes)


def show(args):
    """`trk help`, `trk help --all`, `trk help COMMAND`. -> the exit code."""
    if not args:
        sys.stdout.write(C.as_run(C.USAGE) + '\n')
        return 0
    if args[0] == '--all':
        for name in C.COMMANDS:
            what, forms, _ = HELP.get(name, ('(no help yet)', ['trk ' + name], []))
            print(C.as_run('%s\n  %s' % (what, '\n  '.join(forms))))
        return 0
    text = command_help(args[0])
    if text is None:
        return fail(['help'], unknown_command(args[0]), 64)
    print(C.as_run(text))
    return 0


def where():
    """(stdout is a pipe or a file, stderr goes to the same place). (False, False) for a terminal and for a stream inside a program."""
    try:
        if sys.stdout.isatty():
            return False, False
        a = os.fstat(sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        return False, False
    try:
        b = os.fstat(sys.stderr.fileno())
    except (OSError, ValueError, AttributeError):
        return True, False
    return True, (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def fail(argv, msg, code):
    """Report an error in one line on stderr, with its commands as this reader runs them. In `trk ... | head` the exit code and often stderr are lost, so a stdout that is no terminal
    gets the same line, or {"error": ..} for --json. With 2>&1 both are one stream: then it is written once."""
    msg = C.as_run(msg)
    piped, same = where()
    as_json = piped and '--json' in argv
    if not (as_json and same):
        sys.stderr.write('trk: %s\n' % msg)
        sys.stderr.flush()
    if as_json or (piped and not same):
        try:
            sys.stdout.write((C.json.dumps({'error': msg}, ensure_ascii=False) if as_json else 'trk: ' + msg) + '\n')
            sys.stdout.flush()
        except BrokenPipeError:
            pass
    return code
