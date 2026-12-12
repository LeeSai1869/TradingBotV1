"""A delayed feature response must not leave old timeframe timestamps on the axis."""
import asyncio,sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1500,'height':1000})
        await page.route('https://unpkg.com/**',lambda r:r.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0')
        await page.select_option('#interval','1m');await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='1m'")
        # Emulate the loading notification being coalesced while a prior
        # animation frame is rendering: the price preview must stand alone.
        await page.evaluate("()=>{const emit=DataCache.emit.bind(DataCache);DataCache.emit=(op,...args)=>{if(op!=='loading')emit(op,...args);};}")
        release=asyncio.Event()
        async def delay(route):
            if 'interval=15m' in route.request.url:await release.wait()
            await route.continue_()
        await page.route('**/api/bars?**',delay)
        await page.select_option('#interval','15m')
        try:
            await page.wait_for_function("DataCache.loading && DataCache.timeframe==='15m' && DataCache.bars.length===240")
            result=await page.evaluate('''()=>{const bars=DataCache.renderBars.slice(-12),scale=Canvas.chart.timeScale();return {spacing:scale.options().barSpacing,x:bars.map(b=>scale.timeToCoordinate(b.time)),range:scale.getVisibleLogicalRange(),length:DataCache.renderBars.length};}''')
            assert all(abs((b-a)-result['spacing'])<.1 for a,b in zip(result['x'],result['x'][1:])),result
            assert result['range']['to']>=result['length']-1,result
        finally:release.set()
        await page.wait_for_function('!DataCache.loading')
        await browser.close();print('PASS: delayed timeframe preview retains uniform candle spacing and newest-candle viewport.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
