"""Stored indicators must not wait behind optional cross-frame overlays."""
from unittest import TestCase,main
from unittest.mock import patch
from Section_11_UI_UX.server import routes

class ProgressiveChart(TestCase):
    def test_core_packet_does_not_read_optional_frames(self):
        packet={'bars':[],'next_before':None}
        with patch.object(routes.db,'read_state_page',return_value=packet) as read, \
             patch.object(routes.db,'read_feature_progress',return_value={}), \
             patch.object(routes,'_fvg_frame',side_effect=AssertionError('must not delay stored features')), \
             patch.object(routes.db,'read_sr_snapshot',side_effect=AssertionError('must not delay stored features')), \
             patch.object(routes.data_policy,'enabled',return_value=True):
            status,value=routes.handle_get('/api/bars','symbol=BTCUSDT&interval=5m&defer_overlays=1&fvg_current=1&sr_zones=1',None)
        self.assertEqual(status,200);read.assert_called_once()
        self.assertNotIn('fvg_frames',value);self.assertNotIn('sr_snapshot',value)
        self.assertGreaterEqual(value['timings']['total_ms'],value['timings']['core_ms'])

    def test_overlay_request_does_not_reread_or_recalculate_main_features(self):
        with patch.object(routes.db,'read_state_page',side_effect=AssertionError('no repeated main feature read')), \
             patch.object(routes.db,'read_chart_prices',return_value=[]) as read, \
             patch.object(routes,'_fvg_frame',return_value={'active':[]}) as frame, \
             patch.object(routes.data_policy,'enabled',return_value=True):
            status,value=routes.handle_get('/api/chart_overlays','symbol=BTCUSDT&interval=5m&fvg_current=1',None)
        self.assertEqual(status,200);read.assert_called_once_with('BTCUSDT','5m',1)
        frame.assert_called_once();self.assertIn('current',value['fvg_frames'])
        self.assertNotIn('feature_progress',value)

if __name__=='__main__':main()
