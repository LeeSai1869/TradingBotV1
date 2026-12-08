"""Local inspection of staged imports. Never runs workers or writes databases."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlparse,parse_qs,urlencode,unquote


def run(profile,session,raw=False):
    profile=Path(profile).resolve()
    if not (profile/'migration-pending.json').is_file():raise ValueError('Inspection requires migration holding mode')
    if len(session)!=32 or any(c not in '0123456789abcdef' for c in session):raise ValueError('Invalid migration session')
    stage=profile/('raw-migrations' if raw else 'migrations')/session/'stage'
    if not (stage/'storage/klines.db').is_file():raise ValueError('Import the first USB batch before inspecting charts')
    os.environ['TRADINGBOT_DATA_DIR']=str(stage)
    (stage/'locks').mkdir(exist_ok=True)
    # This is a separate process. Every SQLite connection is read-only, including
    # connections requested by optional UI stores. Missing data stays missing.
    original=sqlite3.connect
    def connect(database,*args,**kwargs):
        value=str(database)
        if value.startswith('file:'):
            parsed=urlparse(value);path=Path(unquote(parsed.path))
        else:path=Path(value)
        path=path.resolve()
        if not path.is_relative_to(stage):raise sqlite3.OperationalError('Migration inspection cannot open databases outside staging')
        kwargs['uri']=True
        conn=original(path.as_uri()+'?mode=ro',*args,**kwargs);conn.execute('PRAGMA query_only=ON');return conn
    sqlite3.connect=connect
    from http.server import ThreadingHTTPServer
    import webbrowser
    from Section_11_UI_UX.server import ui_server,routes,queries
    cache={'at':0,'pairs':[]}
    def pairs():
        if time.monotonic()-cache['at']<30:return cache['pairs']
        with closing(connect(stage/'storage/klines.db')) as conn:
            try:
                candidates=conn.execute('SELECT symbol,interval FROM history_progress').fetchall()
                values=[pair for pair in candidates if conn.execute('SELECT 1 FROM klines WHERE symbol=? AND interval=? LIMIT 1',pair).fetchone()]
            except sqlite3.OperationalError:values=conn.execute('SELECT DISTINCT symbol,interval FROM klines').fetchall()
        cache.update(at=time.monotonic(),pairs=values);return values
    def symbols():return sorted({pair[0] for pair in pairs()})
    queries.get_symbols=symbols
    routes.data_policy.enabled=lambda symbol,interval:False
    allowed={'/api/bars','/api/chart_window','/api/flags_current','/api/ui_config','/api/symbol_meta','/api/range_volume_profile'}
    class Inspection(ui_server.Handler):
        def _local_host(self):return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
        def _get(self):
            if not self._local_host():return self._json({'error':'Invalid Host'},403)
            parsed=urlparse(self.path);path=parsed.path
            if path=='/api/session':return self._json({'username':'Migration inspection','role':'user','configured':True,'remembered':True,'migration_inspection':True})
            if path=='/api/ui_config':
                frames=[tf for tf in routes.data_policy.INTERVALS if any(pair[1]==tf for pair in pairs())]
                return self._json({'timeframes':{'all':frames,'favorites':frames[:6]},'live_candle':False})
            if path=='/api/symbols':return self._json({'symbols':symbols()})
            if path=='/api/chart_live':return self._json({'symbol':parse_qs(parsed.query).get('symbol',[''])[0],'interval':parse_qs(parsed.query).get('interval',[''])[0],'live':{'bar':None,'status':'inactive','as_of':None,'error':None}})
            if path.startswith('/api/'):
                if path not in allowed:return self._json({'error':'Unavailable in migration inspection'},403)
                qs=parse_qs(parsed.query);qs['live']=['0']
                status,payload=routes.handle_get(path,urlencode(qs,doseq=True),self)
                return self._json(payload,status or 404)
            if path in ('','/','/web_root/index.html'):
                html=(ui_server.WEB_ROOT/'index.html').read_text()
                banner='<div style="position:fixed;bottom:0;left:0;right:0;z-index:99999;background:#633b00;color:white;text-align:center;pointer-events:none">MIGRATION INSPECTION — partial imported data; downloads, calculations, trading and notifications OFF</div>'
                body=html.replace('</body>',banner+'</body>').encode()
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();return self.wfile.write(body)
            return super()._get()
        def _post(self):return self._json({'error':'Migration inspection is read-only'},403)
    server=ThreadingHTTPServer(('127.0.0.1',0),Inspection)
    print(f'Migration inspection http://127.0.0.1:{server.server_port}/',flush=True)
    webbrowser.open(f'http://127.0.0.1:{server.server_port}/')
    try:server.serve_forever()
    finally:server.server_close()
