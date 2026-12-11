"""Chart-scoped styles restore across symbol/timeframe switches and reloads."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1800,'height':1200});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && DataCache.bars.length===2000 && !DataCache.loading');await settle(page)
        async def chart(symbol,frame):
            await page.evaluate('([symbol,frame])=>DataCache.loadInitial(symbol,frame)',[symbol,frame]);await settle(page)
        async def save():
            await page.locator('.settings-save').click()
            await page.locator('#settings-dialog').wait_for(state='hidden')
        async def settings():
            await page.get_by_role('button',name='Open settings',exact=True).click()
            await page.get_by_role('tab',name='Features',exact=True).click()
        await settings()
        await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        assert await page.locator('.settings-style-table input[type=checkbox]').count()==5
        assert await page.locator('.settings-sidebar').get_by_role('button',name='London session',exact=True).count()==0
        await page.get_by_label('London session Display',exact=True).check()
        await page.get_by_label('London session Separator color',exact=True).fill('#123456')
        await page.get_by_label('London session Separator width',exact=True).select_option('3')
        await page.get_by_label('London session Separator line style',exact=True).select_option('dashed')
        await save();await settle(page)
        await page.wait_for_function("document.querySelector('#session-break-lines line[data-session=london]')")
        legend=page.locator('.feature-legend-row').filter(has=page.get_by_role('button',name='Sessions & Daily Separator feature settings',exact=True))
        await legend.get_by_role('button',name='Hide Sessions & Daily Separator on chart',exact=True).click();await settle(page)
        assert await page.locator('#session-break-lines line[data-session=london]').count()==0
        await legend.get_by_role('button',name='Show Sessions & Daily Separator on chart',exact=True).click();await settle(page)
        await legend.get_by_role('button',name='Sessions & Daily Separator settings',exact=True).click()
        assert await page.get_by_label('London session Separator color',exact=True).input_value()=='#123456'
        await page.get_by_role('button',name='Cancel',exact=True).click()
        line=page.locator('#session-break-lines line[data-session=london]').first
        assert await line.get_attribute('stroke')=='#123456'
        assert await line.get_attribute('stroke-dasharray')=='6 4'
        assert await line.get_attribute('stroke-width')=='3'
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-visibility-change',{detail:{feature:'RSI',visible:false}}))")
        assert await page.evaluate('Composer.config.featureStyles.rsi.visible') is False
        await settings();await save()
        await chart('SUIUSDT','15m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.visible') is False
        await settings();await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await page.get_by_label('Tokyo session Display',exact=True).check();await save()
        await chart('BTCUSDT','1m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.visible') is False
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is False
        await chart('BTCUSDT','15m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.visible') is True
        assert await page.evaluate('Composer.config.featureStyles.rsi.visible') is False
        await settings();await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await page.get_by_label('London session Display',exact=True).uncheck()
        await save();await settle(page)
        assert await page.locator('#session-break-lines line[data-session=london]').count()==0
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.color')=='#123456'
        await settings();await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await page.get_by_label('London session Display',exact=True).check()
        await save()
        await chart('SUIUSDT','15m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is True
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0')
        await chart('BTCUSDT','15m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.color')=='#123456'
        # Explicit coin save applies to another timeframe; exact save remains stronger.
        await chart('SUIUSDT','15m');await settings()
        await page.get_by_label('Save settings for',exact=True).select_option('coin')
        await save()
        await chart('SUIUSDT','1m');assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is True
        # Apply alone does not save a new chart override.
        await settings();await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await page.get_by_label('Tokyo session Display',exact=True).uncheck()
        await page.locator('.settings-apply').click()
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is False
        await chart('BTCUSDT','15m');await chart('SUIUSDT','1m')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is True
        await settings();await page.get_by_label('Save settings for',exact=True).select_option('default')
        await save()
        await chart('BTCUSDT','1m');assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is True
        await chart('BTCUSDT','15m');assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.visible') is True
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is False
        await settings();await page.get_by_role('button',name='Remove saved settings',exact=True).click()
        await page.locator('#settings-dialog').wait_for(state='hidden')
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.tokyo.visible') is True
        assert await page.evaluate('Composer.config.sessionBreaks.sessions.london.visible') is False
        assert not errors,errors
        print('PASS: chart-specific session styles and feature visibility survive symbol, timeframe and reload transitions',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
