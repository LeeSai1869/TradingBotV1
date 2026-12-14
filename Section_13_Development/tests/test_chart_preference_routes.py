import importlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from Section_11_UI_UX.server import chart_preference_routes as api


class ChartPreferences(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.users=Path(self.temp.name)/'accounts/users.json'
        self.file=patch.object(api.auth,'USERS_FILE',self.users);self.file.start();self.addCleanup(self.file.stop)
        self.identity=patch.object(api.admin_routes,'user',return_value={'role':'user','username':'alice'})
        self.user=self.identity.start();self.addCleanup(self.identity.stop)
        self.server=SimpleNamespace(headers={'Host':'127.0.0.1:8000','Origin':'http://127.0.0.1:8000'})

    def post(self,**updates):
        value={'scope':'chart','symbol':'ALGOUSDT','timeframe':'5m','value':{'outputs':{'rsi':{'visible':False}}}}
        value.update(updates)
        return api.handle_post(api.ENDPOINT,json.dumps(value),self.server)

    def get(self):return api.handle_get(api.ENDPOINT,'',self.server)

    def test_durable_account_scopes_and_removal(self):
        self.assertEqual(self.post()[0],200)
        self.assertEqual(self.post(scope='coin',timeframe=None,value={'ema':False})[0],200)
        self.assertEqual(self.post(scope='default',symbol=None,timeframe=None,value={'markers':False})[0],200)
        self.assertEqual(self.post(scope='workspace',symbol=None,timeframe=None,value={'symbol':'ALGOUSDT','timeframe':'5m'})[0],200)
        # No in-memory cache: module reload + new SQLite connection reads the file.
        importlib.reload(api)
        self.assertEqual(len(self.get()[1]['preferences']),4)
        self.user.return_value={'role':'user','username':'bob'}
        self.assertEqual(self.get()[1]['preferences'],[])
        self.assertEqual(self.post(value={'ema':True})[0],200)
        self.user.return_value={'role':'user','username':'alice'}
        self.assertEqual(len(self.get()[1]['preferences']),4)
        self.assertEqual(self.post(remove=True)[0],200)
        self.assertEqual(len(self.get()[1]['preferences']),3)
        self.assertEqual(self.users.with_name('chart_preferences.sqlite3').stat().st_mode&0o777,0o600)

    def test_rejects_guest_cross_origin_and_forged_user(self):
        self.user.return_value={'role':'guest','username':None}
        self.assertEqual(self.get()[0],401);self.assertEqual(self.post()[0],401)
        self.user.return_value={'role':'user','username':'alice'}
        self.server.headers['Origin']='https://other.example'
        self.assertEqual(self.post()[0],403)
        self.server.headers['Origin']='http://127.0.0.1:8000'
        self.assertEqual(self.post(username='bob')[0],400)

    def test_rejects_invalid_scopes_values_and_payload_sizes(self):
        for changes in ({'scope':'other'},{'symbol':'../BTC'},{'timeframe':'invalid'},
                        {'scope':'default'},{'value':[]},{'value':{'x':float('nan')}},
                        {'value':{'large':'a'*(130*1024)}},{'remove':'true'},
                        {'scope':'workspace','symbol':None,'timeframe':None,'value':{'symbol':'BTC','timeframe':'bad'}}):
            with self.subTest(changes=str(changes)[:80]):self.assertEqual(self.post(**changes)[0],400)

    def test_workspace_retains_account_removed_features(self):
        value={'symbol':'BTCUSDT','timeframe':'4h','removedFeatures':['ADX','RSI']}
        self.assertEqual(self.post(scope='workspace',symbol=None,timeframe=None,value=value)[0],200)
        rows=self.get()[1]['preferences'];self.assertEqual(rows[0]['value']['removedFeatures'],['ADX','RSI'])
        for removed in ['ADX',[123],['x'*81]]:
            self.assertEqual(self.post(scope='workspace',symbol=None,timeframe=None,value={**value,'removedFeatures':removed})[0],400)

    def test_global_default_orders_existing_overrides_without_deleting_values(self):
        self.assertEqual(self.post(value={'name':'old chart'})[0],200)
        code,result=self.post(scope='default',symbol=None,timeframe=None,apply_to_all=True,value={'name':'new global'})
        self.assertEqual(code,200)
        rows=self.get()[1]['preferences'];chart=next(r for r in rows if r['scope']=='chart');default=next(r for r in rows if r['scope']=='default')
        self.assertEqual(chart['value'],{'name':'old chart'});self.assertTrue(default['apply_to_all']);self.assertGreater(default['revision'],chart['revision'])
        self.assertEqual(self.post(value={'name':'later chart'})[0],200)
        later=next(r for r in self.get()[1]['preferences'] if r['scope']=='chart');self.assertGreater(later['revision'],default['revision'])
        self.assertEqual(self.post(apply_to_all=True)[0],400)



if __name__=='__main__':unittest.main()
