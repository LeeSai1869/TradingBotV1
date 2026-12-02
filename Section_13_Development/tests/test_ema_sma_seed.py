import copy
import math
import unittest
from unittest.mock import patch
from Section_4_Features.features import trend
from Section_4_Features.execution import runtime as rt, checkpoint, components
from Section_4_Features.execution.engine import Engine
from test_complete_conversion import bar
import test_selective_features as fixtures


def legacy_ema(state,value,length):
    if not rt.is_na(value):
        alpha=2/(length+1)
        state['value']=value if 'value' not in state else alpha*value+(1-alpha)*state['value']
    return state.get('value',rt.NA)


class EMASeed(unittest.TestCase):
    def test_warmup_and_sma_seed_for_all_periods(self):
        for period in (7,25,50,100,200,300):
            state={}
            for value in range(1,period):
                self.assertTrue(math.isnan(trend.calculate_ema(state,value,period)))
            self.assertEqual(trend.calculate_ema(state,period,period),(period+1)/2)
            expected=(2/(period+1))*(period+1)+(1-2/(period+1))*(period+1)/2
            self.assertEqual(trend.calculate_ema(state,period+1,period),expected)

    def test_binance_monthly_reference(self):
        state={'value':43350.438074198784}
        self.assertAlmostEqual(trend.calculate_ema(state,60030.26,100),43680.731577680,
                               places=7)

    def test_missing_close_does_not_advance_seed(self):
        state={}
        self.assertTrue(math.isnan(trend.calculate_ema(state,rt.NA,3)))
        self.assertEqual(state,{})
        for price in (10,20):trend.calculate_ema(state,price,3)
        self.assertTrue(math.isnan(trend.calculate_ema(state,rt.NA,3)))
        self.assertEqual(trend.calculate_ema(state,30,3),20)

    def test_checkpoint_and_preview_forks_preserve_seed(self):
        engine=Engine('ETHUSDT','1m')
        for i in range(99):engine.step(bar(i,100+i))
        restored=checkpoint.restore('ETHUSDT','1m',checkpoint.dump(engine,(0,0)),(0,0))
        first=copy.deepcopy(restored).step(bar(99,199))
        changed=copy.deepcopy(restored).step(bar(99,299))
        self.assertEqual(first['ema100'],149.5)
        self.assertEqual(changed['ema100'],150.5)
        self.assertEqual(len(restored.context.technical['812']['seed']),99)
        self.assertIsNone(first['ema200'])


class EMASeedMigration(unittest.TestCase):
    finish=fixtures.SelectiveFeatures.finish
    raw_features=fixtures.SelectiveFeatures.raw_features
    # Inherit the disposable DB setup, but no unrelated base test cases.
    def setUp(self):
        with patch.object(trend,'calculate_ema',legacy_ema):
            with patch.object(components,'_CATALOG',components.Catalog()):
                fixtures.SelectiveFeatures.setUp(self)
        self.stack.enter_context(patch.object(components,'_CATALOG',components.Catalog()))

    def test_migrate_old_seed_without_rewriting_rsi(self):
        reference=Engine('ETHUSDT','1m')
        expected=[reference.step(client) for client in self.clients]
        self.finish()
        for before,actual,wanted in zip(self.before,self.raw_features(),expected):
            for field in ('ema7','ema25','ema50','ema100','ema200','ema300'):
                self.assertEqual(actual[field],wanted[field],field)
            self.assertEqual(actual['rsi'],before['rsi'])
