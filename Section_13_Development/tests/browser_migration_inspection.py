"""Browser regression for partial imported data and a read-only holding chart."""
import os,sys,sqlite3,tempfile,subprocess,json
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from contextlib import closing
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder);session='a'*32;stage=root/'migrations'/session/'stage';(stage/'storage').mkdir(parents=True);(root/'migration-pending.json').write_text('{}')
 with closing(sqlite3.connect(stage/'storage/klines.db')) as c:
  c.execute('CREATE TABLE klines(symbol TEXT,interval TEXT,open_time INTEGER,open REAL,high REAL,low REAL,close REAL,volume REAL,close_time INTEGER,quote_volume REAL,PRIMARY KEY(symbol,interval,open_time))')
  c.execute("INSERT INTO klines VALUES ('BTCUSDT','5m',1700000000000,10,12,9,11,100,1700000299999,1100)");c.commit()
 env={**os.environ,'BROWSER':'true','PYTHONUNBUFFERED':'1'}
 child=subprocess.Popen([sys.executable,'portable_app.py','--data-dir',str(root),'--inspect-migration',session],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
 try:
  line=child.stdout.readline();print(line.strip());assert line.startswith('Migration inspection http'),child.stderr.read()
  url=line.strip().split()[-1]
  assert b'MIGRATION INSPECTION' in urlopen(url).read()
  assert json.load(urlopen(url+'api/symbols'))=={'symbols':['BTCUSDT']}
  print('bars',urlopen(url+'api/bars?symbol=BTCUSDT&interval=5m&limit=10&live=1').status)
  for endpoint in ('api/login','api/settings/delete'):
   try:urlopen(Request(url+endpoint,data=b'{}',method='POST'))
   except HTTPError as e:assert e.code==403
   else:raise AssertionError('Writes allowed')
  assert json.load(urlopen(url+'api/chart_live?symbol=BTCUSDT&interval=5m'))['live']['status']=='inactive'
  from playwright.sync_api import sync_playwright
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']);page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(Path.cwd()/'packaging/vendor/lightweight-charts.js'),content_type='application/javascript'))
   page.goto(url);page.wait_for_timeout(3000);print('Chart status',page.evaluate('({status:document.querySelector("#status")?.textContent,cache:typeof DataCache,rows:window.DataCache?.bars?.length})'),errors,flush=True);page.wait_for_function('typeof DataCache!=="undefined" && DataCache.bars.length===1',timeout=5000)
   print('Browser chart rendered imported candle; errors:',errors);assert not errors;browser.close()
  print('PASS: existing chart serves imported bars; POST denied; live disabled.')
 finally:
  child.terminate();child.wait(timeout=10);print(child.stderr.read()[-2000:])
