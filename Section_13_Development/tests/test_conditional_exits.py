"""IF outcomes select existing standing exits with previous-close causality."""
import copy,unittest
from test_strategy_trailing import source,config,STEP
from Section_8_Decision_Engine import strategy_analyzer as a


def conditional():
    c=config();c['execution']['hard_stop_pct']=None
    c['branches'][1]={'id':'conditional exit','side':'SELL','when':{'if':{'field':'feature.di_plus','op':'gte','value':50},'then':{'exit_action':'TAKE_PROFIT','target_profit_pct':1},'else':{'exit_action':'TRAILING_SELL','trail':{'activation_profit_pct':1,'distance_pct':.5}},'stage':'activate'}}
    return c

class ConditionalExits(unittest.TestCase):
    def test_then_selects_take_profit_at_next_candle(self):
        p=source([(100,100.1,99.9,100),(100,102,99.8,101.8)],plus=[55,20])
        r=a.analyze(p,conditional());t=r['trades'][0]
        self.assertEqual(t['exit_reason'],'TAKE_PROFIT');self.assertAlmostEqual(t['net_pct'],1)
        self.assertIn('THEN',t['sell_branch']);self.assertIn('TAKE_PROFIT',t['sell_branch'])
        self.assertEqual(t['exit_time'],2*STEP)

    def test_else_selects_trailing_and_cannot_see_same_candle_if_change(self):
        p=source([(100,100.1,99.9,100),(100,102,99.8,101.8),(101.8,103,101,102)],plus=[20,55,55])
        c=conditional();c['branches'][1]['when']['then']['target_profit_pct']=10
        r=a.analyze(p,c);t=r['trades'][0]
        self.assertEqual(t['exit_reason'],'TRAILING_STOP')
        self.assertIn('ELSE',t['sell_branch'])
        self.assertAlmostEqual(t['exit'],102*.995)

    def test_unknown_if_does_not_activate_else(self):
        p=source([(100,100.1,99.9,100),(100,105,99.8,104)],plus=[55,55]);p['candles'][0]['features']['di_plus']=None
        t=a.analyze(p,conditional())['trades'][0]
        self.assertEqual(t['status'],'OPEN')

    def test_boolean_outcome_keeps_regular_sell_and_parameters_round_trip(self):
        c=conditional();c['branches'][1]['when']['else']={'result':True}
        p=source([(100,100.1,99.9,100),(100,100.2,99.8,100),(100,100.2,99.8,100)],plus=[20,20,20])
        r=a.analyze(p,c);self.assertEqual(r['config'],c)
        self.assertEqual(r['trades'][0]['sell_branch'],'conditional exit')
        self.assertEqual(r['trades'][0]['exit_time'],2*STEP)

    def test_actions_cannot_be_buy_trigger_guard_or_ambiguous_sibling_selectors(self):
        for kind in ('buy','trigger','guard','siblings','or'):
            c=conditional();node=c['branches'][1]['when']
            if kind=='buy':c['branches'][0]['when']=copy.deepcopy(node)
            elif kind=='trigger':node['stage']='trigger'
            elif kind=='guard':node['if']=copy.deepcopy(node['then'])
            elif kind=='siblings':c['branches'][1]['when']={'all':[copy.deepcopy(node),copy.deepcopy(node)]}
            else:c['branches'][1]['when']={'any':[copy.deepcopy(node),{'result':True}]}
            with self.assertRaises(ValueError,msg=kind):a.validate_config(c)

    def test_additional_and_conditions_gate_the_selected_exit(self):
        c=conditional();c['branches'][1]['when']={'all':[c['branches'][1]['when'],{'field':'feature.di_plus','op':'gt','value':1000}]}
        t=a.analyze(source([(100,100.1,99.9,100),(100,105,99.8,104)],plus=[55,55]),c)['trades'][0]
        self.assertEqual(t['status'],'OPEN')

if __name__=='__main__':unittest.main()
