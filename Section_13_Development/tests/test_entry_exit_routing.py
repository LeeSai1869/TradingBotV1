"""Exit rules bind to the BUY rule which actually opened the position."""
import copy
import unittest
from Section_8_Decision_Engine import strategy_analyzer as a
from test_strategy_analyzer import source,config,predicate


def routed():
    c=config();c['execution']['hard_stop_pct']=None
    c['branches']=[
        dict(id='entry-A',side='BUY',when={'all':[predicate('feature.buy',1),dict(field='price.close',op='gte',value=100)]}),
        dict(id='entry-B',side='BUY',when={'all':[predicate('feature.buy',1),dict(field='price.close',op='lt',value=100)]}),
        dict(id='exit-B',side='SELL',entry_branches=['entry-B'],when=predicate('feature.sell',1)),
        dict(id='exit-A',side='SELL',entry_branches=['entry-A'],when=predicate('feature.sell',1))]
    return c


class EntryExitRouting(unittest.TestCase):
    def test_market_exit_uses_accepted_entry_not_first_matching_sell(self):
        result=a.analyze(source(),routed())
        self.assertEqual([(t['buy_branch'],t['sell_branch']) for t in result['trades']], [('entry-A','exit-A'),('entry-B','exit-B')])
        self.assertGreater(result['branch_diagnostics']['exit-B']['entry_branch_suppressed'],0)

    def test_take_profit_cannot_exit_another_entrys_position(self):
        c=routed();c['branches'][2].update(action='TAKE_PROFIT',target_profit_pct=.1,when=dict(field='price.close',op='available'))
        result=a.analyze(source(),c)
        self.assertEqual(result['trades'][0]['sell_branch'],'exit-A')
        self.assertEqual(result['trades'][1]['sell_branch'],'exit-B')

    def test_trailing_rule_cannot_arm_for_another_entry(self):
        c=routed();c['branches'][2].update(action='TRAILING_SELL',trail=dict(activation_profit_pct=0,distance_pct=.1),when=dict(field='price.close',op='available'))
        result=a.analyze(source(),c)
        self.assertEqual(result['trades'][0]['sell_branch'],'exit-A')
        self.assertNotEqual(result['trades'][0].get('trail_branch'),'exit-B')

    def test_global_hard_stop_remains_active_when_exit_origin_does_not_match(self):
        c=routed();c['execution']['hard_stop_pct']=1
        result=a.analyze(source(),c)
        self.assertEqual(result['trades'][0]['sell_branch'],'RISK_STOP')

    def test_tied_buy_rules_route_by_the_accepted_primary_rule(self):
        c=routed();c['branches'][1]['when']=copy.deepcopy(c['branches'][0]['when'])
        result=a.analyze(source(),c)
        self.assertEqual(result['trades'][0]['buy_branch'],'entry-A')
        self.assertEqual(result['trades'][0]['sell_branch'],'exit-A')

    def test_invalid_missing_duplicate_or_buy_side_references_rejected(self):
        for selected in ([],['missing'],['entry-A','entry-A'],'entry-A'):
            c=routed();c['branches'][2]['entry_branches']=selected
            with self.assertRaisesRegex(ValueError,'entry_branches'):a.validate_config(c)
        c=routed();c['branches'][0]['entry_branches']=['entry-B']
        with self.assertRaisesRegex(ValueError,'entry_branches'):a.validate_config(c)

if __name__=='__main__':unittest.main()
