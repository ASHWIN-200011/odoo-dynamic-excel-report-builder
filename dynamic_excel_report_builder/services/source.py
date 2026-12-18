"""Validate paths before searching, then expand at most one child collection."""
import ast
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import html2plaintext

UNSAFE = re.compile(r'password|secret|token|credential|session|api_?key|private_?key|oauth|signature|auth_|access_url|config_parameter', re.I)
TYPES = set('char text integer float monetary boolean date datetime selection many2one one2many many2many html'.split())
MULTI = {'one2many', 'many2many'}
NUM = {'integer', 'float', 'monetary'}


def allowed(model):
    name = model._name
    return (not model._abstract and not model._transient and model._auto
            and not name.startswith(('ir.', 'base.', 'bus.', 'mail.', 'auth.', 'dynamic.excel.',
                                     'res.config', 'res.groups', 'res.users.', 'iap.', 'fetchmail.',
                                     'payment.provider', 'payment.token', 'certificate.', 'sms.',
                                     'res.device', 'res.lang', 'res.bank.account', 'web.', 'discuss.'))
            and not UNSAFE.search(name) and model.has_access('read'))


def resolve(model, path, depth):
    parts = (path or '').split('.')
    if len(parts) > min(depth, 10):
        raise ValidationError(model.env._("Relationship depth exceeded."))
    result = []
    for i, name in enumerate(parts):
        field = model._fields.get(name)
        if (not allowed(model) or not field or field.type not in TYPES or UNSAFE.search(name)
                or name.startswith('_') or not field.exportable or not model.has_field_access(field, 'read')
                or model._name == 'res.users' and name not in ('name', 'email', 'display_name', 'id', 'company_id')):
            raise AccessError(model.env._("Unavailable or restricted field: %s", path))
        result.append(field)
        if field.relational:
            model = model.env[field.comodel_name]
            if not allowed(model):
                raise AccessError(model.env._("Restricted related model."))
        elif i < len(parts) - 1:
            raise ValidationError(model.env._("Invalid relationship."))
    return result


def period(today, mode, start=None, end=None):
    if not mode or mode == 'none':
        return None, None
    if mode == 'custom':
        if not start or not end or start > end:
            raise ValidationError("Choose a valid reporting period.")
        return start, end
    if mode in ('today', 'yesterday'):
        day = today - timedelta(days=int(mode == 'yesterday'))
        return day, day
    when, unit = mode.split('_')
    start, step = {
        'week': (today - timedelta(days=today.weekday()), relativedelta(weeks=1)),
        'month': (today.replace(day=1), relativedelta(months=1)),
        'quarter': (today.replace(month=1 + 3*((today.month-1)//3), day=1), relativedelta(months=3)),
        'year': (today.replace(month=1, day=1), relativedelta(years=1)),
    }[unit]
    if when == 'last':
        start -= step
    return start, start + step - timedelta(days=1)


def parse_domain(model, expression, depth):
    env = model.env
    tokens = {'$user': env.uid, '$company': env.company.id, '$companies': env.companies.ids,
              '$today': str(fields.Date.context_today(model))}
    try:
        if len(expression or '') > 8192:
            raise ValueError
        terms = ast.literal_eval(expression or '[]')
        if not isinstance(terms, list) or len(terms) > 150:
            raise ValueError
        domain = []
        for term in terms:
            if term in ('&', '|', '!'):
                domain.append(term)
                continue
            if not isinstance(term, (tuple, list)):
                raise ValueError
            key, op, value = term
            field = resolve(model, key, depth)[-1]
            if op not in ('=', '!=', '>', '<', '>=', '<=', 'like', 'ilike', 'not like', 'not ilike', 'in', 'not in'):
                raise ValueError
            if isinstance(value, str):
                value = tokens.get(value, value)
            if isinstance(value, (list, tuple)) != (op in ('in', 'not in')):
                raise ValueError
            for v in value if isinstance(value, (list, tuple)) else [value]:
                if type(v) not in (int, str, float, bool):
                    raise ValueError
                if v is not False and op.find('like') < 0:
                    if field.type in NUM or field.relational:
                        float(v)
                    elif field.type == 'date':
                        fields.Date.to_date(v)
                    elif field.type == 'datetime':
                        fields.Datetime.to_datetime(v)
            domain.append((key, op, value))
        result = fields.Domain(domain)
        result.validate(model)
        return result
    except (TypeError, ValueError, SyntaxError, AttributeError, KeyError, AssertionError, RecursionError) as exc:
        raise ValidationError(env._("Invalid filter. Check fields, operators and values.")) from exc


def prepare(sheet, opts, wizard=None):
    env = sheet.env
    if sheet.model_name not in env or not allowed(env[sheet.model_name]):
        raise AccessError(env._("Choose an accessible business model."))
    model = env[sheet.model_name]
    depth = opts['depth']
    domain = parse_domain(model, sheet.domain, depth)
    if 'company_id' in model._fields and getattr(model._fields['company_id'],'comodel_name',None) == 'res.company':
        domain &= fields.Domain('company_id', 'in', [False, env.company.id])
    if model._name == 'res.company':
        domain &= fields.Domain('id', '=', env.company.id)
    if wizard:
        domain &= parse_domain(model, wizard.additional_domain, depth)
    dates = wizard if wizard and wizard.period else sheet
    start, end = period(fields.Date.context_today(sheet), dates.period, dates.date_from, dates.date_to)
    if start:
        key = sheet.date_field
        kind = resolve(model, key, depth)[-1].type
        if kind == 'datetime':
            tz = ZoneInfo(env.context.get('tz') or env.user.tz or 'UTC')
            def utc(day):
                return datetime.combine(day, time.min, tz).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
            domain &= fields.Domain(key, '>=', utc(start)) & fields.Domain(key, '<', utc(end + timedelta(days=1)))
        elif kind == 'date':
            domain &= fields.Domain(key, '>=', start) & fields.Domain(key, '<=', end)
        else:
            raise ValidationError(env._("Select a date or datetime field."))
    lines = sheet.line_ids.filtered('visible')
    if not 1 <= len(lines) <= 16384:
        raise ValidationError(env._("Select between 1 and 16,384 columns."))
    columns, roots = [], set()
    for line in lines:
        path = resolve(model, line.field_path, depth)
        field = path[-1]
        many = [i for i, f in enumerate(path) if f.type in MULTI]
        root = '.'.join(f.name for f in path[:many[0]+1]) if many else ''
        if line.display_mode == 'rows' and root:
            if len(many) > 1:
                raise ValidationError(env._("Expand only one collection per path."))
            roots.add(root)
        if line.display_mode == 'count' and not (many or field.relational):
            raise ValidationError(env._("Record counts require a relation."))
        kind = 'integer' if line.display_mode == 'count' else field.type
        if many and line.display_mode not in ('rows', 'count') or kind in MULTI | {'many2one'}:
            kind = 'char'
        if (line.calculation in ('sum', 'avg') and kind not in NUM or
                line.calculation in ('min', 'max') and kind not in NUM | {'date', 'datetime'}):
            raise ValidationError(env._("Unsupported calculation for %s", line.field_path))
        if line.group_order or line.sort_order:
            if len(path) > 1 or not field.store or many or field.type=='html' or line.display_mode=='count':
                raise ValidationError(env._("Sort and group by stored direct fields."))
        if line.bucket and kind not in ('date','datetime'):
            raise ValidationError(env._("Date grouping requires a date column."))
        labels = dict(field._description_selection(env)) if field.type == 'selection' else {}
        columns.append(dict(line=line, path=path, kind=kind, root=root, labels=labels,
                            title=line.name or field.get_description(env, ['string'])['string']))
    if len(roots) > 1:
        raise ValidationError(env._("Use separate sheets for independent row expansions."))
    groups = sorted((i for i,c in enumerate(columns) if c['line'].group_order), key=lambda i: columns[i]['line'].group_order)
    sorts = sorted((i for i,c in enumerate(columns) if c['line'].sort_order and i not in groups), key=lambda i: columns[i]['line'].sort_order)
    order = [columns[i]['line'].field_path + (' desc' if columns[i]['line'].descending else ' asc') for i in groups+sorts]
    if not any(x.startswith('id ') for x in order):
        order.append('id')
    return dict(model=model, domain=domain, period=f'{start} – {end}' if start else '',
                columns=columns, groups=groups, sorts=sorts, order=', '.join(order), root=next(iter(roots), ''))


def read_value(record, column, child):
    line, path = column['line'], column['path']
    if line.display_mode == 'rows' and column['root']:
        record, path = child, path[len(column['root'].split('.')):]
    if not record:
        return None, None
    records = record
    for field in path[:-1]:
        records = records.mapped(field.name)
        records.check_access('read')
    last = path[-1] if path else None
    if last and last.relational:
        records = records.mapped(last.name)
        records.check_access('read')
    if line.display_mode == 'count':
        return len(records), None
    values, currency = [], None
    for rec in records:
        if not last or last.relational:
            val = rec.display_name
        else:
            val = rec[last.name]
            if val is False and last.type != 'boolean':
                continue
            if last.type == 'html':
                val = html2plaintext(val)
            elif last.type == 'selection':
                val = column['labels'].get(val, val)
            elif last.type == 'datetime':
                val = fields.Datetime.context_timestamp(rec, val).replace(tzinfo=None)
            elif last.type == 'monetary':
                currency = rec[last.get_currency_field(rec)].id
        values.append(val)
    if column['root'] and line.display_mode != 'rows':
        return ('\n' if line.display_mode == 'newline' else ', ').join(map(str, values)), None
    return (values[0] if values else None), currency


def bucket(value, unit):
    if value is None:
        return '(Empty)'
    if not unit:
        return value
    day = value.date() if isinstance(value,datetime) else value
    return dict(day=str(day), week=str(day-timedelta(days=day.weekday())),
                month=day.strftime('%Y-%m'), quarter=f'{day.year} Q{(day.month-1)//3+1}',
                year=str(day.year))[unit]


def batches(plan, count, opts):
    model = plan['model']
    for offset in range(0, count, opts['batch']):
        yield model.search(plan['domain'], order=plan['order'], offset=offset,
                           limit=min(count-offset, opts['batch']))


def ordered_batches(plan, count, opts):
    # Ordering raw timestamps first can split a secondary group across days.
    # Keep just sort keys and parent IDs when grouping into calendar periods.
    keys = plan['groups'] + plan['sorts']
    columns = plan['columns']
    if not any(columns[i]['line'].bucket for i in plan['groups']):
        yield from batches(plan,count,opts)
        return
    entries = []
    for batch in batches(plan,count,opts):
        for rec in batch:
            values = []
            for index in keys:
                col = columns[index]
                value = read_value(rec,col,None)[0]
                if index in plan['groups'] and value is not None:
                    value = bucket(value,col['line'].bucket)
                values.append((value is None,value))
            entries.append((rec.id,values))
        if count >= opts['large']:
            batch.invalidate_recordset()
    for pos in reversed(range(len(keys))):
        entries.sort(key=lambda entry:entry[1][pos],reverse=columns[keys[pos]]['line'].descending)
    for offset in range(0,len(entries),opts['batch']):
        yield plan['model'].browse([rid for rid,_ in entries[offset:offset+opts['batch']]])


def rows(plan, count, opts):
    for batch in ordered_batches(plan,count,opts):
        for rec in batch:
            children = rec.mapped(plan['root']) if plan['root'] else None
            if children:
                children.check_access('read')
            for n, child in enumerate(children or [None]):
                cells = [read_value(rec, col, child) if not n or col['root'] and col['line'].display_mode == 'rows'
                         else (None, None) for col in plan['columns']]
                yield rec.id, cells
        if count >= opts['large']:
            batch.invalidate_recordset()
