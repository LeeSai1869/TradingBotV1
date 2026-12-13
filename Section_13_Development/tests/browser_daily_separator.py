"""Explicit Daily Display must override a previous hide/remove of the group."""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1500,'height':1000})
        await page.route('https://unpkg.com/**',lambda r:r.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        for action in ['hide','remove']:
            await page.evaluate("action=>window.dispatchEvent(new CustomEvent('feature-legend-action',{detail:{feature:'Sessions & Daily Separator',action}}))",action)
            await page.evaluate("window.dispatchEvent(new CustomEvent('open-feature-settings',{detail:'Sessions & Daily Separator'}))")
            dialog=page.get_by_role('dialog',name='Settings',exact=True)
            await dialog.get_by_label('Daily separator Display',exact=True).check()
            await dialog.get_by_label('Session timezone',exact=True).select_option('UTC')
            await dialog.get_by_role('button',name='Save these settings',exact=True).click()
            await dialog.wait_for(state='hidden')
            await page.wait_for_function("document.querySelectorAll('#session-break-lines line[data-session=daily]').length>0")
            assert await page.evaluate("[...document.querySelectorAll('#session-break-lines line[data-session=daily]')].every(n=>+n.getAttribute('y2')>0)")
            await page.reload();await sign_in(page,'user');await page.wait_for_function("Composer?.mounted && !DataCache.loading && document.querySelectorAll('#session-break-lines line[data-session=daily]').length>0")
        await browser.close();print('PASS: daily separator explicitly enabled in settings overrides earlier hide and account removal, including reload.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
