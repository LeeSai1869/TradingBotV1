"""Stored wick measurements, null semantics and isolated selective backfill."""
import json,unittest
from Section_4_Features.features.wick_measurements import ratio,EXPORTS
from Section_4_Features.execution import components,selective,checkpoint
from Section_1_Global_Core.memory_storage.Storage import features_store
from test_selective_features import SelectiveFeatures

class WickRatios(unittest.TestCase):
    def test_bull_and_bear_use_same_body_and_separate_wicks(self):
        for o,c in ((10,12),(12,10)):
            row=dict(open=o,close=c,high=15,low=9)
            self.assertEqual(ratio(row,'upper','body'),1.5)
            self.assertEqual(ratio(row,'lower','body'),.5)
            self.assertEqual(ratio(row,'upper','range'),.5)
            self.assertAlmostEqual(ratio(row,'lower','range'),1/6)
    def test_doji_flat_and_invalid_never_manufacture_infinity_or_zero(self):
        row=dict(open=10,close=10,high=12,low=9)
        self.assertIsNone(ratio(row,'lower','body'))
        self.assertAlmostEqual(ratio(row,'lower','range'),1/3)
        for row in (dict(open=10,close=10,high=10,low=10),dict(open=10,close=11,high=9,low=8)):
            self.assertIsNone(ratio(row,'upper','range'))

class StoredWickBackfill(unittest.TestCase):
    setUp=SelectiveFeatures.setUp
    raw_features=SelectiveFeatures.raw_features
    finish=SelectiveFeatures.finish
    def test_real_columns_and_targeted_backfill_preserve_other_features(self):
        old={k:v for k,v in self.engine.component_sources.items() if not k.startswith('Section_4_Features.features.wick_measurements:')}
        self.engine.component_sources=old
        plan=components.catalog().plan(selective.changed(self.engine))
        self.assertEqual(set(plan.columns),set(EXPORTS))
        conn=features_store.open_db()
        try:
            columns={r[1]:r[6] for r in conn.execute('PRAGMA table_xinfo(features)')}
            self.assertTrue(all(columns[f]==0 for f in EXPORTS)) # REAL stored columns, not generated/read projections.
            with conn:
                for field in EXPORTS:conn.execute('UPDATE features SET '+field+'=NULL')
                conn.execute('UPDATE feature_engine_state SET state=?',(checkpoint.dump(self.engine,(0,0)),))
            before=self.raw_features()
        finally:conn.close()
        self.finish()
        after=self.raw_features()
        self.assertEqual(len(before),len(after))
        for old,new,client in zip(before,after,self.clients):
            for field in EXPORTS:
                side='upper' if field.startswith('upper') else 'lower'
                self.assertEqual(new[field],ratio(client,side,'body' if '_body_' in field else 'range'))
            for key in old:
                if key not in EXPORTS:self.assertEqual(old[key],new[key],key)
        from Section_8_Decision_Engine.strategy_catalog import field_catalog
        source=dict(version='memory-candle-source-v1',symbol='ETHUSDT',timeframe='1m',source_id='wick',observed_as_of=10**12,candles=[dict(client,features=packet,feature_valid=True) for client,packet in zip(self.clients,after)],engine_history={})
        catalog={f['id'] for f in field_catalog(source)['fields']}
        self.assertTrue(all('feature.'+f in catalog for f in EXPORTS))
        for packet in after:
            if packet.get('di_plus') is not None and packet.get('di_minus') is not None:self.assertAlmostEqual(packet['di_spread'],abs(packet['di_plus']-packet['di_minus']))

if __name__=='__main__':unittest.main()
