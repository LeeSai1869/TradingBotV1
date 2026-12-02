"""Real HTTP contract for chart forward pages, alongside the alert list reader."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,db


async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page()
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        cursor=1781654400000-100*900000
        response=await page.request.get(base+f'/api/bars?symbol=BTCUSDT&interval=15m&limit=3&compact=1&after={cursor}')
        assert response.status==200,await response.text()
        packet=await response.json()
        assert packet['after']==cursor
        assert [bar['open_time'] for bar in packet['bars']]==[cursor+i*900000 for i in (1,2,3)]
        assert packet['next_after']==cursor+3*900000
        # Alert consumers still get canonical bars, not the chart packet.
        bars=db.read_state_after('BTCUSDT','15m',cursor,3)
        assert isinstance(bars,list)
        assert [bar['open_time'] for bar in bars]==[bar['open_time'] for bar in packet['bars']]
        response=await page.request.get(base+'/api/bars?symbol=BTCUSDT&interval=15m&after=1&before=2')
        assert response.status==400
        await browser.close()
        print('PASS: HTTP forward cursor packet and alert list reader coexist; cursor validation preserved')


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),scenario=exercise)
