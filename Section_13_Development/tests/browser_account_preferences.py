"""Real HTTP + chart regression across fresh browser storage and user accounts."""
import json
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle


async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        errors=[]
        async def open_account(username,blocked_storage=False):
            context=await browser.new_context(viewport={'width':1800,'height':1100})
            if blocked_storage:await context.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Storage disabled','SecurityError')}})")
            page=await context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
            await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
            await page.goto(base);await sign_in(page,username)
            await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0')
            await settle(page)
            return context,page
        async def change(page,label):
            async with page.expect_response(lambda r:r.url.endswith('/api/chart_preferences') and r.request.method=='POST' and json.loads(r.request.post_data).get('scope')=='chart') as response:
                button=page.get_by_role('button',name=label,exact=True)
                if label=='Show comparison HUD':await button.dispatch_event('click')
                else:await button.click()
            assert (await response.value).status==200
        context,page=await open_account('user')
        await change(page,'Show comparison HUD')
        assert await page.locator('#chart-hud').is_hidden()
        await change(page,'Hide EMA on chart')
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        await context.close()
        # New context has no cookies, localStorage or migration markers.
        context,page=await open_account('user')
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        assert await page.locator('#chart-hud').is_hidden()
        assert await page.get_by_role('button',name='Show EMA on chart',exact=True).count()==1
        await page.evaluate("DataCache.loadInitial('SUIUSDT','1m')");await settle(page)
        assert await page.evaluate('Composer.config.ema.periods.length')>0
        await change(page,'Remove EMA from chart')
        await page.wait_for_function("document.getElementById('chart-save-status').hidden")
        await context.close()
        context,page=await open_account('user')
        assert await page.evaluate('[DataCache.symbol,DataCache.timeframe]')==['SUIUSDT','1m']
        assert await page.evaluate('Composer.config.ema.periods.length')==0
        assert await page.get_by_role('button',name='Show EMA on chart',exact=True).count()==0
        await page.evaluate("DataCache.loadInitial('BTCUSDT','15m')");await settle(page)
        assert await page.get_by_role('button',name='Show EMA on chart',exact=True).count()==1
        other,admin=await open_account('admin')
        assert await admin.evaluate('[DataCache.symbol,DataCache.timeframe]')==['BTCUSDT','15m']
        assert await admin.evaluate('Composer.config.ema.periods.length')>0
        assert await admin.locator('#chart-hud').is_visible()
        blocked,limited=await open_account('user',blocked_storage=True)
        assert await limited.evaluate('Composer.config.ema.periods.length')==0
        assert not errors,errors
        await blocked.close();await other.close();await context.close();await browser.close()
        print('PASS account-backed hide/remove survives fresh browser contexts; users, coins and timeframes stay isolated; last chart restores; blocked browser storage still works',flush=True)


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
