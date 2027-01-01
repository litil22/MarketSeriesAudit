import csv, datetime as dt, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from marketseriesaudit import audit_csv, AuditError
from marketseriesaudit.audit import REQUIRED, MAX_BYTES, MAX_ROWS

AS_OF=dt.date(2026,4,1)
BASE=dict(country='AF',market_id='DEMO',commodity='wheat',subtype='grain',unit='kg',currency='AFN',grain='monthly',measure='retail_price',source='synthetic',date='2026-01',value='10')
def r(**kw):return BASE|kw
class AuditTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'data.csv'
 def tearDown(self):self.tmp.cleanup()
 def write(self,rows,fields=REQUIRED):
  with self.path.open('w',encoding='utf8',newline='') as f:
   w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 def run_rows(self,rows,**kwargs):self.write(rows);return audit_csv(self.path,as_of=AS_OF,**kwargs)
 def series(self,rows,**kwargs):return self.run_rows(rows,**kwargs)['series'][0]
 def test_clean_exact_change(self):
  s=self.series([r(value='10.00'),r(date='2026-02',value='12.5'),r(date='2026-03',value='11')]);self.assertEqual(s['status'],'ok');self.assertEqual(s['statistics']['percent_change'],'10');self.assertEqual(s['statistics']['max'],'12.5');self.assertEqual(s['coverage']['usable_periods'],3)
 def test_sort_and_decimal_precision(self):
  s=self.series([r(date='2026-03',value='0.3'),r(date='2026-01',value='0.1'),r(date='2026-02',value='0.2')]);self.assertEqual(s['statistics']['absolute_change'],'0.2');self.assertEqual(s['statistics']['percent_change'],'200')
 def test_all_identity_dimensions_separate(self):
  subsets=[r(country='BD'),r(market_id='other'),r(commodity='rice'),r(subtype='flour'),r(unit='50kg-bag'),r(currency='USD'),r(grain='annual',date='2026'),r(measure='wholesale_price'),r(source='other')];res=self.run_rows([r(),*subsets]);self.assertEqual(res['series_count'],10);self.assertTrue(all(s['statistics']['absolute_change'] is None for s in res['series']))
 def test_case_mismatch_not_normalized(self):self.assertEqual(self.run_rows([r(),r(commodity='Wheat')])['series_count'],2)
 def test_duplicates_same_decimal(self):
  s=self.series([r(),r(value='10.000'),r(date='2026-02',value='11')]);self.assertEqual(s['same_value_duplicate_rows'],1);self.assertEqual(s['coverage']['usable_periods'],2);self.assertEqual(s['status'],'warning');self.assertIsNotNone(s['statistics'])
 def test_conflict_quarantines_all(self):
  s=self.series([r(),r(value='20'),r(date='2026-02',value='11')]);self.assertEqual(s['conflicting_periods'],['2026-01']);self.assertIsNone(s['statistics']);self.assertEqual(s['status'],'error')
 def test_missing_value_not_zero(self):
  s=self.series([r(value=''),r(date='2026-02',value='0')]);self.assertIsNone(s['statistics']);self.assertEqual(s['coverage']['missing_periods'],1)
 def test_valid_plus_invalid_same_period_not_usable(self):
  s=self.series([r(),r(value=""),r(date="2026-02")]);self.assertEqual(s["coverage"]["usable_periods"],1);self.assertEqual(s["coverage"]["missing_examples"],["2026-01"]);self.assertIsNone(s["statistics"])
 def test_zero_baseline_no_percentage(self):
  s=self.series([r(value='0'),r(date='2026-02',value='4')]);self.assertEqual(s['statistics']['min'],'0');self.assertIsNone(s['statistics']['percent_change'])
 def test_gap_exact(self):
  s=self.series([r(date='2026-01'),r(date='2026-04')]);self.assertEqual(s['coverage']['missing_examples'],['2026-02','2026-03']);self.assertEqual(s['coverage']['coverage_ratio'],'0.5');self.assertEqual(s['status'],'warning')
 def test_gap_bounded(self):
  s=self.series([r(grain='daily',date='0001-01-01'),r(grain='daily',date='2026-04-01')]);self.assertEqual(len(s['coverage']['missing_examples']),10);self.assertGreater(s['coverage']['missing_periods'],700000)
 def test_stale_calendar_period(self):
  s=self.series([r()],max_age_periods=2);self.assertEqual(s['coverage']['age_periods'],3);self.assertTrue(s['coverage']['stale'])
 def test_exact_boundary_not_stale(self):self.assertFalse(self.series([r()],max_age_periods=3)['coverage']['stale'])
 def test_leap_day_daily(self):
  s=self.series([r(grain='daily',date='2024-02-28'),r(grain='daily',date='2024-03-01')]);self.assertEqual(s['coverage']['missing_examples'],['2024-02-29'])
 def test_impossible_day_rejected(self):self.assertIsNone(self.series([r(grain='daily',date='2025-02-29')])['statistics'])
 def test_future_rejected(self):self.assertIsNone(self.series([r(date='2026-05')])['statistics'])
 def test_month_requires_exact_grain(self):self.assertIsNone(self.series([r(date='2026-01-01')])['statistics'])
 def test_annual_gap(self):
  s=self.series([r(grain='annual',date='2023'),r(grain='annual',date='2025')]);self.assertEqual(s['coverage']['missing_examples'],['2024'])
 def test_invalid_numeric_variants(self):
  for value in ['NaN','inf','1e6','1,000','-1',' 12','1.','+','1'*25]:
   with self.subTest(value=value):self.assertIsNone(self.series([r(value=value)])['statistics'])
 def test_identity_malformed(self):
  for row in [r(subtype=''),r(unit=' kg'),r(country='af'),r(currency='NONE'),r(measure='price'),r(measure='production'),r(grain='Weekly'),r(source='')]:
   with self.subTest(row=row):self.assertEqual(self.run_rows([row])['series_count'],0)
 def test_non_price_negative_no_percentage(self):
  s=self.series([r(measure='temperature',currency='NONE',value='-4'),r(measure='temperature',currency='NONE',date='2026-02',value='1')]);self.assertEqual(s['statistics']['absolute_change'],'5');self.assertIsNone(s['statistics']['percent_change'])
 def test_not_header_only_ok(self):self.assertEqual(self.run_rows([])['issues'][0]['code'],'no_observations')
 def test_missing_header_fatal(self):self.path.write_text('date,value\n2026-01,1\n');self.assertRaises(AuditError,audit_csv,self.path)
 def test_duplicate_header_fatal(self):self.path.write_text(','.join(REQUIRED+('value',))+'\n');self.assertRaises(AuditError,audit_csv,self.path)
 def test_unknown_header_fatal(self):self.path.write_text(','.join(REQUIRED+('unspecified_dimension',))+'\n');self.assertRaises(AuditError,audit_csv,self.path)
 def test_untrusted_header_cannot_inject_terminal_controls(self):
  self.path.write_text(",".join(REQUIRED+("\x1b[31m",))+"\n")
  with self.assertRaises(AuditError) as ctx:audit_csv(self.path)
  self.assertNotIn("\x1b",str(ctx.exception))
 def write_raw(self,rows,fields=REQUIRED):
  with self.path.open('w',encoding='utf8',newline='') as f:
   w=csv.writer(f);w.writerow(fields);w.writerows(rows)
  return audit_csv(self.path,as_of=AS_OF)
 def test_shape_error_known_identity_quarantines_series_and_date(self):
  vals=[BASE[f] for f in REQUIRED[:-2]]
  res=self.write_raw([vals+['2026-01','10'],vals+['2026-02'],vals+['2026-03','15']])
  series=res['series'][0]
  self.assertEqual(series['status'],'error')
  self.assertIsNone(series['statistics'])
  self.assertEqual(series['coverage']['missing_examples'],['2026-02'])
  self.assertEqual(series['coverage']['usable_periods'],2)
  self.assertEqual([i['code'] for i in series['issues']],['row_shape','missing_periods'])
 def test_shape_error_duplicate_period_unusable_unrelated_series_preserved(self):
  vals=[BASE[f] for f in REQUIRED[:-2]]
  other=[r(source='other')[f] for f in REQUIRED]
  report=self.write_raw([vals+['2026-01','10'], vals+['2026-02','12'], vals+['2026-02','12','unexpected'],other])
  by_source={s['identity']['source']:s for s in report['series']}
  bad=by_source['synthetic']; good=by_source['other']
  self.assertEqual(bad['status'],'error');self.assertIsNone(bad['statistics'])
  self.assertEqual(bad['coverage']['usable_periods'],1)
  self.assertEqual(bad['coverage']['missing_examples'],['2026-02'])
  self.assertEqual(good['status'],'ok');self.assertEqual(good['statistics']['first_value'],'10')
 def test_truncated_date_with_known_identity_quarantines_no_invented_period(self):
  vals=[BASE[f] for f in REQUIRED[:-2]]
  report=self.write_raw([vals+['2026-01','10'], vals])
  series=report['series'][0]
  self.assertEqual(series['status'],'error');self.assertIsNone(series['statistics'])
  self.assertEqual(series['coverage']['first_period'],'2026-01')
  self.assertEqual(series['coverage']['last_period'],'2026-01')
  self.assertEqual(series['coverage']['expected_periods'],1)
  self.assertEqual([i['code'] for i in series['issues']],['row_shape'])
 def test_shape_error(self):self.path.write_text(','.join(REQUIRED)+'\nAF,DEMO\n');self.assertEqual(audit_csv(self.path,as_of=AS_OF)['issues'][0]['code'],'row_shape')
 def test_missing_file(self):self.assertRaises(AuditError,audit_csv,self.path)
 def test_bom(self):self.write([r()]);self.path.write_bytes(b'\xef\xbb\xbf'+self.path.read_bytes());self.assertEqual(audit_csv(self.path,as_of=AS_OF)['series_count'],1)
 def test_invalid_utf8(self):self.path.write_bytes(b'\xff');self.assertRaises(AuditError,audit_csv,self.path)
 def test_oversize(self):
  with self.path.open('wb') as f:f.truncate(MAX_BYTES+1)
  self.assertRaises(AuditError,audit_csv,self.path)
 def test_record_cap(self):
  self.write([r()]*(MAX_ROWS+1));self.assertRaises(AuditError,audit_csv,self.path)
 def test_bad_age_limit(self):self.write([r()]);self.assertRaises(AuditError,audit_csv,self.path,max_age_periods=-1)
 def test_cli_exit_clean(self):
  self.write([r()]);c=subprocess.run([sys.executable,'-m','marketseriesaudit',str(self.path),'--format','json','--as-of','2026-03-01'],capture_output=True,text=True);self.assertEqual(c.returncode,0);self.assertEqual(json.loads(c.stdout)['finding_count'],0)
 def test_cli_exit_findings(self):
  self.write([r(),r(value='20')]);c=subprocess.run([sys.executable,'-m','marketseriesaudit',str(self.path),'--format','json','--as-of','2026-03-01'],capture_output=True,text=True);self.assertEqual(c.returncode,1);self.assertEqual(json.loads(c.stdout)['series'][0]['status'],'error')
 def test_cli_exit_fatal(self):
  c=subprocess.run([sys.executable,'-m','marketseriesaudit',str(self.path),'--format','json'],capture_output=True,text=True);self.assertEqual(c.returncode,2);self.assertIn('error',json.loads(c.stdout))

if __name__=='__main__':unittest.main()
