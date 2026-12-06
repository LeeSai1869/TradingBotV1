"""Native zone interior pass-through and cross-timeframe edit/delete."""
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
        await page.evaluate('''async()=>{
            const packet=await fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json());
            const bars=DataCache.renderBars;
            const drawing={type:'rectangle',layer:'background',anchors:[{time:bars.at(-90).time,offset:0,price:220},{time:bars.at(-5).time,offset:0,price:200}],style:{color:'#abcdef',width:2,pattern:'solid',fillOpacity:.2,borderEnabled:false,fillEnabled:true},timeframes:['15m','1m']};
            const response=await fetch('/api/drawings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol:'BTCUSDT',revision:packet.revision,drawings:[drawing]})});if(!response.ok)throw Error('seed failed');
        }''')
        await page.reload();await sign_in(page,'user')
        await page.wait_for_function("Composer?.mounted && !DataCache.loading && document.querySelector('[data-type=rectangle] rect')")
        async def view():
            await page.evaluate('''async()=>{const {getSeries}=await import('/overlays/candles/index.js');getSeries().applyOptions({autoscaleInfoProvider:()=>({priceRange:{minValue:100,maxValue:260}})});Canvas.chart.timeScale().fitContent();}''')
            await settle(page)
        async def point(interior=False):
            return await page.evaluate('''inside=>{const r=document.querySelector('[data-type=rectangle] rect'),chart=document.getElementById('chart').getBoundingClientRect();return {x:chart.x+(Canvas.chart.priceScale('left').width()||0)+Math.max(20,Math.min(Canvas.chart.timeScale().width()-20,+r.getAttribute('x')+ +r.getAttribute('width')/2)),y:chart.y+ +r.getAttribute('y')+(inside?+r.getAttribute('height')/2:0)};}''',interior)
        await view();inside=await point(True)
        await page.mouse.click(inside['x'],inside['y']);await settle(page)
        popup=page.get_by_role('dialog',name='Drawing style');assert not await popup.is_visible()
        edge=await point();await page.mouse.click(edge['x'],edge['y']);await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        await popup.get_by_label('Fill color',exact=True).fill('#cc44aa')
        await popup.get_by_role('button',name='Apply drawing',exact=True).click()
        await page.evaluate("()=>DataCache.loadInitial('BTCUSDT','1m')");await view()
        edge=await point();await page.mouse.click(edge['x'],edge['y']);await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        assert await popup.get_by_label('Fill color',exact=True).input_value()=='#cc44aa'
        assert await popup.get_by_label('Zone fill opacity',exact=True).input_value()=='0.2'
        await page.keyboard.press('Delete');await settle(page)
        packet=await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json())")
        assert packet['drawings']==[],packet
        await page.evaluate("()=>DataCache.loadInitial('BTCUSDT','15m')");await settle(page)
        assert await page.locator('[data-type=rectangle]').count()==0
        assert not errors,errors
        print('PASS: zone interiors leave chart free; no-border edges select; edit/delete on another timeframe updates shared drawing',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
