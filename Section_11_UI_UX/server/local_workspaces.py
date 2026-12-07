"""Local authenticated workspace launch; no paper trading worker is started."""
from threading import Lock,Thread
from pathlib import Path
import webbrowser
from Section_1_Global_Core.paths import data_path
from . import admin_routes,strategy_workspace
from .public_access import same_origin

_lock=Lock()
_paper=None

def paper_url():
    global _paper
    with _lock:
        if _paper is None:
            from Section_15_Execution_Bot.dashboard import Server
            path=data_path('accounts/paper-bot.sqlite3',Path.home()/'.tradingindicator/paper-bot.sqlite3')
            path.parent.mkdir(parents=True,exist_ok=True)
            _paper=Server(path,0)
            Thread(target=_paper.serve_forever,name='paper-dashboard',daemon=True).start()
        return f'http://127.0.0.1:{_paper.server_port}/'

def handle_post(path,body,server):
    if path not in ('/api/open_paper_dashboard','/api/open_strategy_workspace'):return None,None
    if admin_routes.user(server).get('role')=='guest':return 401,{'error':'Sign in required'}
    if server.client_address[0] not in ('127.0.0.1','::1') or not same_origin(server,server.headers.get('Origin')):return 403,{'error':'Open this workspace from the local app'}
    try:
        url=paper_url() if path=='/api/open_paper_dashboard' else strategy_workspace.ensure_running()
        webbrowser.open(url)
        return 200,{'ok':True,'url':url}
    except (OSError,RuntimeError,ValueError,ModuleNotFoundError) as error:return 503,{'error':str(error)}
