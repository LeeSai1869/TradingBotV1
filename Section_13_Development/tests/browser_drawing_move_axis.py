"""Saved drawing drags survive missing SVG capture; axis shortcut persists once."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle

async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1700,'height':1100});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0')
        await page.evaluate('''async()=>{
            const packet=await fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json());const bars=DataCache.bars;
            const a=bars.at(-90).time,b=bars.at(-5).time;
            const common={layer:'background',locked:false,timeframes:['15m']};
            const drawings=[{...common,type:'rectangle',anchors:[{time:a,offset:0,price:220},{time:b,offset:0,price:200}],style:{borderEnabled:false,fillEnabled:true,fillOpacity:.2,color:'#58b9ff'}},
                {...common,type:'horizontal',anchors:[{time:a,offset:0,price:175}],style:{color:'#58b9ff',width:2,pattern:'solid'}}];
            const response=await fetch('/api/drawings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol:'BTCUSDT',revision:packet.revision,drawings})});if(!response.ok)throw Error('seed failed');
        }''')
        await page.reload();await sign_in(page,'user');await page.wait_for_function("!DataCache.loading && document.querySelector('[data-type=rectangle] rect')")
        async def fixed_view():
            await page.evaluate('''async()=>{const {getSeries}=await import('/overlays/candles/index.js');getSeries().applyOptions({autoscaleInfoProvider:()=>({priceRange:{minValue:100,maxValue:260}})});Canvas.chart.timeScale().setVisibleLogicalRange({from:DataCache.bars.length-120,to:DataCache.bars.length+3});}''');await settle(page)
        async def saved():return await page.evaluate("fetch('/api/drawings?symbol=BTCUSDT').then(r=>r.json()).then(p=>p.drawings)")
        async def edge(kind):return await page.evaluate('''kind=>{const svg=document.getElementById('drawing-overlay'),r=svg.getBoundingClientRect();if(kind==='rectangle'){const q=svg.querySelector('[data-type=rectangle] rect');return {x:r.x+ +q.getAttribute('x')+ +q.getAttribute('width')/2,y:r.y+ +q.getAttribute('y')};}const line=svg.querySelector('[data-type=horizontal] line');return {x:r.x+r.width*.35,y:r.y+ +line.getAttribute('y1')};}''',kind)
        await fixed_view();pos=await edge('rectangle');await page.mouse.click(pos['x'],pos['y'])
        popup=page.get_by_role('dialog',name='Drawing style');await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        await popup.get_by_role('button',name='Apply drawing',exact=True).click();await settle(page)
        # Emulate a WebKit target which cannot provide SVG pointer capture.
        await page.evaluate("()=>{document.getElementById('drawing-overlay').setPointerCapture=()=>{throw new DOMException('Capture unavailable','NotFoundError')};}")
        for kind,index in [('rectangle',0),('horizontal',1)]:
            before=await saved();pos=await edge(kind)
            await page.mouse.move(pos['x'],pos['y']);await page.mouse.down()
            await page.evaluate("document.getElementById('drawing-overlay').dispatchEvent(new PointerEvent('lostpointercapture',{pointerId:1}))")
            await page.mouse.move(pos['x']+35,pos['y']+25,steps=8);await page.mouse.up();await settle(page)
            after=await saved();assert before[index]['anchors']!=after[index]['anchors'],(kind,before[index],after[index])
        chart=await page.locator('#chart').bounding_box();before=await saved()
        await page.evaluate('''()=>{window.axisCrosshairCalls=[];const original=Canvas.chart.setCrosshairPosition.bind(Canvas.chart);Canvas.chart.setCrosshairPosition=(price,time,series)=>{axisCrosshairCalls.push({price,time});return original(price,time,series);};}''')
        await page.mouse.move(chart['x']+chart['width']*.6,chart['y']+180)
        await page.mouse.move(chart['x']+chart['width']-8,chart['y']+180)
        plus=page.locator('#price-axis-add-line');await plus.wait_for(state='visible')
        assert (await plus.get_attribute('aria-label')).startswith('Add horizontal line at ')
        await plus.hover();await settle(page)
        crosshair=await page.evaluate('axisCrosshairCalls.at(-1)')
        assert crosshair and crosshair['time'] is not None and crosshair['price']>0,crosshair
        await plus.click();await settle(page)
        after=await saved();assert len(after)==len(before)+1 and after[-1]['type']=='horizontal'
        assert after[-1]['locked'] is False
        position=await page.evaluate('''()=>{const svg=document.getElementById('drawing-overlay'),r=svg.getBoundingClientRect(),line=svg.querySelector('[data-drawing="2"] line');return {x:r.x+r.width*.35,y:r.y+ +line.getAttribute('y1')};}''')
        await page.mouse.click(position['x'],position['y']);await popup.wait_for()
        await popup.get_by_role('button',name='Style',exact=True).click()
        await popup.get_by_label('Line label',exact=True).fill('Support <1> & target')
        await popup.get_by_label('Drawing color',exact=True).fill('#abcdef')
        await popup.get_by_role('button',name='Apply drawing',exact=True).click();await settle(page)
        assert (await saved())[-1]['label']=='Support <1> & target'
        label=page.locator('[data-drawing="2"] [data-line-label]')
        assert await label.text_content()=='Support <1> & target'
        assert await label.get_attribute('fill')=='#abcdef'
        assert await label.evaluate('n=>Math.abs(+n.getAttribute("x")-document.getElementById("drawing-overlay").getBoundingClientRect().width/2)<1')

        await page.reload();await sign_in(page,'user');await page.wait_for_function("!DataCache.loading && document.querySelectorAll('[data-type=horizontal]').length===2")
        assert len(await saved())==3
        assert (await saved())[-1]['label']=='Support <1> & target'
        await page.locator('[data-drawing="2"] [data-line-label]').wait_for(state='attached')
        assert not errors,errors
        print('PASS saved zone/line movement without SVG capture, lost-capture fallback, one-click price-axis line and restart persistence',flush=True)
        await browser.close()

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
