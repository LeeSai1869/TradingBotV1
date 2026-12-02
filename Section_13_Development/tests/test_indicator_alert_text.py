import unittest
from Section_11_UI_UX.server import alerts,notification_payload as payload


class IndicatorText(unittest.TestCase):
    def spec(self,**changes):
        return dict(symbol='BTCUSDT',interval='15m',field='features.di_minus',operator='crosses_below',target_field=None)|changes

    def test_cross_and_state_wording_and_comparison_operand(self):
        self.assertEqual(alerts.condition_message(self.spec(),23.8,25),
            'BTCUSDT 15m: DI− crossed below 25.00. Current DI−: 23.80.')
        self.assertEqual(alerts.condition_message(self.spec(operator='below',target_field='features.di_plus'),23.8,25),
            'BTCUSDT 15m: DI− is below DI+ (25.00). Current DI−: 23.80.')
        for operator,wording in [('above','is above'),('at_or_above','is at or above'),
            ('at_or_below','is at or below'),('equals','equals'),('crosses_above','crossed above')]:
            self.assertIn(wording,alerts.condition_message(self.spec(operator=operator),25,20))
        self.assertIn('Live DI−',alerts.condition_message(self.spec(),23.8,25,live=True))

    def test_custom_web_push_has_sentence_not_signal_evidence(self):
        event=dict(seq=1,symbol='BTCUSDT',interval='15m',name='DI alert',bar_time=1000,created=2000,
            field='features.di_minus',message=alerts.condition_message(self.spec(),23.8,25),details={'side':None,'price':100})
        result=payload.push_payload(event)
        self.assertEqual(result['body'],event['message'])
        self.assertNotIn('Confidence',result['body'])
        self.assertEqual(result['data']['event']['message'],event['message'])
        self.assertEqual(result['data']['event']['field'],'features.di_minus')
        self.assertFalse(payload.is_signal(dict(event,name='BUY')))
        self.assertTrue(payload.is_signal(dict(event,field='decision.buy')))

    def test_buy_sell_still_show_signal_context(self):
        event=dict(seq=2,symbol='BTCUSDT',interval='15m',name='BUY',bar_time=1000,created=2000,
            field='decision.buy',details=dict(side='BUY',price=100,confidence=80,upper={'high':110},lower={'low':90}))
        self.assertIn('Confidence 80/100',payload.push_payload(event)['body'])
