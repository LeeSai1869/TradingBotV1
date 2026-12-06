import test from 'node:test';
import assert from 'node:assert/strict';
import {ChartPreferences} from '../../Section_11_UI_UX/controls/settings/chart_preferences.js';
test('chart preferences isolate accounts, symbols and timeframes without changing migration baseline',()=>{
 const values=new Map(),storage={getItem:key=>values.get(key),setItem:(key,value)=>values.set(key,value)};
 const baseline={outputs:{rsi:{visible:true}},sessionBreaks:{enabled:false}};
 const p=new ChartPreferences(storage,'alice',baseline),other=new ChartPreferences(storage,'bob',baseline);
 p.write('BTCUSDT','15m',{outputs:{rsi:{visible:false}}});
 assert.equal(p.read('BTCUSDT','15m').outputs.rsi.visible,false);
 for(const value of [p.read('SUIUSDT','15m'),p.read('BTCUSDT','1h'),other.read('BTCUSDT','15m')])assert.equal(value.outputs.rsi.visible,true);
 const inherited=p.read('SUIUSDT','15m');inherited.outputs.rsi.visible=false;
 assert.equal(p.read('SUIUSDT','15m').outputs.rsi.visible,true);
 values.set(p.key('SUIUSDT','15m'),'{broken');assert.deepEqual(p.read('SUIUSDT','15m'),baseline);
 assert.throws(()=>p.write(null,'15m',{}));
 assert.equal(new ChartPreferences(storage,'alice',baseline).read('BTCUSDT','15m').outputs.rsi.visible,false);
});
