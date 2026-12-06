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
        await page.wait_for_function('Composer?.mounted && DataCache.bars.length===2000 && !DataCache.loading')
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-visibility-change',{detail:{feature:'Volume',visible:true}}))");await settle(page)
        async def settings():
            await page.get_by_role('button',name='Volume settings',exact=True).click()
            await page.get_by_role('button',name='Display',exact=True).click()
        await settings()
        await page.get_by_label('Volume average (SMA)',exact=True).uncheck()
        await page.locator('.settings-apply').click();await settle(page)
        assert await page.evaluate("(async()=>{const m=await import('/overlays/indicators/index.js');return !m.getSeries('volume_ma').options().visible&&m.getSeries('volume_ma').data().length===0&&m.getSeries('volume_usdt').options().visible})()")
        await settings();await page.get_by_label('USDT turnover line (separate scale)',exact=True).uncheck()
        await page.get_by_label('Volume average (SMA)',exact=True).check()
        await page.get_by_label('Volume average source',exact=True).select_option('chart')
        await page.get_by_label('Volume average period',exact=True).fill('3')
        await page.locator('.settings-save').click();await settle(page)
        assert await page.evaluate("(async()=>{const m=await import('/overlays/indicators/index.js');const v=m.getSeries('volume'),a=m.getSeries('volume_ma'),q=m.getSeries('volume_usdt');const expected=DataCache.bars.slice(-3).reduce((sum,b)=>sum+b.client.volume,0)/3;return v.options().priceScaleId===a.options().priceScaleId&&v.priceToCoordinate(10)===a.priceToCoordinate(10)&&a.data().at(-1).value===expected&&!q.options().visible&&q.data().length===0})()")
        before=await page.evaluate("(async()=>{const m=await import('/overlays/indicators/index.js');m.getSeries('volume').priceScale().applyOptions({autoScale:false});return m.getSeries('volume').priceToCoordinate(10)})()")
        pane=await page.locator('[data-feature-pane=Volume]').bounding_box()
        x=pane['x']+pane['width']*.6;y=pane['y']+pane['height']*.6
        await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(x,y+35,steps=8);await page.mouse.up();await settle(page)
        after=await page.evaluate("(async()=>{const m=await import('/overlays/indicators/index.js');return [m.getSeries('volume').priceToCoordinate(10),m.getSeries('volume_ma').priceToCoordinate(10)]})()")
        assert after[0]==after[1] and abs(after[0]-before)>1,(before,after)
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0')
        assert await page.evaluate("Composer.config.featureStyles.volume_ma.period===3&&Composer.config.featureStyles.volume_ma.source==='chart'&&!Composer.config.featureStyles.volume_usdt.visible")
        assert not errors,errors
        print('PASS: separate MA/USDT toggles, shared volume/MA scale, custom SMA and explicit-save persistence',flush=True)
        await browser.close()
if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
