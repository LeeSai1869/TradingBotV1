import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
ROOT=Path(__file__).resolve().parents[2]/'Section_12_Research/reports/di_ratio/ENAUSDT_5m_30days_20261203'
async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
  page=await browser.new_page(viewport=dict(width=1500,height=1500));errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  await page.route('https://di-study.test/**',lambda r:r.fulfill(path=str(ROOT/'comparison.html'),content_type='text/html'))
  await page.goto('https://di-study.test/')
  await page.wait_for_function('ratioStudy?.bars.length===8640')
  for mode in ('ratio','log','balance','weighted','compare'):
   await page.select_option('#mode',mode)
   await page.wait_for_timeout(100)
   assert await page.evaluate('ratioStudy.view')==mode
   expected='log' if mode=='compare' else mode
   assert await page.evaluate('ratioStudy.mode')==expected
   assert await page.evaluate('ratioStudy.series[2].data().length')==8640
   assert await page.locator('#balance-pane').is_visible()==(mode=='compare')
  await page.get_by_role('button',name='30 Nov example',exact=True).click()
  await page.wait_for_timeout(200)
  assert await page.evaluate('ratioStudy.view')=='compare'
  assert await page.evaluate('Math.abs(ratioStudy.charts[0].timeScale().getVisibleLogicalRange().from-ratioStudy.bars.findIndex(b=>b.time===Date.parse("2026-11-30T04:30:00Z")/1000))<1')
  await page.mouse.move(700,400)
  assert await page.evaluate('ratioStudy.charts.every(c=>Math.abs(c.timeScale().getVisibleLogicalRange().from-ratioStudy.charts[0].timeScale().getVisibleLogicalRange().from)<1)')
  await page.screenshot(path='/tmp/ena-di-spread-variants-example.png',full_page=True)
  await page.get_by_role('button',name='Full month',exact=True).click()
  await page.wait_for_timeout(100)
  await page.select_option('#mode','weighted')
  await page.wait_for_timeout(100)
  assert await page.evaluate('ratioStudy.charts[0].timeScale().getVisibleLogicalRange().from<1')
  await page.locator('#results summary').click()
  assert await page.locator('#results table tr').count()==4
  assert '955' in await page.locator('#results').inner_text()
  assert not errors,errors
  await browser.close();print('PASS five study modes, 8640 points, example window, synchronized ranges/hover, full month and preserved viewport')
asyncio.run(main())
