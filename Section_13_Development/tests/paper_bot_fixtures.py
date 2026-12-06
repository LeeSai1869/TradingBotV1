"""Neutral paper-ledger fixtures; importing this module collects no tests."""
from Section_15_Execution_Bot.config import Config
from Section_15_Execution_Bot.quotes import Quote

def config(**kwargs):
    return Config(**dict(dict(name='ena',symbol='ENAUSDT',interval='5m',instance_id='test',initial_capital='100',
        capital_cap='110',stop_loss_pct='10',take_profit_pct='20',fee_bps='0',slippage_bps='0'),**kwargs))


def quote(price='10',now=1000000,symbol='ENAUSDT'):return Quote(symbol,price,price,now)
def feed(side='BUY',stamp=900000,close=999999,epoch='v1'):
    return dict(epoch=epoch,events=[dict(side=side,open_time=stamp,close_time=close)])

