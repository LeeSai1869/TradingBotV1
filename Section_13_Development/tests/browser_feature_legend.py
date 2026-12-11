"""Feature legend controls real overlays/panes and persists browser preferences."""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle,db

async def exercise(base,library):
    rows=db.read_last_klines('BTCUSDT','15m',100)
    db.write_features([dict(symbol='BTCUSDT',interval='15m',open_time=row[2],ema50=row[6]-.5,wma50=row[6]-.3,rsi=61.) for row in rows])
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1500,'height':1000})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length===2000 && !DataCache._olderPromise')
        await page.evaluate('''async()=>{
            const {migrateStyles}=await import('/controls/settings/feature_styles.js');
            const outputs=migrateStyles();for(const output of Object.values(outputs))output.visible=false;
            for(const key of ['ema7','ema50','wma50','rsi','bull_fvg_zones'])outputs[key].visible=true;
            outputs.rsi.color='#123abc';
            const response=await fetch('/api/chart_preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope:'chart',symbol:'BTCUSDT',timeframe:'15m',value:{outputs,ema:true,markers:true}})});if(!response.ok)throw new Error('Preference fixture save failed');
        }''')
        await page.reload();await sign_in(page,'user')
        try:
            await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length>=2000 && !DataCache._olderPromise')
        except Exception:
            print(await page.evaluate('({mounted:window.Composer?.mounted,bars:window.DataCache?.bars?.length,status:document.getElementById("status")?.textContent})'),errors,flush=True)
            raise
        legend=page.get_by_role('region',name='Chart features',exact=True)
        async def hover_main():
            position=await page.evaluate('()=>{const r=Canvas.chart.panes()[0].getHTMLElement().getBoundingClientRect();return {x:r.left+r.width*.6,y:r.top+r.height*.5}}')
            await page.mouse.move(position['x'],position['y']);await settle(page)
        await page.mouse.move(1,1);await settle(page)
        assert await legend.evaluate('node=>getComputedStyle(node).opacity')=='0'
        await hover_main()
        assert await legend.evaluate('node=>getComputedStyle(node).opacity')=='1'
        assert sorted(await legend.locator('.feature-legend-name').all_text_contents())==['EMA','FVG','WMA']
        settings=page.get_by_role('dialog',name='Settings',exact=True)
        for feature in ['EMA','FVG','WMA']:
            await hover_main()
            await legend.get_by_role('button',name=f'{feature} settings',exact=True).click()
            await settings.get_by_role('navigation',name=f'{feature} options',exact=True).wait_for()
            await settings.get_by_role('button',name='Close settings',exact=True).click()
        await page.get_by_role('group',name='RSI pane controls',exact=True).wait_for()
        pane=page.get_by_role('group',name='RSI pane controls',exact=True)
        await pane.hover()
        await pane.get_by_role('button',name='RSI settings',exact=True).click()
        await settings.get_by_role('navigation',name='RSI options',exact=True).wait_for()
        await settings.get_by_role('button',name='Close settings',exact=True).click()
        await pane.hover();await settle(page)
        assert await legend.evaluate('node=>getComputedStyle(node).opacity')=='0'
        assert await pane.locator('.indicator-values').inner_text()=='RSI 61.00'
        point=await page.evaluate('()=>{const r=Canvas.chart.panes()[1].getHTMLElement().getBoundingClientRect();return {x:r.left+r.width*.6,y:r.top+r.height*.5}}')
        await page.mouse.move(point['x'],point['y']);await settle(page)
        assert await pane.get_by_role('button',name='Hide RSI on chart',exact=True).evaluate('node=>getComputedStyle(node).opacity')=='1'
        await page.mouse.move(1,1);await settle(page)
        assert await pane.get_by_role('button',name='Hide RSI on chart',exact=True).evaluate('node=>getComputedStyle(node).opacity')=='0'
        await pane.hover()
        await pane.get_by_role('button',name='Hide RSI on chart',exact=True).click();await settle(page)
        assert await pane.count()==1
        assert await page.evaluate("(async()=>{const x=await import('/overlays/indicators/index.js');return x.getSeries('rsi').options().visible;})()") is False
        await pane.get_by_role('button',name='Show RSI on chart',exact=True).wait_for()
        await page.get_by_role('button',name='Open settings',exact=True).click()
        await page.locator('.settings-save').click()
        await page.locator('#settings-dialog').wait_for(state='hidden')
        await page.reload();await sign_in(page,'user')
        try:
            await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length>=2000 && !DataCache._olderPromise')
        except Exception:
            print(await page.evaluate('({mounted:window.Composer?.mounted,bars:window.DataCache?.bars?.length,status:document.getElementById("status")?.textContent})'),errors,flush=True)
            raise
        await pane.hover()
        await pane.get_by_role('button',name='Show RSI on chart',exact=True).click();await settle(page)
        await page.get_by_role('group',name='RSI pane controls',exact=True).wait_for()
        assert await page.evaluate("Composer.config.featureStyles.rsi.color")=='#123abc'
        await hover_main()
        await legend.get_by_role('button',name='Hide EMA on chart',exact=True).click();await settle(page)
        assert await page.evaluate("Composer.config.ema.periods.length")==0
        await legend.get_by_role('button',name='Show EMA on chart',exact=True).click();await settle(page)
        assert await page.evaluate("Composer.config.ema.periods")==[7,50]
        await legend.get_by_role('button',name='Remove WMA from chart',exact=True).click();await settle(page)
        assert await legend.locator('[data-feature="WMA"]').count()==0
        assert await page.evaluate("Composer.config.featureStyles.wma50.visible") is False
        await legend.get_by_role('button',name='FVG feature settings',exact=True).click()
        settings=page.get_by_role('dialog',name='Settings',exact=True)
        await settings.get_by_role('button',name='WMA',exact=True).click()
        await settings.get_by_label('WMA 50',exact=True).check()
        await settings.get_by_role('button',name='Apply',exact=True).click();await settle(page)
        await legend.get_by_role('button',name='Hide WMA on chart',exact=True).wait_for()
        layout=await legend.evaluate('node=>({left:parseFloat(getComputedStyle(node).left),gap:getComputedStyle(node).gap,rows:[...node.children].map(row=>({height:row.getBoundingClientRect().height,background:getComputedStyle(row).backgroundColor}))})')
        assert layout['left']==12 and layout['gap']=='0px',layout
        assert all(row['height']<=20 and row['background']=='rgba(0, 0, 0, 0)' for row in layout['rows']),layout
        await page.wait_for_function('''()=>{const legend=document.getElementById('feature-legend'),hud=document.querySelector('.chart-hud');return !hud||hud.hidden||hud.dataset.position!=='top-left'||hud.getBoundingClientRect().top>=legend.getBoundingClientRect().bottom;}''')
        await page.screenshot(path='/tmp/tradingbot-feature-legend-desktop.png')
        await page.set_viewport_size({'width':420,'height':850});await settle(page)
        bounds=await legend.bounding_box();assert bounds and bounds['x']>=0 and bounds['x']+bounds['width']<=420
        await hover_main()
        await legend.get_by_role('button',name='Hide FVG on chart',exact=True).click();await settle(page)
        assert await page.evaluate("Composer.config.featureStyles.bull_fvg_zones.visible") is False
        await page.screenshot(path='/tmp/tradingbot-feature-legend.png')
        await page.mouse.move(1,1)
        await legend.get_by_role('button',name='EMA feature settings',exact=True).focus()
        await page.keyboard.press('Tab');await settle(page)
        assert await legend.evaluate('node=>getComputedStyle(node).opacity')=='1'
        await pane.hover()
        await pane.get_by_role('button',name='Close RSI',exact=True).click();await settle(page)
        assert await pane.count()==0
        assert await legend.locator('[data-feature="RSI"]').count()==0
        assert not errors,errors
        touch=await browser.new_page(viewport={'width':420,'height':850},is_mobile=True,has_touch=True)
        await touch.add_init_script("localStorage.setItem('tradingbot.chart-settings.v2:'+JSON.stringify(['admin','BTCUSDT','15m']),JSON.stringify({outputs:{rsi:{visible:true}}}))")
        await touch.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await touch.goto(base);await sign_in(touch,'admin')
        await touch.wait_for_function('window.Composer?.mounted && DataCache.bars.length>=2000 && !DataCache._olderPromise')
        assert await touch.evaluate("matchMedia('(hover:none)').matches")
        assert await touch.locator('#feature-legend').evaluate('node=>getComputedStyle(node).opacity')=='1'
        assert await touch.get_by_role('button',name='Hide RSI on chart',exact=True).evaluate('node=>getComputedStyle(node).opacity')=='1'
        await browser.close()
        print('PASS: per-pane hover and values, hide/show/remove, persistence, keyboard and touch access',flush=True)

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
