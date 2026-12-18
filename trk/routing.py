"""Advisory routing. The stored tier stays independent of the local target."""
import json

from trk import cli

ROLES = {'haiku': 'reader', 'sonnet': 'builder', 'opus': 'reviewer', 'fable': 'architect'}


def label(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def validate_profiles(profiles):
    if not isinstance(profiles, list):
        raise cli.TrkError('capability_profiles must be a JSON array')
    names = set()
    for i, profile in enumerate(profiles):
        where = 'capability_profiles[%d]' % i
        if not isinstance(profile, dict) or set(profile) - {'name', 'roles', 'capabilities'}:
            raise cli.TrkError(where + ' needs name, roles and optional capabilities')
        name = profile.get('name')
        if not label(name) or name in names:
            raise cli.TrkError(where + ' needs a unique nonempty name')
        names.add(name)
        roles = profile.get('roles')
        if not isinstance(roles, list) or not roles or not all(label(r) and r in ROLES.values() for r in roles):
            raise cli.TrkError(where + ' needs a list of roles from ' + ', '.join(ROLES.values()))
        caps = profile.get('capabilities', [])
        if not isinstance(caps, list) or not all(label(c) and ',' not in c for c in caps):
            raise cli.TrkError(where + ' capabilities must be labels without commas')
    return profiles


def choose(profiles, role, required=()):
    """The first declared match wins. Never fall back to an unqualified profile."""
    return next((p['name'] for p in profiles if role in p['roles']
                 and all(c in p.get('capabilities', ()) for c in required)), None)


def annotate(rows, cfg):
    """Add optional display fields to result dictionaries only. Leave human tasks alone."""
    if 'capability_profiles' in cfg:
        for row in rows:
            role = ROLES.get(row.get('route_model'))
            if role:
                row['route_role'] = role
                row['route_target'] = choose(cfg['capability_profiles'], role)


def cmd_route(args):
    # The shared parser keeps only the last value of a repeated option.
    if sum(arg.partition('=')[0] == '--requires' for arg in args) > 1:
        raise cli.UsageError('use --requires once with comma-separated capability labels')
    pos, opts = cli.parse(args, vals=('pri', 'attempt', 'profiles', 'requires'), bools=('json',))
    if not pos:
        raise cli.UsageError('usage: trk route <class-or-free-text> [--pri P1|P2|P3] [--attempt N] '
                             '[--profiles FILE] [--requires TAG,...] [--json]')
    pri = opts.get('pri')
    if pri is not None and pri not in cli.ENUMS[('workstreams', 'priority')]:
        raise cli.UsageError('--pri must be P1, P2 or P3')
    try:
        attempt = int(opts.get('attempt', 1))
        if attempt < 1:
            raise ValueError
    except ValueError:
        raise cli.UsageError('--attempt must be a positive integer')
    required = [c.strip() for c in opts['requires'].split(',')] if 'requires' in opts else []
    if not all(map(label, required)):
        raise cli.UsageError('--requires needs comma-separated capability labels')
    profiles = cli.config().get('capability_profiles')
    if 'profiles' in opts:
        try:
            with open(opts['profiles'], encoding='utf-8') as f:
                profiles = validate_profiles(json.load(f))
        except (OSError, ValueError) as e:
            raise cli.TrkError('cannot read profiles: %s' % e)
    if required and profiles is None:
        raise cli.UsageError('--requires needs --profiles FILE or capability_profiles in config')
    db = cli.connect()
    try:
        model, reason, cls = cli.route(db, ' '.join(pos), pri, attempt)
    finally:
        db.close()
    result = dict(model=model, reason=reason, work_class=cls, attempt=attempt, pri=pri)
    if profiles is not None:
        role = ROLES[model]
        target = choose(profiles, role, required)
        result.update(role=role, target=target, required=required)
        if not opts.get('json'):
            print('%s  %s  %s' % (target or '(no match)', role, reason))
            return
    if opts.get('json'):
        return cli.jprint(result)
    print('%s  %s' % (model, reason))
