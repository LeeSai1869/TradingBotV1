"""Public snapshot keeps the Mac price-change contract and stays read-only."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from Section_11_UI_UX.server import price_change
from Section_1_Global_Core.memory_storage.Storage import klines_store

class MarketChangesGateway(unittest.TestCase):
    def test_ui_gateway_retains_committed_prices_reference_and_missing_states(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'raw.db'
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('CREATE TABLE klines(symbol,interval,open_time,close_time,close,PRIMARY KEY(symbol,interval,open_time))')
                conn.executemany('INSERT INTO klines VALUES (?,?,?,?,?)',[
                    ('ALGOUSDT','1h',0,3599999,100),('ALGOUSDT','1h',3600000,7199999,110),
                    ('ALGOUSDT','1h',7200000,10799999,200)])
                conn.commit()
            before=path.read_bytes()
            with patch.object(klines_store,'DB_PATH',path):
                result=price_change.snapshot(['ALGOUSDT','UNKNOWN'],'1h',now=7200000)
                self.assertAlmostEqual(result['rows'][0]['change_pct'],10)
                self.assertEqual(result['rows'][0]['as_of'],7199999)
                self.assertEqual(result['rows'][0]['reference_at'],3599999)
                self.assertFalse(result['rows'][0]['stale'])
                self.assertIsNone(result['rows'][1]['change_pct'])
                self.assertIsNone(price_change.snapshot(['ALGOUSDT'],'24h',now=7200000)['rows'][0]['change_pct'])
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(set(price_change.PERIODS),{'1h','4h','24h','7d'})
