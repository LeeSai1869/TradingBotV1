"""All toolbar controls shrink to one visible row without overflow or chart zoom."""
from pathlib import Path
import sys
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle


async def exercise(base,library):
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1280,'height':800});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && DataCache.bars.length===2000 && !DataCache.loading');await settle(page)
        for width in (360,768,1280,1440,1920):
            await page.set_viewport_size({'width':width,'height':800});await settle(page)
            bounds=await page.evaluate('''()=>{
                const toolbar=document.getElementById('toolbar'),rect=toolbar.getBoundingClientRect();
                return {height:rect.height,viewport:innerWidth,page:document.documentElement.scrollWidth,
                    right:document.querySelector('.toolbar-strip').getBoundingClientRect().right,
                    available:rect.right-parseFloat(getComputedStyle(toolbar).paddingRight),
                    scale:Number(document.querySelector('.toolbar-strip').style.zoom||1),
                    primary:[...document.querySelector('#toolbar-primary').children].map(n=>n.getBoundingClientRect()).filter(r=>r.width&&r.height).map(r=>Math.round(r.top+r.height/2)),
                    secondary:[...document.querySelector('#toolbar-secondary').children].map(n=>n.getBoundingClientRect()).filter(r=>r.width&&r.height).map(r=>Math.round(r.top+r.height/2))};
            }''')
            assert bounds['height']<=42,(width,bounds)
            assert bounds['page']<=bounds['viewport'],(width,bounds)
            assert max(bounds['primary']+bounds['secondary'])-min(bounds['primary']+bounds['secondary'])<=2,(width,bounds)
            assert bounds['right']<=bounds['available']+1,(width,bounds)
            if width<=1280:assert bounds['scale']<1,(width,bounds)
        await page.set_viewport_size({'width':1280,'height':800});await settle(page)
        await page.get_by_role('button',name='Open settings',exact=True).click()
        assert await page.get_by_role('dialog').is_visible()
        await page.get_by_role('button',name='Cancel',exact=True).click()
        assert not errors,errors
        await browser.close()
        print('PASS: one fitted toolbar row, all controls visible, settings remain usable')


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
