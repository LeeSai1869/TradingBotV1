import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from Section_11_UI_UX.server import range_profile, drawing_routes
from Section_1_Global_Core import range_volume_profile as source

class RangeProfileTests(unittest.TestCase):
    def test_volume_conservation_poc_and_contiguous_value_area(self):
        result=range_profile.calculate([(0,0,8,80),(1,2,2,100)],8,.7)
        self.assertAlmostEqual(result['total_volume'],180)
        self.assertEqual(result['levels']['poc'],2.5)
        self.assertEqual(result['levels']['va_low'],0)
        self.assertEqual(result['levels']['va_high'],3)
        self.assertGreaterEqual(sum(b['volume'] for b in result['bins'] if b['value_area']),126)
        self.assertEqual(range_profile.calculate([])['status'],'empty')
        self.assertEqual(range_profile.calculate([(0,2,2,0)])['status'],'empty')
        flat=range_profile.calculate([(0,2,2,10)])
        self.assertAlmostEqual(flat['total_volume'],10)
        self.assertTrue(all(b['high']>b['low'] for b in flat['bins']))

    def test_range_is_read_only_closed_only_and_not_viewport_limited(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'raw.db'
            conn=sqlite3.connect(path)
            conn.execute('CREATE TABLE klines (symbol,interval,open_time,close_time,low,high,volume,open,close)')
            conn.executemany('INSERT INTO klines VALUES (?,?,?,?,?,?,?,?,?)',[
                ('BTCUSDT','5m',i*300000,(i+1)*300000-1,10,20,100,12,18) for i in range(10)])
            conn.commit();conn.close();before=path.read_bytes()
            with patch.object(source.klines_store,'DB_PATH',path),patch.object(source.time,'time',return_value=1800):
                result=range_profile.snapshot('BTCUSDT','5m',300000,2700000,8)
            self.assertEqual(result['candles'],5)
            self.assertEqual(result['first_open_time'],300000)
            self.assertEqual(result['last_open_time'],1500000)
            self.assertEqual(result['total_volume'],500)
            self.assertEqual(path.read_bytes(),before)
            conn=sqlite3.connect(path)
            conn.execute('DELETE FROM klines WHERE open_time=600000');conn.commit();conn.close()
            with patch.object(source.klines_store,'DB_PATH',path):
                self.assertTrue(range_profile.snapshot('BTCUSDT','5m',0,2700000)['has_gaps'])

    def test_invalid_settings_and_drawing_roundtrip(self):
        for bins,va in [(7,70),(201,70),(48,float('nan'))]:
            with self.assertRaises(ValueError):range_profile.snapshot('BTCUSDT','5m',0,1,bins,va)
        drawing={'type':'volume_profile','anchors':[{'time':1,'offset':0,'price':1},{'time':2,'offset':0,'price':2}], 'profile':{'bins':64,'valueArea':80}}
        normalized=drawing_routes.validate([drawing])[0]
        self.assertEqual(normalized['profile'],drawing['profile'])
        drawing['profile']['bins']=True
        with self.assertRaises(ValueError):drawing_routes.validate([drawing])

    def test_route_rejects_bad_ranges_and_settings(self):
        from Section_11_UI_UX.server import routes
        for query in ['symbol=BTCUSDT&interval=5m&start=10&end=0',
                      'symbol=BTCUSDT&interval=5m&start=0&end=1&bins=999',
                      'symbol=BTCUSDT&interval=invalid&start=0&end=1']:
            self.assertEqual(routes.handle_get('/api/range_volume_profile',query,None)[0],400)

    def test_directional_bins_conserve_volume_without_claiming_aggressor_data(self):
        result=range_profile.calculate([(0,0,8,80,1,7),(1,0,8,40,7,1)],8)
        self.assertEqual(result['total_volume'],120)
        self.assertAlmostEqual(sum(b['up_volume'] for b in result['bins']),80)
        self.assertAlmostEqual(sum(b['down_volume'] for b in result['bins']),40)
        for b in result['bins']:self.assertAlmostEqual(b['up_volume']+b['down_volume'],b['volume'])
        self.assertIn('not aggressor',result['volume_split'])

    def test_native_histogram_split_matches_original_allocation_or_is_unavailable(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'raw.db'
            conn=sqlite3.connect(path)
            conn.execute('CREATE TABLE klines(symbol,interval,open_time,low,high,volume,open,close)')
            conn.executemany('INSERT INTO klines VALUES (?,?,?,?,?,?,?,?)',[
                ('BTCUSDT','5m',0,0,4,40,0,4),('BTCUSDT','5m',300000,1,2,20,2,1)])
            conn.commit();conn.close()
            bins=[{'low':i,'high':i+1,'volume':v} for i,v in enumerate([10,20,20,10])]
            with patch.object(source.klines_store,'DB_PATH',path):
                result=source.split_stored_bins('BTCUSDT','5m',300000,bins,2)
                self.assertEqual([b['up_volume'] for b in result],[10,10,10,10])
                self.assertEqual([b['down_volume'] for b in result],[0,10,10,0])
                bins[0]['volume']=999
                self.assertIsNone(source.split_stored_bins('BTCUSDT','5m',300000,bins,2))
