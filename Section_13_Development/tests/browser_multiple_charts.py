"""Two chart documents share a server but retain independent navigation state."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run, sign_in, settle, db


async def exercise(base, library):
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path='/usr/bin/chromium',
            headless=True, args=['--no-sandbox'])
        context = await browser.new_context(viewport=dict(width=1400,height=900))
        await context.route('https://unpkg.com/**', lambda route: route.fulfill(
            path=str(library),content_type='application/javascript'))
        pages = [await context.new_page(), await context.new_page()]
        errors=[]
        before=db.count_klines('BTCUSDT','15m')
        for page in pages:
            page.on('pageerror',lambda error: errors.append(str(error)))
            await page.goto(base)
            await sign_in(page,'user')
            await page.wait_for_function('window.DataCache?.bars.length>=2000&&!DataCache.loading&&!DataCache._olderPromise')
            await settle(page)
        await pages[0].select_option('#interval','1m')
        await pages[0].wait_for_function('DataCache.timeframe==="1m"&&!DataCache.loading&&DataCache.bars.length>=2000&&!DataCache._olderPromise')
        await settle(pages[0])
        assert await pages[1].evaluate('DataCache.timeframe')=='15m'
        original=await pages[1].evaluate('Canvas.chart.timeScale().getVisibleLogicalRange()')
        await pages[0].evaluate('Canvas.chart.timeScale().setVisibleLogicalRange({from:100,to:200})')
        await settle(pages[0])
        assert await pages[1].evaluate('Canvas.chart.timeScale().getVisibleLogicalRange()')==original
        await pages[0].close()
        await pages[1].evaluate('DataCache.refreshStored()')
        assert await pages[1].evaluate('DataCache.timeframe')=='15m'
        assert db.count_klines('BTCUSDT','15m')==before
        assert not errors,errors
        await browser.close()
        print('PASS: independent chart timeframes/viewports; second chart survives first closing; shared stored data unchanged')


if __name__=='__main__':
    run(Path(sys.argv[1]).resolve(),scenario=exercise)
