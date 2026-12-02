"""Visible EMA values below OHLCV follow line colors and the crosshair candle."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run, sign_in, settle, db


async def exercise(base,library):
    rows=db.read_last_klines('BTCUSDT','15m',100)
    db.write_features([dict(symbol='BTCUSDT',interval='15m',open_time=row[2],
        ema7=100+i,ema50=200+i,ema100=300+i) for i,row in enumerate(rows)])
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport=dict(width=1800,height=1200))
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('window.DataCache?.bars.length>=2000&&!DataCache._olderPromise')
        await settle(page)
        await page.mouse.move(5,5)
        await settle(page)
        await page.evaluate('''async () => {
            window.panel=await import('/panels/candle_details/index.js');
            Composer.config.featureStyles={...Composer.config.featureStyles,
              ema7:{visible:true,color:'#ff0000'},ema50:{visible:true,color:'#00ff00'},
              ema100:{visible:false},ema200:{visible:false},ema300:{visible:false},ema25:{visible:false}};
            Composer.config.display.ema50=true;
            panel.update(Canvas.chart,DataCache);
        }''')
        assert await page.locator('#candle-ema-values span').count()==2
        actual=await page.locator('[data-ema-period="7"]').inner_text()
        assert actual=='EMA 7 199.00',(actual,await page.evaluate('({last:DataCache.renderBars.at(-1),stored:DataCache.bars.at(-1),quote:DataCache.liveStatus})'))
        assert await page.locator('[data-ema-period="7"]').evaluate('(e)=>getComputedStyle(e).color')=='rgb(255, 0, 0)'
        await page.evaluate("Composer.config.featureStyles.ema7.color='#0000ff';panel.update(Canvas.chart,DataCache)")
        assert await page.locator('[data-ema-period="7"]').evaluate('(e)=>getComputedStyle(e).color')=='rgb(0, 0, 255)'
        target=await page.evaluate('''() => {const bar=DataCache.bars.at(-20);return {
            x:Canvas.chart.timeScale().timeToCoordinate(bar.time),value:bar.features.ema7};}''')
        bounds=await page.locator('#chart').bounding_box()
        await page.mouse.move(bounds['x']+target['x'],bounds['y']+180)
        await page.wait_for_function('(v)=>document.querySelector("[data-ema-period=\\"7\\"]").textContent===`EMA 7 ${v.toFixed(2)}`',arg=target['value'])
        await page.mouse.move(5,5)
        await page.wait_for_function('document.querySelector("[data-ema-period=\\"7\\"]").textContent==="EMA 7 199.00"')
        await page.evaluate("Composer.config.featureStyles.ema7.visible=false;panel.update(Canvas.chart,DataCache)")
        assert await page.locator('[data-ema-period="7"]').count()==0
        await page.evaluate("Composer.config.display.ema50=false;panel.update(Canvas.chart,DataCache)")
        assert await page.locator('#candle-ema-values').count()==0
        assert not errors,errors
        await browser.close()
        print('PASS: visible EMA values, matching colors, crosshair history, latest fallback and settings updates')


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),scenario=exercise)
