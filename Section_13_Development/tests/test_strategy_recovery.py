import json
from pathlib import Path
import tempfile
import unittest
from Section_11_UI_UX.server.strategy_recovery import recover
from Section_8_Decision_Engine import strategy_analyzer as analyzer

ROOT=Path(__file__).resolve().parents[2]
CONFIG=ROOT/'Section_12_Research/reports/DI50_15m_three_candle_reversal/configs/current_thresholds_plus_non_decreasing.json'

class StrategyRecovery(unittest.TestCase):
    def test_saved_archive_config_is_visible_in_existing_workspace_and_idempotent(self):
        from Section_12_Research.cli.strategy_analyzer_workspace import Workspace
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'archive';source=root/'reports/strategy_workspace/configs';source.mkdir(parents=True)
            original=CONFIG.read_bytes();(source/'custom.json').write_bytes(original)
            (source/'broken.json').write_text('{')
            profile=Path(temp)/'profile'
            result=recover(profile,[root])
            self.assertEqual(len(result['imported']),1);self.assertEqual(result['invalid_or_unreadable'],1)
            self.assertEqual((source/'custom.json').read_bytes(),original)
            configurations=Workspace(directory=profile).configurations()
            key=analyzer.digest(analyzer.validate_config(json.loads(original)))
            self.assertTrue(any(row['key']==key for row in configurations))
            saved=profile/'configs'/(key+'.json');before=saved.read_bytes()
            self.assertEqual(recover(profile,[root])['imported'],[])
            self.assertEqual(saved.read_bytes(),before)

    def test_external_symlink_is_not_imported(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'archive';folder=root/'configs';folder.mkdir(parents=True)
            (folder/'external.json').symlink_to(CONFIG)
            self.assertEqual(recover(Path(temp)/'profile',[root])['imported'],[])

if __name__=='__main__':unittest.main()
