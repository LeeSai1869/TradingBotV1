"""Actual canvas pixels prove background drawings paint behind candle bodies."""
from pathlib import Path
import io
import sys
from PIL import Image
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1800,'height':1200});errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length===2000 && !DataCache._olderPromise')
        await page.wait_for_function("!document.querySelector('[aria-label=\"Rectangle zone\"]').disabled")
        await settle(page)
        chart=await page.locator('#chart').bounding_box()
        point=await page.evaluate('''async()=>{
            const {getSeries}=await import('/overlays/candles/index.js');
            const r=Canvas.chart.timeScale().getVisibleLogicalRange();
            const b=DataCache.renderBars[Math.floor((r.from+r.to)/2)];
            return {x:Canvas.chart.timeScale().timeToCoordinate(b.time)+(Canvas.chart.priceScale('left').width()||0),
                    y:getSeries().priceToCoordinate((b.client.open+b.client.close)/2)};
        }''')
        x,y=round(point['x']),round(point['y'])
        async def pixel():
            await page.mouse.move(10,10);await settle(page)
            raw=await page.screenshot()
            return Image.open(io.BytesIO(raw)).convert('RGB').getpixel((round(chart['x'])+x,round(chart['y'])+y))
        original=await pixel()
        async def draw(label,points):
            await page.get_by_role('button',name='Drawings',exact=True).click()
            await page.get_by_role('button',name=label,exact=True).click()
            for a,b in points:await page.mouse.click(chart['x']+a,chart['y']+b)
            await settle(page)
        await draw('Rectangle zone',[(x-70,y-80),(x+70,y+80)])
        await page.mouse.click(chart['x']+x-70,chart['y']+y)
        popup=page.get_by_role('dialog',name='Drawing style');await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        await popup.get_by_label('Fill color',exact=True).fill('#ff00ff')
        await popup.get_by_label('Zone fill opacity',exact=True).fill('1')
        await popup.get_by_label('Zone border',exact=True).uncheck()
        await popup.get_by_role('button',name='Apply drawing',exact=True).click()
        await page.mouse.click(chart['x']+x-70,chart['y']+y);await popup.wait_for()
        await popup.get_by_role('button',name='Layers',exact=True).click()
        assert await popup.get_by_label('Drawing layer',exact=True).input_value()=='background'
        await popup.get_by_label('Drawing layer',exact=True).select_option('foreground')
        await popup.get_by_role('button',name='Apply drawing layer',exact=True).click()
        foreground=await pixel();assert foreground==(255,0,255),(foreground,original)
        await page.mouse.move(chart['x']+x,chart['y']+y);await settle(page)
        assert await page.evaluate("([x,y])=>!document.elementFromPoint(x,y).closest('#drawing-overlay')",[chart['x']+x,chart['y']+y]),'selected drawing must preserve hover crosshair'
        await page.mouse.click(chart['x']+x-70,chart['y']+y);await popup.wait_for()
        await popup.get_by_role('button',name='Layers',exact=True).click()
        await popup.get_by_label('Drawing layer',exact=True).select_option('background')
        await popup.get_by_role('button',name='Apply drawing layer',exact=True).click()
        background=await pixel();assert background==original,(background,original)
        saved=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert saved['drawings'][0]['layer']=='background'
        # Background handles stay visible, but hovering them reaches the chart.
        await page.mouse.click(chart['x']+x-70,chart['y']+y);await popup.wait_for()
        await popup.get_by_role('button',name='Close',exact=True).click();await settle(page)
        handle=page.locator('#drawing-overlay g[data-layer=background] circle').first
        hx=float(await handle.get_attribute('cx'));hy=float(await handle.get_attribute('cy'))
        await page.mouse.move(chart['x']+hx,chart['y']+hy)
        assert await page.evaluate("([x,y])=>!document.elementFromPoint(x,y).closest('#drawing-overlay')",[chart['x']+hx,chart['y']+hy])
        await page.mouse.down();await page.mouse.move(chart['x']+hx+8,chart['y']+hy+8);await page.mouse.up();await settle(page)
        changed=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert changed['drawings'][0]['anchors']!=saved['drawings'][0]['anchors']
        # Place both anchors over that rectangle while it is selected.
        await draw('Trend line',[(x-30,y-20),(x+30,y+20)])
        await page.wait_for_function("document.querySelectorAll('#drawing-overlay > g').length===2")
        saved=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert len(saved['drawings'])==2 and saved['drawings'][1]['type']=='line'
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function("document.querySelector('#drawing-overlay g[data-layer=background]')")
        await draw('Fib retracement',[(x-50,y+100),(x+50,y+160)])
        labels=await page.locator('#drawing-overlay g[data-type=retracement] text').evaluate_all("nodes=>nodes.map(n=>({anchor:n.getAttribute('text-anchor'),x:+n.getAttribute('x')}))")
        assert labels and all(label['anchor']=='end' for label in labels)
        await page.get_by_role('button',name='Open settings',exact=True).click()
        await page.get_by_role('tab',name='Features',exact=True).click()
        await page.get_by_role('button',name='Sessions & Daily Separator',exact=True).click()
        await page.get_by_label('Daily separator Display',exact=True).check()
        assert await page.get_by_label('Session timezone',exact=True).input_value()=='UTC'
        await page.locator('.settings-save').click()
        await page.wait_for_function("document.querySelectorAll('#session-break-lines line').length>0")
        await page.evaluate("()=>{Composer.config.featureStyles.rsi.visible=true;Composer.updateAll(Canvas.chart,{...DataCache,bars:DataCache.renderBars},'settings')}")
        await settle(page)
        assert await page.locator('#session-break-lines line').first.get_attribute('stroke-dasharray')=='1 4'
        assert await page.evaluate("+document.querySelector('#session-break-lines line').getAttribute('y2')>Canvas.chart.panes()[0].getHeight()")
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function('window.Composer?.mounted && Composer.config.sessionBreaks?.enabled===true')
        assert await page.evaluate('Composer.config.sessionBreaks.timezone')=='UTC'
        await page.wait_for_function('DataCache.bars.length===2000 && !DataCache._olderPromise && !DataCache.loading')
        await settle(page)
        await page.screenshot(path='/tmp/mac-background-drawing.png')
        assert not errors,errors
        print('PASS: opaque foreground hides candle; native background preserves original candle pixel; draw over existing drawing; layer/session settings persist; right-aligned Fibonacci labels',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
