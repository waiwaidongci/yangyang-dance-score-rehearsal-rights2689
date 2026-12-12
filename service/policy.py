"""Trace rehearsal rights through mapped counts in successive notation editions."""


def text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError('Invalid dance score field')
    return value.strip()


def positive(value):
    if type(value) is not int or not 1 <= value <= 1000000:
        raise ValueError('Expected a positive integer')
    return value


def interval(values):
    first = positive(values.get('first'))
    last = positive(values.get('last'))
    if first > last or last - first > 127:
        raise ValueError('Specify 1–128 consecutive counts')
    return first, last


def validate(row):
    first, last = interval(row)
    edition = positive(row.get('edition'))
    groups = row.get('troupes')
    if not isinstance(groups, list) or not groups:
        raise ValueError('Specify approved troupes')
    data = {'id': text(row.get('id')), 'work': text(row.get('work')), 'kind': row.get('kind'),
            'first': first, 'last': last, 'edition': edition, 'excerpt': text(row.get('excerpt')),
            'troupes': sorted({text(group) for group in groups}), 'through': positive(row.get('through'))}
    if data['kind'] == 'map':
        parent = positive(row.get('parent'))
        if parent >= edition:
            raise ValueError('Mapping must point to an earlier edition')
        origin = positive(row.get('origin'))
        if row.get('order') not in ('forward', 'reverse'):
            raise ValueError('Count order required')
        return data | {'parent': parent, 'origin': origin, 'order': row['order']}
    if data['kind'] == 'license':
        if type(row.get('inherit')) is not bool or type(row.get('granted')) is not bool:
            raise ValueError('Explicit license decision and inheritance required')
        return data | {'inherit': row['inherit'], 'granted': row['granted']}
    raise ValueError('Unsupported notation record')


def query(body):
    prior = body.get('previous', {})
    if not isinstance(prior, dict):
        raise ValueError('Invalid previous notation selection')
    work = text(body.get('work', prior.get('work')))
    if prior.get('work') != work:
        prior = {}
    edition = positive(body.get('edition', prior.get('edition')))
    if prior.get('edition') != edition:
        prior = {}
    first, last = interval(prior | body)
    return {'work': work, 'edition': edition, 'first': first, 'last': last,
            'day': positive(body.get('day')), 'troupe': text(body.get('troupe'))}


def align(mapping, count):
    if mapping['order'] == 'reverse':
        return mapping['origin'] + mapping['last'] - count
    return mapping['origin'] + count - mapping['first']


def resolve_count(records, request, count):
    edition = request['edition']
    path = []
    for depth in range(16):
        matches = [record for record in records.get(edition, []) if record['first'] <= count <= record['last']]
        grants = [record for record in matches if record['kind'] == 'license']
        if grants:
            if len(grants) != 1:
                return None
            license_row = grants[0]
            if not license_row['granted'] or (depth > 0 and not license_row['inherit']):
                return None
            if license_row['through'] < request['day']:
                return None
            return {'count': count, 'edition': edition, 'license': license_row['id'],
                    'path': path + [license_row['id']]}
        if len(matches) != 1:
            return None
        mapping = matches[0]
        if request['day'] > mapping['through']:
            return None
        count = align(mapping, count)
        edition = mapping['parent']
        path.append(mapping['id'])
    return None


def coalesce(pairs):
    blocks = []
    for source, target in pairs:
        if blocks:
            previous = blocks[-1]
            delta = target['count'] - previous['mapped_last']
            if (target['path'] == previous['path'] and abs(delta) == 1
                    and previous['step'] in (None, delta)):
                previous.update({'last': source, 'mapped_last': target['count'], 'step': delta})
                continue
        blocks.append({'first': source, 'last': source, 'mapped_first': target['count'],
                       'mapped_last': target['count'], 'edition': target['edition'],
                       'path': target['path'], 'license': target['license'], 'step': None})
    return blocks


def decide(rows, request):
    records = {}
    index = {}
    for row in rows:
        if row['work'] != request['work'] or request['troupe'] not in row['troupes']:
            continue
        records.setdefault(row['edition'], []).append(row)
        index[row['id']] = row
    resolved = []
    for count in range(request['first'], request['last'] + 1):
        target = resolve_count(records, request, count)
        if target is None:
            return {'status': 'withhold', 'answer': '无法确认整段排练授权，请联系舞谱编审。',
                    'citations': [], 'blocks': [], 'used': []}
        resolved.append((count, target))
    blocks = coalesce(resolved)
    used = list(dict.fromkeys(source for block in blocks for source in block['path']))
    evidence = [{'id': source, 'quote': index[source]['excerpt'], 'through': index[source]['through']}
                for source in used]
    through = min(item['through'] for item in evidence)
    renewal = [item['id'] for item in evidence if item['through'] == through]
    by_edition = {}
    for block in blocks:
        edition = str(block['edition'])
        by_edition[edition] = by_edition.get(edition, 0) + block['last'] - block['first'] + 1
    return {'status': 'rehearsal-covered', 'blocks': blocks, 'used': used, 'citations': evidence,
            'answer': f'整段共 {len(resolved)} 拍可用于内部排练，许可覆盖至第 {through} 日。',
            'renew_first': renewal, 'counts_by_edition': by_edition,
            'through': through, 'previous': {field: request[field] for field in ('work', 'edition', 'first', 'last')}}
