"""Mark conditions, retain a setup, activate later, and inspect recorded evidence."""
from pathlib import Path
import gzip,json,tempfile,threading
from playwright.sync_api import sync_playwright,expect
from Section_12_Research.cli.strategy_analyzer_workspace import Workspace,make_server
from test_strategy_analyzer import source,config

def main():
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder);data=source()
        for i,row in enumerate(data['candles']):row['features'].update(buy=int(i==0),rsi=(10,20,45)[i] if i<3 else 50)
        path=root/'input.json.gz';path.write_bytes(gzip.compress(json.dumps(data).encode()))
        workspace=Workspace(root/'workspace',path)
        paths=workspace.report_paths;workspace.report_paths=lambda:{k:v for k,v in paths().items() if k!='published'}
        c=config();c['branches'][0]['when']={'all':[dict(field='feature.buy',op='eq',value=1),dict(field='feature.rsi',op='gte',value=40)]}
        saved=workspace.save_config({'config':c});server=make_server(workspace,0);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                try:
                    page=browser.new_page(viewport=dict(width=1450,height=1100));errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(f'http://127.0.0.1:{server.server_port}/');expect(page.locator('#run-strategy')).to_be_enabled()
                    expect(page.locator('#replay-period')).to_have_value('full')
                    expect(page.locator('#replay-since')).to_have_value('')
                    page.locator('#replay-period').select_option('6')
                    expected_end=__import__('datetime').datetime.fromtimestamp((data['candles'][-1]['close_time']//60000+1)*60,__import__('datetime').timezone.utc)
                    expect(page.locator('#replay-until')).to_have_value(expected_end.strftime('%Y-%m-%dT%H:%M'))
                    assert page.locator('#replay-since').input_value()<page.locator('#replay-until').input_value()
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    expect(page.locator('#replay-period')).to_have_value('6')
                    page.locator('#replay-period').select_option('custom')
                    expect(page.locator('#replay-since')).to_be_editable()
                    page.locator('#replay-period').select_option('48')
                    assert int(page.locator('#replay-since').input_value()[:4])==expected_end.year-4
                    page.locator('#replay-period').select_option('full')
                    expect(page.locator('#replay-until')).to_have_value('')
                    labels=page.evaluate("() => Object.fromEntries(['feature.di_spread','di.abs_spread','feature.wick_ratio','feature.lower_wick_ratio'].map(k=>[k,StrategyReport.fieldLabel(k)]))")
                    assert labels['feature.di_spread']!=labels['di.abs_spread']
                    assert 'stored' in labels['feature.di_spread']
                    assert labels['feature.lower_wick_ratio']=='Lower wick / candle range'
                    assert labels['feature.wick_ratio']=='Upper wick / candle range'
                    page.locator('#preset-options summary').click();page.locator('#strategy-preset').select_option(saved['key']);page.locator('#load-preset').click()
                    buy=page.locator('#branches-editor .branch').first
                    expect(buy.get_by_label('BUY execution timing',exact=True)).to_have_value('next_open')
                    expect(page.get_by_label('SELL execution timing',exact=True)).to_have_value('next_open')
                    page.locator('#hard-stop-mode').select_option('off')
                    expect(page.locator('#risk-scope')).to_contain_text('hard stop: OFF')
                    buy.get_by_label('Condition role',exact=True).first.select_option('trigger')
                    expect(buy.locator('.rule-preview')).to_contain_text('remember setup')
                    expect(buy.get_by_label('Activation timing',exact=True)).to_have_value('same_or_later')
                    buy.get_by_label('Condition role',exact=True).nth(1).select_option('trigger')
                    page.locator('#save-config').click();expect(page.locator('#workspace-error')).to_contain_text('add at least one Activate')
                    buy.get_by_label('Condition role',exact=True).nth(1).select_option('activate')
                    page.locator('#save-config').click();expect(page.locator('#run-status')).to_contain_text('Strategy saved')
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    expect(page.locator('#hard-stop-mode')).to_have_value('off')
                    buy=page.locator('#branches-editor .branch').first
                    expect(buy.get_by_label('Condition role',exact=True).first).to_have_value('trigger')
                    expect(buy.get_by_label('Condition role',exact=True).nth(1)).to_have_value('activate')
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    expect(page.locator('#display-zone')).to_have_value('UTC')
                    expect(page.locator('#setup-section')).to_be_visible()
                    expect(page.locator('#setups')).to_contain_text('Trigger remembered');expect(page.locator('#setups')).to_contain_text('Activated')
                    expect(page.locator('#setups tr')).to_have_count(3)
                    expect(page.locator('#waiting-candles tr')).to_have_count(3)
                    page.get_by_role('button',name='Inspect waiting candle',exact=True).first.click()
                    expect(page.locator('#waiting-detail')).to_contain_text('FAIL')
                    expect(page.locator('#waiting-detail')).to_contain_text('40.0000')
                    with page.expect_download() as download:
                        page.locator('#waiting-download').click()
                    evidence=json.loads(Path(download.value.path()).read_text())
                    assert len(evidence['waiting_evaluations'])==2
                    page.get_by_role('button',name='Inspect',exact=True).first.click()
                    expect(page.locator('#detail')).to_contain_text('BUY Trigger remembered')
                    reports=[json.load(gzip.open(path,'rt')) for path in (root/'workspace/runs').glob('*/strategy_analysis.json.gz')]
                    self_report=reports[0];signal=self_report['signals'][0]
                    assert self_report['config']['execution']['hard_stop_pct'] is None
                    assert self_report['contract']['risk_budget_pct'] is None
                    assert self_report['config']['branches'][0]['execution_timing']=='next_open'
                    assert self_report['config']['branches'][1]['execution_timing']=='next_open'
                    assert self_report['trades'][0]['entry_time']==data['candles'][3]['open_time']
                    assert signal['candle_open_time']==data['candles'][2]['open_time'],signal
                    assert signal['trigger_known_time']==data['candles'][0]['close_time']+1,signal
                    assert signal['trigger_inputs']['feature.buy@lag0']['value']==1
                    assert signal['inputs']['feature.buy@lag0']['value']==0
                    buy=page.locator('#branches-editor .branch').first
                    buy.get_by_label('Activation timing',exact=True).select_option('same_only')
                    page.locator('#save-config').click();expect(page.locator('#run-status')).to_contain_text('Strategy saved')
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    expect(page.locator('#branches-editor .branch').first.get_by_label('Activation timing',exact=True)).to_have_value('same_only')
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    latest=max((root/'workspace/runs').glob('*/strategy_analysis.json.gz'),key=lambda p:p.stat().st_mtime)
                    instant=json.load(gzip.open(latest,'rt'));assert not instant['signals']
                    condition_config=config();condition_config['id']='Conditional fixture'
                    condition_config['branches'][0]['when']={'all':[{'if':dict(field='feature.buy',op='eq',value=1),'then':dict(field='feature.rsi',op='gt',other_field='feature.rsi',other_lag=1),'else':dict(field='price.close',op='available'),'stage':'activate'}]}
                    conditional=workspace.save_config({'config':condition_config})
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    page.locator('#preset-options summary').click();page.locator('#strategy-preset').select_option(conditional['key']);page.locator('#load-preset').click()
                    expect(page.get_by_label('IF group role',exact=True)).to_have_value('activate')
                    page.locator('#branches-editor .branch').first.get_by_role('button',name='+ IF / THEN / ELSE',exact=True).first.click()
                    expect(page.get_by_label('ELSE outcome',exact=True).nth(1)).to_have_value('fail')
                    page.get_by_role('button',name='Remove IF group',exact=True).nth(1).click()
                    expect(page.get_by_label('Input candle (candles ago)',exact=True).first).to_have_value('0')
                    expect(page.get_by_label('Comparison candle (candles ago)',exact=True)).to_have_value('1')
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    latest=max((root/'workspace/runs').glob('*/strategy_analysis.json.gz'),key=lambda p:p.stat().st_mtime)
                    conditional_report=json.load(gzip.open(latest,'rt'));assert conditional_report['signals'][0]['candle_open_time']==data['candles'][1]['open_time']
                    page.get_by_label('ELSE outcome',exact=True).select_option('pass')
                    page.get_by_label('THEN outcome',exact=True).select_option('pass')
                    expect(page.get_by_role('alert').filter(has_text='Both THEN and ELSE permit activation')).to_be_visible()
                    page.get_by_label('ELSE outcome',exact=True).select_option('fail')
                    page.get_by_label('THEN outcome',exact=True).select_option('pass')
                    page.get_by_label('THEN outcome',exact=True).select_option('conditions')
                    expect(page.get_by_label('Comparison candle (candles ago)',exact=True)).to_have_value('1')
                    page.get_by_label('THEN outcome',exact=True).select_option('pass')
                    page.get_by_label('ELSE outcome',exact=True).select_option('fail')
                    expect(page.get_by_label('Comparison candle (candles ago)',exact=True)).to_have_count(0)
                    page.locator('#save-config').click();expect(page.locator('#run-status')).to_contain_text('Strategy saved')
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    expect(page.get_by_label('THEN outcome',exact=True)).to_have_value('pass')
                    expect(page.get_by_label('ELSE outcome',exact=True)).to_have_value('fail')
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    latest=max((root/'workspace/runs').glob('*/strategy_analysis.json.gz'),key=lambda p:p.stat().st_mtime)
                    direct=json.load(gzip.open(latest,'rt'))
                    assert direct['signals'][0]['candle_open_time']==data['candles'][0]['open_time']
                    assert direct['config']['branches'][0]['when']['all'][0]['then']=={'result':True}
                    sell=page.locator('#branches-editor .branch').nth(1)
                    sell.get_by_label('Sell action',exact=True).select_option('TAKE_PROFIT')
                    expect(sell.get_by_label('Take profit activation',exact=True)).to_have_value('position')
                    expect(sell.locator('.predicate')).to_have_count(0)
                    expect(sell.locator('.rule-preview')).to_contain_text('No indicator condition is required')
                    sell.get_by_label('Take profit activation',exact=True).select_option('conditions')
                    expect(sell.locator('.predicate')).to_have_count(1)
                    sell.get_by_label('Take profit activation',exact=True).select_option('position')
                    page.locator('#save-config').click();expect(page.locator('#run-status')).to_contain_text('Strategy saved')
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    sell=page.locator('#branches-editor .branch').nth(1)
                    expect(sell.get_by_label('Take profit activation',exact=True)).to_have_value('position')
                    expect(sell.locator('.predicate')).to_have_count(0)
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    latest=max((root/'workspace/runs').glob('*/strategy_analysis.json.gz'),key=lambda p:p.stat().st_mtime)
                    take_profit=json.load(gzip.open(latest,'rt'))
                    assert take_profit['config']['branches'][1]['when']==dict(field='price.close',op='available')
                    assert take_profit['config']['branches'][1]['action']=='TAKE_PROFIT'
                    # Configure exits inside a SELL IF, without a parent TP/trail mode.
                    from test_conditional_exits import conditional as exit_config
                    exit_saved=workspace.save_config({'config':exit_config()})
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    page.locator('#preset-options summary').click();page.locator('#strategy-preset').select_option(exit_saved['key']);page.locator('#load-preset').click()
                    sell=page.locator('#branches-editor .branch').nth(1)
                    sell.locator('summary',has_text='Edit conditions').click()
                    expect(sell.get_by_label('THEN outcome',exact=True)).to_have_value('take_profit')
                    expect(sell.get_by_label('ELSE outcome',exact=True)).to_have_value('trailing')
                    sell.get_by_label('THEN Take profit at net (%)',exact=True).fill('2')
                    sell.get_by_label('THEN Take profit at net (%)',exact=True).dispatch_event('change')
                    sell.get_by_label('ELSE Trailing distance (%)',exact=True).fill('0.75')
                    sell.get_by_label('ELSE Trailing distance (%)',exact=True).dispatch_event('change')
                    page.locator('#save-config').click();expect(page.locator('#run-status')).to_contain_text('Strategy saved')
                    page.reload();expect(page.locator('#run-strategy')).to_be_enabled()
                    sell=page.locator('#branches-editor .branch').nth(1)
                    expect(sell.get_by_label('THEN Take profit at net (%)',exact=True)).to_have_value('2')
                    expect(sell.get_by_label('ELSE Trailing distance (%)',exact=True)).to_have_value('0.75')
                    page.locator('#run-strategy').click();expect(page.locator('#run-status')).to_contain_text('Complete',timeout=20000)
                    latest=max((root/'workspace/runs').glob('*/strategy_analysis.json.gz'),key=lambda p:p.stat().st_mtime)
                    conditional_exit_report=json.load(gzip.open(latest,'rt'))
                    assert any(b.get('action')=='TAKE_PROFIT' and b['target_profit_pct']==2 for b in conditional_exit_report['execution_branches'])
                    assert any(b.get('action')=='TRAILING_SELL' and b['trail']['distance_pct']==.75 for b in conditional_exit_report['execution_branches'])
                    page.screenshot(path='/tmp/strategy-trigger-activate-report.png',full_page=True)
                    page.set_viewport_size(dict(width=390,height=844));page.wait_for_function('document.body.scrollWidth<=innerWidth')
                    # Legacy all-unknown reports must not imply a zero-return backtest.
                    from copy import deepcopy
                    blocked=deepcopy(self_report);blocked.pop('test_status',None)
                    blocked['signals']=[];blocked['trades']=[]
                    for stats in blocked['branch_diagnostics'].values():
                        if stats['side']=='BUY':stats['unknown']=stats['evaluated']
                    page.evaluate('(report)=>StrategyReport.mount(document.querySelector("#report-area"),report)',blocked)
                    expect(page.locator('#report-verdict')).to_contain_text('Test blocked by unavailable inputs')
                    cards=page.locator('#summary .card').filter(has_text='Closed-trade return')
                    expect(cards.locator('strong')).to_have_text('unavailable')
                    expect(page.locator('#equity-chart svg')).to_have_count(0)
                    assert not errors,errors
                    print('PASS per-condition roles, validation, persisted draft, remembered trigger, later activation, original evidence and mobile report')
                finally:browser.close()
        finally:server.shutdown();server.server_close();thread.join(timeout=3)

if __name__=='__main__':main()
