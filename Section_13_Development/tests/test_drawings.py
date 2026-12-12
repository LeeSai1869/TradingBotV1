import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from Section_11_UI_UX.server import drawing_routes as routes


class DrawingTests(unittest.TestCase):
    def test_account_isolation_revisions_validation_and_delete(self):
        drawing={'type':'horizontal','anchors':[{'time':123,'offset':0,'price':100}],
                 'style':{'color':'#abcdef','width':3,'pattern':'dotted','fillOpacity':.2},'locked':True,'timeframes':['1m','15m']}
        server=SimpleNamespace(headers={'Host':'127.0.0.1:8000','Origin':'http://127.0.0.1:8000'})
        with tempfile.TemporaryDirectory() as folder,patch.object(routes.auth,'USERS_FILE',Path(folder)/'users.json'),patch.object(routes.admin_routes,'user',return_value={'role':'user','username':'alice'}) as identity:
            self.assertEqual(routes.handle_get('/api/drawings','symbol=ETHUSDT',server)[1]['revision'],0)
            payload={'symbol':'ETHUSDT','revision':0,'drawings':[drawing]}
            self.assertEqual(routes.handle_post('/api/drawings',json.dumps(payload),server)[0],200)
            self.assertEqual(routes.handle_get('/api/drawings','symbol=ETHUSDT',server)[1]['drawings'][0],drawing)
            self.assertEqual(routes.handle_post('/api/drawings',json.dumps(payload),server)[0],409)
            identity.return_value={'role':'user','username':'bob'}
            self.assertEqual(routes.handle_get('/api/drawings','symbol=ETHUSDT',server)[1]['drawings'],[])
            identity.return_value={'role':'user','username':'alice'}
            payload['revision']=1;payload['drawings']=[]
            self.assertEqual(routes.handle_post('/api/drawings',json.dumps(payload),server)[0],200)
            self.assertEqual(routes.handle_get('/api/drawings','symbol=ETHUSDT',server)[1]['drawings'],[])
            server.headers['Origin']='https://other.example'
            self.assertEqual(routes.handle_post('/api/drawings',json.dumps(payload),server)[0],403)
            identity.return_value={'role':'guest'}
            self.assertEqual(routes.handle_get('/api/drawings','symbol=ETHUSDT',server)[0],401)
            self.assertEqual(routes.handle_post('/api/drawings',json.dumps(payload),server)[0],401)
        for invalid in [{'type':'bad'},{**drawing,'anchors':[{'time':float('nan'),'offset':0,'price':1}]},{**drawing,'timeframes':['bad']}]:
            with self.assertRaises(ValueError):routes.validate([invalid])

    def test_rectangle_options_are_preserved_and_validated(self):
        drawing={'type':'rectangle','anchors':[{'time':1,'offset':0,'price':10},{'time':2,'offset':0,'price':20}],
                 'style':{'color':'#123456','fillColor':'#aabbcc','fillEnabled':False,'borderEnabled':False,'midpoint':True}}
        style=routes.validate([drawing])[0]['style']
        self.assertEqual(style['fillColor'],'#aabbcc')
        self.assertFalse(style['fillEnabled']);self.assertFalse(style['borderEnabled']);self.assertTrue(style['midpoint'])
        for key,value in [('fillColor','red'),('fillEnabled',1),('borderEnabled','no'),('midpoint',None)]:
            invalid={**drawing,'style':{**drawing['style'],key:value}}
            with self.assertRaises(ValueError):routes.validate([invalid])
        legacy=routes.validate([{**drawing,'style':{'color':'#123456'}}])[0]['style']
        self.assertTrue(legacy['fillEnabled']);self.assertTrue(legacy['borderEnabled'])
        self.assertFalse(legacy['midpoint']);self.assertEqual(legacy['fillColor'],'#123456')

    def test_drawing_layers_are_validated_and_legacy_defaults_are_preserved(self):
        drawing={'type':'horizontal','anchors':[{'time':1,'offset':0,'price':10}]}
        self.assertNotIn('layer',routes.validate([drawing])[0])
        for layer in ('foreground','background'):
            self.assertEqual(routes.validate([{**drawing,'layer':layer}])[0]['layer'],layer)
        for layer in ('front',None,True):
            with self.assertRaises(ValueError):routes.validate([{**drawing,'layer':layer}])

    def test_profile_opacity_is_persisted_and_rejects_invalid_values(self):
        drawing={'type':'volume_profile','anchors':[{'time':1,'offset':0,'price':2},{'time':2,'offset':0,'price':3}], 'profile':{'fillOpacity':.25}, 'layer':'background'}
        self.assertEqual(routes.validate([drawing])[0]['profile']['fillOpacity'],.25)
        for invalid in (True,-1,1.1,float('nan'),'0.5'):
            drawing['profile']['fillOpacity']=invalid
            with self.assertRaises(ValueError):routes.validate([drawing])

    def test_horizontal_labels_are_preserved_as_plain_text(self):
        drawing=dict(type='horizontal',anchors=[dict(time=123,offset=0,price=100)],label='Support <1> & target',style={'color':'#abcdef'})
        value=routes.validate([drawing])[0]
        self.assertEqual(value['label'],drawing['label'])
        self.assertEqual(value['style']['color'],'#abcdef')
        for label in ['x'*81,'two\nlines',123]:
            with self.assertRaises(ValueError):routes.validate([{**drawing,'label':label}])
        self.assertNotIn('label',routes.validate([{**drawing,'label':''}])[0])
