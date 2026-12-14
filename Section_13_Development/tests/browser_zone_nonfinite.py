"""Current support zones survive an unrelated legacy NaN resistance event."""
import json,sys
from pathlib import Path
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle,db,features_store

async def exercise(base,library):
    rows=db.read_last_klines('BTCUSDT','15m',80);price=rows[-1][6]
    support=dict(side='support',low=price-2,high=price-1,institutional=False)
    institutional=dict(side='support',low=price-4,high=price-3,institutional=True)
    retired=dict(side='resistance',low=price+1,high=price+2,institutional=False)
    db.write_features([dict(symbol='BTCUSDT',interval='15m',open_time=r[2],formula_version=3,ema50=r[6]) for r in rows])
    persistent=dict(srDisplayPrevious={'support':support,'institutional':institutional,'bad':dict(side='resistance',low={'__pine_na__':1},high={'__pine_na__':1},institutional=False)},
        supportZoneIDArray=['support','institutional'],supportOriginTimeArray=[rows[0][2],rows[0][2]],supportScoreArray=[10,20],supportTouchArray=[4,12],supportStrongRejectArray=[1,4],instSupportZoneIDArray=['institutional'],instSupportScoreArray=[53])
    conn=features_store.open_db()
    with conn:
        conn.execute('INSERT OR REPLACE INTO feature_engine_state VALUES (?,?,?,?)',('BTCUSDT','15m',rows[-1][2],json.dumps(dict(epoch=[0,0],state=dict(persistent=persistent)))))
        for i,r in enumerate(rows):
            events=json.dumps([dict(id='support',**support,before=None),dict(id='institutional',**institutional,before=None),dict(id='retired',**retired,before=None)]) if i==0 else json.dumps([dict(id='retired',removed=True,before=retired)]) if i==30 else '[{"id":"bad","side":"resistance","low":NaN,"high":NaN}]' if i%2 else '[]'
            conn.execute('UPDATE features SET sr_zone_events=? WHERE symbol=? AND interval=? AND open_time=?',(events,'BTCUSDT','15m',r[2]))
    conn.close()
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1600,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        await page.route('https://unpkg.com/**',lambda r:r.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user');await page.wait_for_function('Composer?.mounted && !DataCache.loading')
        await page.evaluate("window.dispatchEvent(new CustomEvent('feature-visibility-change',{detail:{feature:'Support / Resistance',visible:true}}))")
        await page.wait_for_function("async()=>{const zones=await import('/overlays/zones/index.js');return !zones.getProjectionStats().pending&&zones.getSegments().some(z=>z.identity?.endsWith(':institutional'));}")
        result=await page.evaluate("async()=>{const zones=await import('/overlays/zones/index.js');return zones.getSegments().filter(z=>['support_zones','inst_support_zones','resistance_zones'].includes(z.key));}")
        end=rows[-1][2]//1000
        for identity in ('support','institutional'):
            zone=next(z for z in result if z['identity'].endswith(':'+identity));assert zone['end']==end,zone;assert not zone.get('truncated') and not zone.get('invalidated'),zone
        ended=next(z for z in result if z['identity'].endswith(':retired'));assert ended.get('invalidated') and ended['end']==rows[30][2]//1000,ended
        assert not any(z['identity'].endswith(':bad') for z in result)
        assert not errors,errors
        await page.screenshot(path='/tmp/zone-nan-fix.png');await browser.close()
        print('PASS: current ordinary/institutional zones reach latest closed candle despite legacy NaN events; retired zone remains ended.')

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
