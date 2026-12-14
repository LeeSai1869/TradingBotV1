"""All-chart defaults and visibility survive a fresh native-style browser context."""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        async def open_page():
            context=await browser.new_context(viewport={'width':1600,'height':1000});page=await context.new_page()
            await page.route('https://unpkg.com/**',lambda r:r.fulfill(path=str(library),content_type='application/javascript'))
            await page.goto(base);await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
            return context,page
        context,page=await open_page()
        await page.evaluate('''async()=>{for(const [scope,symbol,timeframe] of [['chart','BTCUSDT','15m'],['coin','SUIUSDT',null]]){
            const r=await fetch('/api/chart_preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope,symbol,timeframe,value:{sessionBreaks:{enabled:false,color:'#ff0000'}}})});if(!r.ok)throw Error('seed failed');}}''')
        await page.reload();await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        await page.get_by_role('button',name='Open settings',exact=True).click()
        dialog=page.get_by_role('dialog',name='Settings',exact=True)
        await dialog.get_by_role('tab',name='Features',exact=True).click()
        await dialog.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await dialog.get_by_label('Daily separator Display',exact=True).check()
        await dialog.get_by_label('Daily separator Separator color',exact=True).fill('#123456')
        await dialog.get_by_label('Save settings for',exact=True).select_option('default')
        await dialog.get_by_role('button',name='Save these settings',exact=True).click();await dialog.wait_for(state='hidden')
        for symbol,tf in [('BTCUSDT','15m'),('SUIUSDT','15m'),('BTCUSDT','1m')]:
            await page.evaluate('([s,t])=>DataCache.loadInitial(s,t)',[symbol,tf]);await page.wait_for_function('!DataCache.loading')
            assert await page.evaluate('Composer.config.sessionBreaks.sessions.daily.color')=='#123456'
            assert await page.evaluate('Composer.config.sessionBreaks.sessions.daily.visible') is True
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'EMA',action:'hide'}}));window.dispatchEvent(new CustomEvent('hud-visibility-change',{detail:false}));")
        await page.wait_for_function("async()=>{const x=await fetch('/api/chart_preferences').then(r=>r.json());const w=x.preferences.find(p=>p.scope==='workspace')?.value;return w?.hiddenFeatures?.includes('EMA')&&w.hudVisible===false;}")
        await context.close()
        context,page=await open_page()
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        assert await page.evaluate('Composer.config.hud.visible') is False
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.daily.color')=='#123456'
        rows=await page.evaluate("fetch('/api/chart_preferences').then(r=>r.json()).then(p=>p.preferences)")
        assert any(r['scope']=='chart' and r['value'].get('sessionBreaks',{}).get('color')=='#ff0000' for r in rows),'Older preferences must be retained'
        await browser.close();print('PASS: all-chart defaults override old chart/coin saves; fresh browser retains hidden EMA, HUD and defaults; old preferences retained.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
