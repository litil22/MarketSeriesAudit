"""Strict identity, date and numeric validation with no conversion or inference."""
from __future__ import annotations
import csv
import datetime as dt
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import TextIO

IDENTITY = ('country', 'market_id', 'commodity', 'subtype', 'unit', 'currency', 'grain', 'measure', 'source')
REQUIRED = IDENTITY + ('date', 'value')
MAX_ROWS = 50_000
MAX_BYTES = 16 * 1024 * 1024
MAX_COLUMNS = 64
TOKEN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:/ -]{0,159}$')
VALUE = re.compile(r'^[+-]?(?:\d{1,24})(?:\.\d{1,12})?$')
ISO2 = re.compile(r'^[A-Z]{2}$')
CURRENCY = re.compile(r'^(?:[A-Z]{3}|NONE)$')
GRAINS = frozenset(('daily','monthly','annual'))
PRICE_MEASURES = frozenset(('retail_price','wholesale_price','farmgate_price'))

class AuditError(ValueError):
    """Fatal file/schema failure that prevents a trustworthy audit."""

def period(date: str, grain: str) -> tuple[int,dt.date]:
    if grain == 'daily':
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date): raise ValueError('expected YYYY-MM-DD')
        d = dt.date.fromisoformat(date); return d.toordinal(), d
    if grain == 'monthly':
        if not re.fullmatch(r'\d{4}-\d{2}',date): raise ValueError('expected YYYY-MM')
        d=dt.date.fromisoformat(date+'-01'); return d.year*12+d.month-1,d
    if grain == 'annual':
        if not re.fullmatch(r'\d{4}',date): raise ValueError('expected YYYY')
        d=dt.date(int(date),1,1); return d.year,d
    raise ValueError('unknown time grain')

def label(period_id: int, grain: str) -> str:
    if grain=='daily': return dt.date.fromordinal(period_id).isoformat()
    if grain=='monthly': y,m=divmod(period_id,12);return f'{y:04d}-{m+1:02d}'
    return f'{period_id:04d}'

def num(d: Decimal) -> str:
    if not d: return '0'
    s=format(d,'f');return s.rstrip('0').rstrip('.') if '.' in s else s

def issue(code: str, message: str, *, row: int|None=None, severity='warning') -> dict:
    return {'code':code,'severity':severity,'row':row,'message':message}

def _read(stream: TextIO, as_of: dt.date, max_age_periods: int) -> dict:
    # strict reader with bounded source bytes, fields and rows
    reader=csv.DictReader(stream, strict=True)
    fields=reader.fieldnames
    if not fields: raise AuditError('empty file or header')
    if len(fields)>MAX_COLUMNS or len(fields)!=len(set(fields)) or any(f is None or not f or len(f)>160 for f in fields):
        raise AuditError('invalid or duplicate CSV headers')
    missing=[f for f in REQUIRED if f not in fields]
    if missing: raise AuditError('missing required columns: '+', '.join(missing))
    if (extra:=set(fields)-set(REQUIRED)-{'note'}): raise AuditError('unexpected columns: '+', '.join(repr(f) for f in sorted(extra)))
    global_issues=[]; groups=defaultdict(lambda:{'periods':defaultdict(list),'issues':[],'invalid_dates':set()})
    input_rows=0
    for row in reader:
        input_rows+=1
        line=reader.line_num
        if input_rows>MAX_ROWS:raise AuditError(f'more than {MAX_ROWS} data records')
        malformed = None in row or any(v is None for v in row.values())
        shape_issue = issue('row_shape','row has too many/few fields',row=line,severity='error') if malformed else None
        vals=tuple(row[f] for f in IDENTITY)
        if any(v is None or not TOKEN.fullmatch(v) or v!=v.strip() for v in vals):
            global_issues.append(shape_issue or issue('identity','identity fields must be nonempty, exact ASCII tokens without leading/trailing whitespace',row=line,severity='error'));continue
        country,market,commodity,subtype,unit,currency,grain,measure,source=vals
        if not ISO2.fullmatch(country) or not CURRENCY.fullmatch(currency) or grain not in GRAINS:
            global_issues.append(shape_issue or issue('identity','country must be an uppercase 2-letter code; currency uppercase 3-letter or NONE; grain daily/monthly/annual',row=line,severity='error'));continue
        if measure=='price' or (measure in PRICE_MEASURES and currency=='NONE') or (measure not in PRICE_MEASURES and currency!='NONE'):
            global_issues.append(shape_issue or issue('identity','use retail_price/wholesale_price/farmgate_price with currency; non-price measures require NONE',row=line,severity='error'));continue
        g=groups[vals]
        if shape_issue:
            # The identity is known, but a malformed record is never a usable
            # observation, even if another row reports a value for its period.
            g['issues'].append(shape_issue)
            if row['date'] is not None:
                try:
                    p,d=period(row['date'],grain)
                    if d<=as_of:g['invalid_dates'].add(p)
                except ValueError:
                    pass  # Do not invent an endpoint for a malformed/invalid date.
            continue
        try:
            p,d=period(row['date'],grain)
            if d>as_of: raise ValueError('date is later than as_of')
        except ValueError as exc:
            g['issues'].append(issue('invalid_date',str(exc),row=line,severity='error'));continue
        value=row['value']
        if not value:
            g['issues'].append(issue('missing_value','value is empty; not zero',row=line,severity='error'));g['invalid_dates'].add(p);continue
        if not VALUE.fullmatch(value):
            g['issues'].append(issue('invalid_value','expected bounded plain decimal; exponents, NaN, infinity and separators not accepted',row=line,severity='error'));g['invalid_dates'].add(p);continue
        try: v=Decimal(value)
        except InvalidOperation:
            g['issues'].append(issue('invalid_value','invalid decimal',row=line,severity='error'));g['invalid_dates'].add(p);continue
        if not v.is_finite() or (measure in PRICE_MEASURES and v<0):
            g['issues'].append(issue('invalid_value','non-finite or negative price',row=line,severity='error'));g['invalid_dates'].add(p);continue
        g['periods'][p].append((v,line,row.get('source','')))
    if not input_rows: global_issues.append(issue('no_observations','header exists but no data records',severity='error'))
    reports=[]
    for identity,g in sorted(groups.items()):
        grain=identity[6];is_annual=grain=='annual'; as_period,_=period(as_of.isoformat()[:4] if is_annual else as_of.isoformat()[:7] if grain=='monthly' else as_of.isoformat(),grain)
        unique={};conflicts=[];duplicates=0; series_issues=g['issues']
        for p,observations in sorted(g['periods'].items()):
            values=set(o[0] for o in observations)
            if len(values)>1:
                conflicts.append(label(p,grain));series_issues.append(issue('conflicting_values',f'{label(p,grain)} has {len(values)} distinct values; no canonical value selected',severity='error'))
            else:
                unique[p]=next(iter(values));duplicates+=len(observations)-1
                if len(observations)>1:series_issues.append(issue('duplicates',f'{label(p,grain)} appears {len(observations)} times with same numeric value'))
        # A period containing an invalid/missing source value is not fully usable, even if another row has a valid value.
        for p in g['invalid_dates']: unique.pop(p,None)
        known_dates=set(g['periods'])|g['invalid_dates']; clean_dates=sorted(unique)
        summary={'first_period':None,'last_period':None,'expected_periods':0,'usable_periods':len(unique),'missing_periods':0,'missing_examples':[],'coverage_ratio':None,'age_periods':None,'stale':None}
        if known_dates:
            start,end=min(known_dates),max(known_dates); expected=end-start+1
            # Only calendar windows between source endpoints. No fabricated records; bounded gap preview.
            gaps=[];cursor=start
            for p in clean_dates+[end+1]:
                while cursor<p and len(gaps)<10:gaps.append(label(cursor,grain));cursor+=1
                cursor=p+1
                if len(gaps)>=10:break
            age=as_period-max(clean_dates) if clean_dates else None
            with localcontext() as ctx:
                ctx.prec=28; coverage=num((Decimal(len(unique))/expected).quantize(Decimal('0.000001')))
            summary.update(first_period=label(start,grain),last_period=label(end,grain),expected_periods=expected,missing_periods=expected-len(unique),missing_examples=gaps,coverage_ratio=coverage,age_periods=age,stale=age>max_age_periods if age is not None else None)
            if summary['missing_periods']:series_issues.append(issue('missing_periods',f"{summary['missing_periods']} periods between endpoints are not usable"))
            if summary['stale']:series_issues.append(issue('stale',f'latest usable period is {age} {grain} periods old'))
        else:series_issues.append(issue('no_usable_date','no dated observations',severity='error'))
        stats=None
        # Quarantine entire series for conflicts or invalid entries; missing calendar periods are visible but do not invent values.
        if unique and not any(i['severity']=='error' for i in series_issues):
            low=min(unique.values());high=max(unique.values());first=unique[clean_dates[0]];last=unique[clean_dates[-1]]
            with localcontext() as ctx:
                ctx.prec=80; change=last-first; pct=(change/abs(first)*100).quantize(Decimal('0.000001')) if first>0 and last>=0 and len(unique)>1 else None
            stats={'min':num(low),'max':num(high),'first_value':num(first),'last_value':num(last),'absolute_change':num(change) if len(unique)>1 else None,'percent_change':num(pct) if pct is not None else None,'interpretation':'Observed endpoints only; no interpolation, forecast, demand, inventory or shortage inference.'}
        reports.append({'identity':dict(zip(IDENTITY,identity)),'status':'error' if any(i['severity']=='error' for i in series_issues) else 'warning' if series_issues else 'ok','coverage':summary,'same_value_duplicate_rows':duplicates,'conflicting_periods':conflicts,'statistics':stats,'issues':series_issues})
    findings=len(global_issues)+sum(len(g['issues']) for g in reports)
    return {'schema_version':1,'as_of':as_of.isoformat(),'max_age_periods_by_grain':max_age_periods,'input_rows':input_rows,'series_count':len(reports),'finding_count':findings,'issues':global_issues,'series':reports,'limitations':['Exact source-provided identity labels, including source and measurement kind; no fuzzy matching, currency/quantity conversion, market aggregation or date resampling.','User supplies reliable country, market, measure and subtype identities. This tool does not independently authenticate provenance.','Coverage is internal to each observed interval, not a census or guaranteed reporting frequency. Age uses time periods rather than days.','Descriptive values only: no demand, consumer counts, stock, or forecasts.']}

def audit_csv(path: str|Path, *, as_of: dt.date|None=None, max_age_periods: int=3) -> dict:
    """Audit a bounded UTF-8 CSV. Fatal schema/IO errors raise AuditError."""
    if not isinstance(max_age_periods,int) or not 0<=max_age_periods<=10000:raise AuditError('max_age_periods must be 0..10000')
    if as_of is None:as_of=dt.datetime.now(dt.timezone.utc).date()
    if not isinstance(as_of,dt.date) or isinstance(as_of,dt.datetime):raise AuditError('as_of must be a date')
    p=Path(path)
    try:
        if not p.is_file():raise AuditError('input must be a regular file')
        # Read at most MAX_BYTES+1 even if the file changes after initial check.
        with p.open('rb') as f: data=f.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:raise AuditError(f'file exceeds {MAX_BYTES} bytes')
        import io
        with io.StringIO(data.decode('utf-8-sig'),newline='') as f:return _read(f,as_of,max_age_periods)
    except (OSError,UnicodeError,csv.Error) as exc:raise AuditError(f'cannot read CSV: {exc}') from exc
