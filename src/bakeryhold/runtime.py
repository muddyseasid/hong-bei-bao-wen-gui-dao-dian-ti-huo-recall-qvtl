from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import uuid


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def instant(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('expected ISO-8601 timestamp')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('timestamp must include a time zone')
    return result.astimezone(timezone.utc).isoformat(timespec='microseconds')


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS revisions (
    channel TEXT NOT NULL, revision TEXT NOT NULL, parent TEXT,
    records TEXT NOT NULL, rejected TEXT NOT NULL, content_hash TEXT NOT NULL,
    PRIMARY KEY(channel, revision)
);
CREATE TABLE IF NOT EXISTS publications (
    sequence INTEGER PRIMARY KEY, channel TEXT NOT NULL,
    revision TEXT NOT NULL, effective TEXT NOT NULL, action TEXT NOT NULL,
    FOREIGN KEY(channel,revision) REFERENCES revisions(channel,revision)
);
CREATE INDEX IF NOT EXISTS publication_lookup
    ON publications(channel, effective DESC, sequence DESC);
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, observed TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS parties (
    id TEXT PRIMARY KEY, request TEXT NOT NULL, plan TEXT NOT NULL,
    previous TEXT, claims TEXT NOT NULL, confirmed TEXT NOT NULL,
    updated TEXT NOT NULL
);
'''


class Registry:
    def __init__(self, path, stages):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stages = dict(stages)
        with closing(self.connect()) as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript(SCHEMA)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        return connection

    @contextmanager
    def write(self):
        with closing(self.connect()) as connection:
            connection.execute('BEGIN IMMEDIATE')
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def module(self, channel):
        try:
            return self.stages[channel]
        except KeyError:
            raise Missing('unknown business channel') from None

    def current(self, connection, channel, at=None):
        sql = '''SELECT revision,effective,sequence,action FROM publications WHERE channel=?'''
        params = (channel,)
        if at is not None:
            sql += ' AND effective<=?'
            params += (at,)
        return connection.execute(sql+' ORDER BY effective DESC,sequence DESC LIMIT 1', params).fetchone()

    def revision(self, connection, channel, version):
        row = connection.execute(
            'SELECT * FROM revisions WHERE channel=? AND revision=?', (channel, version),
        ).fetchone()
        if row is None:
            raise Missing(f'revision {version!r} is unavailable in {channel}')
        return row

    def activate(self, connection, channel, version, at, expected, action):
        previous = self.current(connection, channel)
        head = previous['revision'] if previous else None
        if expected != head:
            raise Conflict(f'head changed in {channel}: {head!r}')
        if previous and at < previous['effective']:
            raise Conflict('publication cannot precede the existing head')
        event = connection.execute(
            'INSERT INTO publications(channel,revision,effective,action) VALUES(?,?,?,?)',
            (channel, version, at, action),
        )
        return {'channel': channel, 'revision': version, 'effective': at, 'sequence': event.lastrowid, 'action': action}

    def publish(self, channel, command):
        with self.write() as connection:
            return self._publish(connection, channel, command)

    def _publish(self, connection, channel, command):
        stage = self.module(channel)
        version = command.get('revision')
        if not isinstance(version, str) or not 1 <= len(version) <= 80 or not version.strip():
            raise ValueError('revision must be a nonempty string up to 80 characters')
        at = instant(command['effective'])
        expected = command.get('expected')
        rows = command['rows']
        if not isinstance(rows, list) or len(rows) > 5000:
            raise ValueError('rows must be a list with at most 5000 entries')
        mode, baseline, accepted, rejected = self.materialize(connection, channel, command, stage, expected, rows)
        if rejected and command.get('accept_partial', False) is not True:
            raise ValueError(f'{len(rejected)} rejected rows in {channel}; inspect before allowing partial publication')
        fingerprint = digest([expected, mode, accepted, rejected])
        existing = connection.execute(
            'SELECT content_hash FROM revisions WHERE channel=? AND revision=?', (channel, version),
        ).fetchone()
        if existing:
            if existing['content_hash'] != fingerprint:
                raise Conflict('revision names identify immutable content')
            prior_event = self.current(connection, channel)
            if prior_event and prior_event['revision'] == version and prior_event['effective'] == at:
                return dict(prior_event, channel=channel, rejected=rejected, records=len(accepted))
            raise Conflict('use rollback to reactivate an existing revision')
        connection.execute(
            'INSERT INTO revisions VALUES(?,?,?,?,?,?)',
            (channel, version, expected, canonical(accepted), canonical(rejected), fingerprint),
        )
        return dict(self.activate(connection, channel, version, at, expected, 'publish'),
                    records=len(accepted), rejected=rejected)

    def materialize(self, connection, channel, command, stage, expected, rows):
        mode = command.get('mode', 'replace')
        if mode not in {'replace', 'delta'}:
            raise ValueError('mode must be replace or delta')
        parent = self.revision(connection, channel, expected) if expected else None
        baseline = json.loads(parent['records']) if parent and mode == 'delta' else []
        accepted, rejected = stage.materialize(baseline, rows, allow_remove=mode == 'delta')
        return mode, baseline, accepted, rejected

    def review(self, channel, command):
        stage = self.module(channel)
        expected = command.get('expected')
        effective = instant(command['effective'])
        rows = command['rows']
        if not isinstance(rows, list) or len(rows) > 5000:
            raise ValueError('rows must be a list with at most 5000 entries')
        with closing(self.connect()) as connection:
            connection.execute('BEGIN')
            head = self.current(connection, channel)
            if expected != (head['revision'] if head else None):
                raise Conflict('revision review must use the current head')
            if head and effective < head['effective']:
                raise Conflict('proposed time precedes the active head')
            mode, _, accepted, rejected = self.materialize(connection, channel, command, stage, expected, rows)
            previous = json.loads(self.revision(connection, channel, expected)['records']) if head else []
        return {'channel': channel, 'effective': effective, 'expected': expected, 'mode': mode,
                'impact': stage.review(previous, accepted), 'rejected': rejected,
                'publishable': not rejected or command.get('accept_partial', False) is True}

    def rollback(self, channel, command):
        self.module(channel)
        with self.write() as connection:
            version = command['revision']
            self.revision(connection, channel, version)
            if command.get('expected') == version:
                raise Conflict('rollback target is already the head')
            return self.activate(connection, channel, version, instant(command['effective']),
                                 command.get('expected'), 'rollback')

    def provision(self, fixture):
        with self.write() as connection:
            for channel, rows in fixture['channels'].items():
                if self.current(connection, channel) is None:
                    self._publish(connection, channel, {
                        'revision': 'baseline', 'effective': fixture['effective'], 'rows': rows,
                        'accept_partial': True,
                    })

    def history(self, channel):
        self.module(channel)
        with closing(self.connect()) as connection:
            entries = connection.execute('''
                SELECT p.sequence,p.revision,p.effective,p.action,r.parent,r.content_hash,r.rejected
                FROM publications p JOIN revisions r USING(channel,revision)
                WHERE p.channel=? ORDER BY p.sequence DESC LIMIT 100
            ''', (channel,)).fetchall()
            return [dict(row, rejected=json.loads(row['rejected'])) for row in entries]

    def browse(self, channel, options):
        source = self.module(channel)
        at = instant(options.get('at', utc_now()))
        with closing(self.connect()) as connection:
            connection.execute('BEGIN')
            active = self.current(connection, channel, at)
            if active is None:
                raise Missing('no effective publication')
            record = self.revision(connection, channel, active['revision'])
            rows = json.loads(record['records'])
        return dict(source.browse(rows, options, at), channel=channel, version=active['revision'],
                    sequence=active['sequence'])

    def decide(self, request, *, retain=True):
        if not isinstance(request, dict):
            raise ValueError('request must be a JSON object')
        with closing(self.connect()) as connection:
            connection.execute('BEGIN')
            decision = self._judge(connection, request)
        if decision['status'] != 'served':
            return decision
        if retain:
            decision['receipt'] = uuid.uuid4().hex
            with self.write() as connection:
                connection.execute('INSERT INTO decisions VALUES(?,?,?)',
                                   (decision['receipt'], utc_now(), canonical(decision)))
        return decision

    def receipt(self, identifier):
        with closing(self.connect()) as connection:
            row = connection.execute('SELECT payload FROM decisions WHERE id=?', (identifier,)).fetchone()
            if row is None:
                raise Missing('receipt is unavailable')
            return json.loads(row['payload'])

    def _judge(self, connection, request):
        """Run every stage over one read snapshot and return the decision envelope."""
        at = instant(request.get('at', utc_now()))
        context, dependencies, trace = {}, {}, []
        for channel, stage in self.stages.items():
            active = self.current(connection, channel, at)
            if active is None:
                return {'status': 'unavailable', 'reason': 'no_effective_revision', 'channel': channel, 'at': at}
            revision = self.revision(connection, channel, active['revision'])
            rows = json.loads(revision['records'])
            consumed = {name: dependencies[name] for name in stage.UPSTREAM}
            result = stage.run(rows, request, context, at)
            dependency = digest([channel, active['sequence'], revision['content_hash'], consumed, result])
            dependencies[channel] = dependency
            trace.append({'channel': channel, 'revision': active['revision'], 'activation': active['sequence'],
                          'depends_on': consumed, 'fingerprint': dependency,
                          'quarantined': len(json.loads(revision['rejected']))})
            context[channel] = result
        return {'status': 'served', 'at': at, 'trace': trace, 'result': result}

    def _claimed(self, connection, excluding=None):
        """Cabinet stock already committed by other parties, keyed by lot."""
        taken = Counter()
        for row in connection.execute('SELECT id,claims FROM parties').fetchall():
            if row['id'] == excluding:
                continue
            for claim in json.loads(row['claims']):
                taken[claim['lot']] += claim['units']
        return taken

    def _party(self, connection, identifier):
        row = connection.execute('SELECT * FROM parties WHERE id=?', (identifier,)).fetchone()
        return row

    def _reserve(self, candidate, taken):
        """Reject a candidate whose lots are already counted elsewhere; whole packs only."""
        claims = []
        for batch in candidate['items']:
            claim = {'sku': batch['sku'], 'cabinet': batch['cabinet'], 'lot': batch['lot'],
                     'units': batch['units'], 'servings': batch['servings']}
            if claim['units'] <= 0 or claim['units'] > batch['units'] + batch['spare_units']:
                return None
            if taken[claim['lot']] + claim['units'] > batch['units'] + batch['spare_units']:
                return None
            claims.append(claim)
        return claims

    @staticmethod
    def _confirmation(identifier, index, candidate):
        return {'party': identifier, 'candidate': index, 'items': candidate['items'],
                'cabinets': candidate.get('cabinets', []), 'servings': candidate['servings'],
                'at': utc_now()}

    def _retained(self, identifier, previous, reason, existing):
        return {'party': identifier, 'plan': previous, 'previous': None, 'retained': True,
                'reason': reason, 'confirmed': json.loads(existing['confirmed'])}

    def _finish(self, state, decision):
        return dict(state, receipt=self._remember(dict(state, decision=decision)))

    def confirm(self, identifier, request, choice):
        """Commit one candidate as the party plan; never double-count a cabinet lot."""
        if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 96:
            raise ValueError('party must be nonempty text up to 96 characters')
        if not isinstance(choice, dict) or type(choice.get('plan')) is not int or choice['plan'] < 0:
            raise ValueError('plan must be a non-negative candidate index')
        index = choice['plan']
        stored = json.loads(canonical(request))
        outcome = None
        with self.write() as connection:
            existing = self._party(connection, identifier)
            previous = json.loads(existing['plan']) if existing else None
            claimed = self._claimed(connection, excluding=identifier)
            decision = self._judge(connection, stored)
            if decision['status'] != 'served':
                raise ValueError(f'quote unavailable from {decision.get("channel")}')
            plans = decision['result'].get('plans') or []
            if not decision['result'].get('complete') or not plans:
                raise ValueError('quote has no complete executable plan')
            if index >= len(plans):
                raise Conflict(f'table assignment {index} was not offered for this request')
            candidate = plans[index]
            claims = self._reserve(candidate, claimed)
            if claims is None:
                if previous is None:
                    raise Conflict('cabinet stock already claimed; no earlier plan to keep')
                outcome = self._retained(identifier, previous, 'cabinet_stock_claimed', existing)
            else:
                confirmation = self._confirmation(identifier, index, candidate)
                record = canonical({'request': stored})
                if existing is None:
                    connection.execute(
                        'INSERT INTO parties VALUES(?,?,?,?,?,?,?)',
                        (identifier, record, canonical(candidate), None, canonical(claims),
                         canonical(confirmation), utc_now()),
                    )
                else:
                    connection.execute(
                        'UPDATE parties SET request=?, plan=?, previous=?, claims=?, confirmed=?, updated=? WHERE id=?',
                        (record, canonical(candidate), canonical(previous) if previous is not None else None,
                         canonical(claims), canonical(confirmation), utc_now(), identifier),
                    )
                outcome = {'party': identifier, 'plan': candidate, 'previous': previous,
                           'retained': False, 'confirmed': confirmation}
        return self._finish(outcome, decision)

    def switch(self, identifier, request, choice):
        """Move the party to another candidate; keep the previous executable plan on any failure."""
        if not isinstance(choice, dict) or type(choice.get('plan')) is not int or choice['plan'] < 0:
            raise ValueError('plan must be a non-negative candidate index')
        index = choice['plan']
        with self.write() as connection:
            existing = self._party(connection, identifier)
            if existing is None:
                raise Missing('party has no confirmed plan')
            stored = {'request': json.loads(canonical(request))} if request else json.loads(existing['request'])
            previous = json.loads(existing['plan'])
            decision = self._judge(connection, stored['request'])
            plans = (decision.get('result') or {}).get('plans') or [] if decision['status'] == 'served' else []
            reason = None
            if not plans or index >= len(plans) or not decision['result'].get('complete'):
                reason = 'no_executable_alternative'
            else:
                candidate = plans[index]
                # A replacement may not promise a later collect-by time than the one already accepted.
                accepted = max((datetime.fromisoformat(batch['collect_before'])
                                for batch in previous['items']), default=None)
                if accepted is not None and any(
                    datetime.fromisoformat(batch['collect_before']) > accepted
                    for batch in candidate['items']
                ):
                    reason = 'collect_time_exceeds_promise'
                else:
                    claims = self._reserve(candidate, self._claimed(connection, excluding=identifier))
                    if claims is None:
                        reason = 'cabinet_stock_claimed'
            if reason is None:
                confirmation = self._confirmation(identifier, index, candidate)
                connection.execute(
                    'UPDATE parties SET plan=?, previous=?, claims=?, confirmed=?, updated=? WHERE id=?',
                    (canonical(candidate), canonical(previous), canonical(claims),
                     canonical(confirmation), utc_now(), identifier),
                )
                outcome = {'party': identifier, 'plan': candidate, 'previous': previous,
                           'retained': False, 'confirmed': confirmation}
            else:
                outcome = self._retained(identifier, previous, reason, existing)
        return self._finish(outcome, decision)

    def _remember(self, payload):
        """Persist an audit receipt in its own write; caller is already outside a transaction."""
        identifier = uuid.uuid4().hex
        with self.write() as connection:
            connection.execute('INSERT INTO decisions VALUES(?,?,?)',
                               (identifier, utc_now(), canonical(payload)))
        return identifier

    def party(self, identifier):
        with closing(self.connect()) as connection:
            row = self._party(connection, identifier)
            if row is None:
                raise Missing('party has no confirmed plan')
            return {'party': row['id'], 'plan': json.loads(row['plan']),
                    'previous': json.loads(row['previous']) if row['previous'] else None,
                    'confirmed': json.loads(row['confirmed']) if row['confirmed'] else None,
                    'claims': json.loads(row['claims']), 'updated': row['updated']}
