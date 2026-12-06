import test from 'node:test';
import assert from 'node:assert/strict';
import {volumeAverages} from '../../Section_11_UI_UX/overlays/indicators/volume_average.js';
import {normalizeStyles} from '../../Section_11_UI_UX/controls/settings/feature_styles.js';
const bars=values=>values.map((volume,i)=>({time:i*60,open_time:i*60000,client:{volume,close_time:(i+1)*60000-1}}));
test('chart SMA warms up, updates on the current candle, and restarts after invalid bars or gaps',()=>{
 assert.deepEqual([...volumeAverages(bars([1,2,3,4]),3).values()],[null,null,2,3]);
 assert.deepEqual([...volumeAverages(bars([1,2,6]),3).values()],[null,null,3]);
 assert.deepEqual([...volumeAverages(bars([1,null,3,4,5]),3).values()],[null,null,null,null,4]);
 const gap=bars([1,2,3,4]);gap[2].open_time+=60000;
 assert.equal(volumeAverages(gap,3).get(120),null);
});
test('USDT line is opt-in; saved explicit visibility and chart-average period are preserved',()=>{
 assert.equal(normalizeStyles({volume:{visible:true}}).volume_usdt.visible,false);
 const result=normalizeStyles({volume_usdt:{visible:true},volume_ma:{source:'chart',period:7}});
 assert.equal(result.volume_usdt.visible,true);assert.equal(result.volume_ma.period,7);assert.equal(result.volume_ma.source,'chart');
 assert.equal(normalizeStyles({volume_ma:{period:0}}).volume_ma.period,20);
});
