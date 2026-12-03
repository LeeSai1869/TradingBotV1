import importlib.util
import math
import json
from pathlib import Path
import unittest

PATH=Path(__file__).resolve().parents[2]/'Section_12_Research/reports/di_ratio/ENAUSDT_5m_30days_20261203/build_study.py'
spec=importlib.util.spec_from_file_location('di_ratio_study',PATH)
study=importlib.util.module_from_spec(spec);spec.loader.exec_module(study)

class DIRatioStudy(unittest.TestCase):
    def test_formulas_symmetry_and_absolute_strength(self):
        a=study.variants(20,10);b=study.variants(10,20)
        self.assertEqual(a['ratio'],2);self.assertEqual(a['log'],1)
        self.assertAlmostEqual(a['balance'],1/3);self.assertEqual(a['weighted'],10)
        for key in ('log','balance','weighted'):self.assertEqual(a[key],-b[key])
        strong=study.variants(40,20)
        self.assertEqual(strong['log'],a['log']);self.assertEqual(strong['balance'],a['balance'])
        self.assertEqual(strong['weighted'],2*a['weighted'])

    def test_zero_and_invalid_inputs_are_not_fabricated(self):
        self.assertEqual(study.variants(0,0),dict(ratio=None,log=None,balance=None,weighted=None,spread=0))
        self.assertEqual(study.variants(10,0)['balance'],1)
        self.assertIsNone(study.variants(10,0)['weighted'])
        self.assertEqual(study.variants(0,10)['ratio'],0)
        for p,m in ((None,10),(-1,10),(math.inf,10),(10,math.nan),(True,10)):
            self.assertTrue(all(v is None for v in study.variants(p,m).values()))
        self.assertEqual(study.variants(10,10)['weighted'],0)

    def test_trough_is_confirmed_on_rise_and_entry_is_next_candle(self):
        rows=[{'log':x} for x in (0,-1,-2,-2,-1,0)]
        self.assertEqual(study.confirmed_troughs(rows,'log'),[dict(origin_index=2,confirmation_index=4,entry_index=5)])
        self.assertEqual(study.confirmed_troughs(rows[:4],'log'),[])
        self.assertEqual(study.confirmed_troughs(rows+[{'log':-999}],'log'),study.confirmed_troughs(rows,'log'))

    def test_outcome_alignment_does_not_fill_on_confirmation_close(self):
        rows=[dict(log=x,open=10,high=12,low=8,close=11) for x in (0,-2,-1,0,0,0)]
        rows[2]['close']=999
        results=study.outcomes(rows,'log')['forward_windows']['15min']
        self.assertAlmostEqual(results['median_return_pct'],10)
        self.assertAlmostEqual(results['median_worst_low_pct'],-20)

    def test_month_sample_confirms_balance_has_no_new_trough_timing(self):
        data=json.loads((PATH.parent/'variant_results.json').read_text())
        self.assertTrue(data['log_and_balance_same_trough_confirmations'])
        self.assertEqual(data['log']['forward_windows'],data['balance']['forward_windows'])
