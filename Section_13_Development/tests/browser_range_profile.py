"""Real-chart range profile, account persistence, and hover crosshair regression."""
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
        await page.wait_for_function('window.Composer?.mounted && DataCache.bars.length===2000 && !DataCache._olderPromise')
        await page.wait_for_function("!document.querySelector('[aria-label=\"Trend line\"]').disabled")
        await settle(page)
        chart=await page.locator('#chart').bounding_box()
        async def click(x,y):await page.mouse.click(chart['x']+x,chart['y']+y)
        await page.get_by_role('button',name='Drawings',exact=True).click()
        await page.get_by_role('button',name='Fixed range volume profile',exact=True).click()
        await click(350,250);await click(900,450)
        await page.wait_for_function("document.querySelector('#drawing-overlay').textContent.includes('POC')")
        assert 'candle approximation' in await page.locator('#drawing-overlay').text_content()
        packet=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert len(packet['drawings'])==1 and packet['drawings'][0]['type']=='volume_profile'
        d=packet['drawings'][0];start,end=sorted(round(a['time']*1000) for a in d['anchors'])
        profile=await page.evaluate("q=>fetch('/api/range_volume_profile?'+new URLSearchParams(q)).then(r=>r.json())",{'symbol':'BTCUSDT','interval':'15m','start':start,'end':end,'bins':48})
        assert profile['status']=='ready' and profile['candles']>10
        assert abs(profile['total_volume']-10*profile['candles'])<1e-6
        assert abs(sum(b['volume'] for b in profile['bins'])-profile['total_volume'])<1e-6
        # Deselect: every overlay hit area must let native price/time crosshairs through.
        await page.keyboard.press('Escape');await settle(page)
        line=page.locator('#drawing-overlay g line[stroke="#f5c542"]')
        x=float(await line.get_attribute('x1'))+100;y=float(await line.get_attribute('y1'))
        await page.evaluate("window.hoverMoves=[];Canvas.chart.subscribeCrosshairMove(e=>{if(e.point)hoverMoves.push({x:e.point.x,y:e.point.y})})")
        await page.mouse.move(chart['x']+x,chart['y']+y);await settle(page)
        assert await page.evaluate("hoverMoves.length>0"),'native chart must receive hover on POC'
        assert await page.evaluate("([x,y])=>!document.elementFromPoint(x,y).closest('#drawing-overlay')",[chart['x']+x,chart['y']+y])
        await click(x,y);await page.get_by_role('dialog',name='Drawing style').wait_for()
        await page.get_by_role('dialog',name='Drawing style').get_by_role('button',name='Style',exact=True).click()
        await page.get_by_label('Profile price bins',exact=True).fill('64')
        await page.get_by_role('button',name='Apply drawing',exact=True).click()
        await page.wait_for_function("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json()).then(p=>p.drawings[0]?.profile?.bins===64)")
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function("document.querySelector('#drawing-overlay')?.textContent.includes('POC')")
        assert (await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())"))['drawings'][0]['profile']['bins']==64
        await page.screenshot(path='/tmp/fixed-range-profile.png')
        assert not errors,errors
        print('PASS: fixed range POC/value area, volume conservation, settings and account reload; native crosshair over unselected profile',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
