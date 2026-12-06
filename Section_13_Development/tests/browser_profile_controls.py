"""Selected-candle EMA precision, compact profile controls and native shortcuts."""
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
        await page.wait_for_function('Composer?.mounted && DataCache.bars.length===2000 && !DataCache._olderPromise')
        await page.wait_for_function("!document.querySelector('[aria-label=\"Fixed range volume profile\"]').disabled")
        await settle(page)
        chart=await page.locator('#chart').bounding_box()
        await page.evaluate("async()=>{const {getSeries}=await import('/overlays/candles/index.js');getSeries().applyOptions({priceFormat:{type:'price',precision:4,minMove:.0001}})}")
        await settle(page)
        points=await page.evaluate('''async()=>{
            const {getSeries}=await import('/overlays/candles/index.js');
            const r=Canvas.chart.timeScale().getVisibleLogicalRange();
            return [Math.round(r.to)-30,Math.round(r.to)-60].map(i=>{
                const b=DataCache.renderBars[i];return {time:b.time,x:Canvas.chart.timeScale().timeToCoordinate(b.time)+(Canvas.chart.priceScale('left').width()||0),y:getSeries().priceToCoordinate(b.client.close),expected:getSeries().priceFormatter().format(b.features.ema50)};
            });
        }''')
        for point in points:
            await page.mouse.move(chart['x']+point['x'],chart['y']+point['y']);await settle(page)
            actual=await page.locator('[data-ema-period="50"]').text_content()
            print('EMA',point,actual,await page.locator('#candle-details').get_attribute('title'),flush=True)
            assert actual=='EMA 50 '+point['expected']
        assert points[0]['expected']!=points[1]['expected']
        changed=await page.evaluate('''async time=>{
            const bar=DataCache.renderBars.find(b=>b.time===time);bar.features.ema50+=.0007;
            const panel=await import('/panels/candle_details/index.js');panel.update(Canvas.chart,{...DataCache,bars:DataCache.renderBars});
            const {getSeries}=await import('/overlays/candles/index.js');return getSeries().priceFormatter().format(bar.features.ema50);
        }''',points[1]['time'])
        assert await page.locator('[data-ema-period="50"]').text_content()=='EMA 50 '+changed
        async def draw(name,points):
            await page.get_by_role('button',name='Drawings',exact=True).click()
            await page.get_by_role('button',name=name,exact=True).click()
            for x,y in points:await page.mouse.click(chart['x']+x,chart['y']+y)
            await settle(page)
        await draw('Fixed range volume profile',[(350,300),(850,500)])
        await page.wait_for_function("document.querySelector('[data-profile-status=ready]')")
        group=page.locator('[data-type=volume_profile]')
        assert await group.locator('[data-volume-side=up]').count()>0
        assert await group.locator('[data-volume-side=down]').count()>0
        assert await group.locator('text').count()==0
        level=group.locator('[data-profile-level=poc]')
        x=float(await level.get_attribute('x1'))+10;y=float(await level.get_attribute('y1'))
        await page.mouse.click(chart['x']+x,chart['y']+y)
        popup=page.get_by_role('dialog',name='Drawing style');await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        await popup.get_by_label('Drawing width',exact=True).select_option('1')
        await popup.get_by_label('Profile fill opacity',exact=True).fill('0.2')
        await popup.get_by_role('button',name='Apply drawing',exact=True).click();await settle(page)
        assert await group.locator('[data-profile-level=poc]').get_attribute('stroke-width')=='1'
        opacities=await group.locator('[data-volume-side]').evaluate_all("nodes=>nodes.map(n=>+n.getAttribute('fill-opacity'))")
        assert opacities and max(opacities)<=.2 and max(opacities)==.2
        packet=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert packet['drawings'][0]['profile']['fillOpacity']==.2
        assert packet['drawings'][0]['layer']=='background'
        # Selection opens the toolbar; shortcuts should still work with it open.
        await page.mouse.click(chart['x']+x,chart['y']+y);await popup.wait_for()
        await page.keyboard.press('Meta+c');await page.keyboard.press('Meta+v');await settle(page)
        await page.wait_for_function("document.querySelectorAll('[data-type=volume_profile]').length===2")
        await page.keyboard.press('Control+c');await page.keyboard.press('Control+v');await settle(page)
        await page.wait_for_function("document.querySelectorAll('[data-type=volume_profile]').length===3")
        await page.keyboard.press('Backspace');await settle(page)
        assert await page.locator('[data-type=volume_profile]').count()==2
        assert not errors,errors
        print('PASS: selected-candle EMA precision, two-color profile, hidden labels, thin POC, Command/Control copy-paste and Delete',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
