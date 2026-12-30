from __future__ import annotations
import argparse,datetime,json,sys
from .audit import AuditError,audit_csv

def human(r):
    lines=[f"MarketSeriesAudit | {r['input_rows']} rows | {r['series_count']} comparable series | {r['finding_count']} findings | as of {r['as_of']}"]
    for i in r['issues']:lines.append(f"  {i['severity'].upper()} row {i['row']}: {i['code']} - {i['message']}")
    for s in r['series']:
        ident=' | '.join(f'{k}={v}' for k,v in s['identity'].items());c=s['coverage'];st=s['statistics']
        lines.append(f"\n[{s['status'].upper()}] {ident}")
        lines.append(f"  period: {c['first_period']} .. {c['last_period']}; usable {c['usable_periods']}/{c['expected_periods']}; missing {c['missing_periods']}; age {c['age_periods']} periods")
        if st:lines.append(f"  min {st['min']} | max {st['max']} | first {st['first_value']} | last {st['last_value']} | endpoint change {st['absolute_change']} | percent {st['percent_change']}")
        else:lines.append('  Statistics withheld: no usable observations or integrity errors.')
        for i in s['issues']:lines.append(f"  {i['severity'].upper()} {i['code']} - {i['message']}")
    lines.append('\nNo demand, shortage, inventory or forecast inference. Coverage is within observed interval only.')
    return '\n'.join(lines)

def main(argv=None):
    p=argparse.ArgumentParser(description='Audit local commodity measurement series without fuzzy matching or conversion.')
    p.add_argument('csv');p.add_argument('--format',choices=['text','json'],default='text');p.add_argument('--as-of',type=datetime.date.fromisoformat,help='UTC reference date YYYY-MM-DD; default today');p.add_argument('--max-age-periods',type=int,default=3,help='maximum elapsed periods for each series grain (default 3)');args=p.parse_args(argv)
    try:r=audit_csv(args.csv,as_of=args.as_of,max_age_periods=args.max_age_periods)
    except AuditError as exc:
        if args.format=='json':print(json.dumps({'error':str(exc),'schema_version':1}))
        else: print(f'marketseriesaudit: {exc}',file=sys.stderr)
        return 2
    print(json.dumps(r,indent=2,ensure_ascii=True) if args.format=='json' else human(r))
    return int(r['finding_count']>0)
if __name__=='__main__':raise SystemExit(main())
