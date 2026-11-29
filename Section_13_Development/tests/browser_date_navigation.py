"""Real stored API/chart: UTC date and range jumps preserve scope and settings."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport=dict(width=1600,height=1000));errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('DataCache.bars.length>=2000&&!DataCache._olderPromise')
        await page.evaluate('''() => {for(const text of ['TRADING BOT','Trading Analysis']){const b=document.createElement('button');b.textContent=text;b.dataset.testLabel=text;document.querySelector('#toolbar').append(b);}}''')
        await page.wait_for_function('document.querySelector("[data-test-label]").textContent==="Bot"')
        assert await page.locator('[data-test-label="Trading Analysis"]').inner_text()=='Analysis'
        point=await page.evaluate('DataCache.bars.at(-500).open_time')
        iso=lambda t:__import__('datetime').datetime.fromtimestamp(t/1000,__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M')
        await page.get_by_role('button',name='Go to date',exact=True).click()
        await page.get_by_label('Date / From (UTC)',exact=True).fill(iso(point+300000))
        await page.locator('#chart-date-dialog').get_by_role('button',name='Go',exact=True).click()
        await page.wait_for_function('document.querySelector("#chart-date-status").textContent.includes("candles displayed")')
        await settle(page)
        assert await page.evaluate('DataCache.atLiveEdge') is False
        assert await page.evaluate('DataCache.symbol')=='BTCUSDT'
        assert await page.evaluate('DataCache.timeframe')=='15m'
        # Load a range spanning multiple stored pages and verify visible timestamps.
        start=point-2500*900000;end=point-100*900000
        await page.get_by_label('Navigate to',exact=True).select_option('range')
        await page.get_by_label('Date / From (UTC)',exact=True).fill(iso(start))
        await page.get_by_label('Until (UTC, exclusive)',exact=True).fill(iso(end))
        await page.locator('#chart-date-dialog').get_by_role('button',name='Go',exact=True).click()
        await page.wait_for_function('document.querySelector("#chart-date-status").textContent.includes("2400 candles displayed")')
        await settle(page)
        visible=await page.evaluate('''() => {const r=Canvas.chart.timeScale().getVisibleLogicalRange();return DataCache.renderBars.filter((b,i)=>i>=r.from&&i<=r.to).map(b=>b.open_time);}''')
        assert visible[0]==start and visible[-1]==end-900000,(visible[:1],visible[-1:])
        await page.get_by_label('Until (UTC, exclusive)',exact=True).fill(iso(start-900000))
        await page.locator('#chart-date-dialog').get_by_role('button',name='Go',exact=True).click()
        await page.wait_for_function('document.querySelector("#chart-date-status").textContent.includes("Until must be after")')
        await page.set_viewport_size(dict(width=390,height=844))
        await page.wait_for_function('document.querySelector("#chart-date-dialog").getBoundingClientRect().width<=innerWidth')
        await page.locator('#chart-date-dialog').get_by_role('button',name='Close',exact=True).click()
        await page.set_viewport_size(dict(width=1600,height=1000))
        await page.get_by_role('button',name='Go to latest candle',exact=True).click()
        await page.wait_for_function('!DataCache.loading&&DataCache.alertReference===null&&DataCache.atLiveEdge')
        assert await page.evaluate('DataCache.latestBar.open_time')==1781654400000-900000
        await page.get_by_role('button',name='Go to date',exact=True).click()
        assert not errors,errors
        await page.screenshot(path='/tmp/chart-date-navigation.png',full_page=True)
        print('PASS UTC point and multi-page range navigation, visible boundaries, scope, date validation, dynamic compact labels')
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
