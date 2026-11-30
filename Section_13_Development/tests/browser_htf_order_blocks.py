"""Settings, stored source requests and actual worker-rendered HTF OB geometry."""
from pathlib import Path
import json,sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle
from Section_1_Global_Core.memory_storage.Storage import db

async def exercise(base,library):
    end=1781654400000
    for tf,step,count in [('1h',3600000,200),('4h',14400000,60)]:
        rows=[];features=[]
        events=[dict(id=f'{tf}-{side}-{kind}',strict=True,side=side,kind=kind,low=235 if side=='bull' else 243,high=236 if side=='bull' else 244,strength=2.5) for side in ('bull','bear') for kind in ('ob','breaker')]
        events.append(dict(id='normal',strict=False,side='bull',kind='ob',low=238,high=239,strength=1))
        for i in range(count):
            t=end-(count-i)*step
            rows.append(dict(symbol='BTCUSDT',interval=tf,open_time=t,close_time=t+step-1,open=240,high=245,low=234,close=241,volume=10))
            features.append(dict(symbol='BTCUSDT',interval=tf,open_time=t,ob_zone_events=json.dumps(events if i==0 else [])))
        db.write_klines(rows);db.write_features(features)
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport=dict(width=1600,height=1000));errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('DataCache.bars.length>=2000&&!DataCache._olderPromise')
        await page.get_by_role('button',name='Open settings',exact=True).click()
        await page.get_by_role('tab',name='Features',exact=True).click()
        await page.get_by_role('button',name='Order Blocks',exact=True).click()
        await page.get_by_role('button',name='Display',exact=True).click()
        for tf in ('1H','4H'):
            for side in ('bullish','bearish'):
                for kind in ('order blocks','breakers'):
                    await page.get_by_label(f'{tf} Strict {side} {kind}',exact=True).check()
        await page.get_by_role('button',name='Apply',exact=True).click()
        await page.wait_for_function('DataCache.obFrames["1h"]?.bars?.length===200&&DataCache.obFrames["4h"]?.bars?.length===60')
        await page.wait_for_function('''async () => {const z=await import('/overlays/zones/index.js');return z.getSegments().filter(s=>s.source==='1h'||s.source==='4h').length===8;}''')
        labels=await page.evaluate('''async () => {const z=await import('/overlays/zones/index.js');return z.getSegments().filter(s=>s.source).map(z.zoneScoreLabel);}''')
        assert any('1H' in s and 'OB' in s for s in labels),labels
        assert any('4H' in s and 'BRK' in s for s in labels),labels
        response=await page.request.get(base+'/api/bars?symbol=BTCUSDT&interval=15m&limit=2&ob_frames=1d')
        assert response.status==400
        # Imported display preferences survive reload; the normal loader fetches sources.
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function('DataCache.obFrames["4h"]?.bars?.length===60')
        await page.wait_for_function('''async () => (await import('/overlays/zones/index.js')).getSegments().filter(s=>s.source).length===8''')
        assert not errors,errors
        await page.screenshot(path='/tmp/htf-order-blocks-chart.png',full_page=True)
        print('PASS 8 strict 1H/4H OB/breaker controls, stored sources, worker geometry, source labels, validation and saved reload')
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
