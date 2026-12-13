"""Hide is a session override across timeframe changes, independent of saved styles."""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1500,'height':1000})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        older=[];page.on('request',lambda request:older.append(request.url) if '/api/bars?' in request.url and 'before=' in request.url else None)
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length>=300 && !DataCache.loading')
        assert not older,older
        assert await page.evaluate('Canvas.chart.timeScale().getVisibleLogicalRange().to>=DataCache.renderBars.length-1')
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'EMA',action:'hide'}}))")
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        await page.select_option('#interval','1h')
        await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='1h'")
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        await page.select_option('#interval','15m')
        await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='15m'")
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function('window.Composer?.mounted && !DataCache.loading')
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'EMA',action:'show'}}))")
        assert await page.evaluate('Composer.config.ema.periods.length')>0
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-visibility-change',{detail:{feature:'ADX',visible:true}}))")
        await page.locator('.indicator-pane-header[data-feature=ADX]').wait_for()
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'ADX',action:'remove'}}))")
        await page.wait_for_function("!document.querySelector('.indicator-pane-header[data-feature=ADX]')")
        await page.select_option('#interval','1m');await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='1m'")
        assert await page.evaluate('Composer.config.featureStyles.adx.visible') is False
        await page.evaluate('sessionStorage.clear()')
        await page.reload();await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        assert await page.evaluate('Composer.config.featureStyles.adx.visible') is False
        assert await page.locator('#feature-legend').evaluate("n=>getComputedStyle(n).scrollbarWidth==='none'")
        assert not errors,errors
        await browser.close()
        print('PASS: hidden EMA survives timeframe changes and page reload; explicit show restores selected periods.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
