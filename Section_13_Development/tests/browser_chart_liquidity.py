"""Enable existing inferred levels without new market requests, series, or settings resets."""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,db

async def exercise(base,library):
    for tf in ('15m','1m'):
        rows=db.read_last_klines('BTCUSDT',tf,1)
        db.write_features([dict(symbol='BTCUSDT',interval=tf,open_time=row[2],formula_version=3,ema50=row[6],prev_high_liquidity=row[6]+2,prev_low_liquidity=row[6]-2,internal_high_liquidity=row[6]+3,internal_low_liquidity=row[6]-3,external_high_liquidity=row[6]+5,external_low_liquidity=row[6]-5) for row in rows])
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1600,'height':1000});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        await page.route('https://unpkg.com/**',lambda r:r.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        # An older chart-specific save must not defeat the new all-chart choice.
        await page.evaluate('''async()=>{await fetch('/api/chart_preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope:'chart',symbol:'BTCUSDT',timeframe:'1m',value:{outputs:{chart_liquidity_prior_high:{visible:false}}}})});}''')
        requests=[];page.on('request',lambda r:requests.append(r.url))
        await page.get_by_role('button',name='Open settings',exact=True).click()
        dialog=page.get_by_role('dialog',name='Settings',exact=True)
        await dialog.get_by_role('tab',name='Features',exact=True).click()
        await dialog.get_by_role('button',name='Chart liquidity',exact=True).click()
        await dialog.get_by_role('button',name='Select all',exact=True).click()
        await dialog.get_by_label('Save settings for',exact=True).select_option('default')
        await dialog.get_by_role('button',name='Save these settings',exact=True).click();await dialog.wait_for(state='hidden')
        badge=page.get_by_label('Chart-inferred liquidity status',exact=True);await badge.wait_for(state='visible')
        await page.wait_for_function("document.querySelector('.chart-inferred-liquidity-status').textContent.includes('levels in view')")
        assert 'inferred' in await badge.inner_text()
        assert 'Known at' in await badge.get_attribute('title')
        assert not any('/api/bars?' in r or '/api/chart_overlays?' in r or '/api/liquidity' in r for r in requests),requests
        assert await page.evaluate("Object.values(Composer.config.featureStyles).filter(x=>x.visible).length")>0
        await page.screenshot(path='/tmp/chart-liquidity-levels.png')
        for tf in ('1m','15m'):
            await page.select_option('#interval',tf);await page.wait_for_function('(tf)=>!DataCache.loading&&DataCache.timeframe===tf',arg=tf)
            await badge.wait_for(state='visible')
            assert await page.evaluate("Object.entries(Composer.config.featureStyles).filter(([key])=>key.startsWith('chart_liquidity_')).every(([,style])=>style.visible)")
        await page.evaluate('localStorage.clear();sessionStorage.clear()')
        await page.reload();await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        await badge.wait_for(state='visible')
        assert await page.evaluate('Composer.config.featureStyles.chart_liquidity_prior_high.visible') is True
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'Chart liquidity',action:'hide'}}))")
        await badge.wait_for(state='hidden')
        await page.select_option('#interval','1m');await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='1m'")
        await badge.wait_for(state='hidden')
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'Chart liquidity',action:'show'}}))")
        await badge.wait_for(state='visible');assert '1m' in await badge.inner_text()
        assert not errors,errors
        await browser.close();print('PASS: chart liquidity settings, independent feed controls, no extra reads on enable, restart persistence and timeframe-aware hide/show.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
