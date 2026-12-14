import test from 'node:test';
import assert from 'node:assert/strict';
import {levelSnapshot,LEVELS} from '../../Section_11_UI_UX/overlays/chart_liquidity/model.js';
const styles=Object.fromEntries(LEVELS.map(([key])=>[key,{visible:true,color:'#123456',width:2}]));
const row=(time,features={})=>({symbol:'BTCUSDT',interval:'5m',open_time:time,time:time/1000,client:{symbol:'BTCUSDT',interval:'5m',close_time:time+299999,close:100},features:{formula_version:3,...features}});
const data={symbol:'BTCUSDT',timeframe:'5m',bars:[row(0,{prev_high_liquidity:110,prev_low_liquidity:90})]};
test('existing levels retain exact prices and only become available at candle close',()=>{
 const packet=levelSnapshot(data,styles,300001);
 assert.equal(packet.status,'ready');assert.equal(packet.levels.length,2);
 assert.equal(packet.levels[0].price,110);assert.equal(packet.levels[0].availableMs,300000);
 assert.equal(packet.levels[0].timeframe,'5m');assert.equal(packet.levels[0].relative,'above close');
 assert.equal(levelSnapshot(data,styles,299999).levels.length,0);
});
test('missing latest features never resurrect older levels or use a forming candle',()=>{
 const value={...data,bars:[...data.bars,row(300000,{}),{...row(600000,{prev_high_liquidity:999}),provisional:true}]};
 assert.equal(levelSnapshot(value,styles,900000).levels.length,0);
 assert.equal(levelSnapshot({...data,bars:[{...data.bars[0],interval:'4h'}]},styles,900000).status,'Chart identity mismatch');
 assert.equal(levelSnapshot(data,{},900000).status,'disabled');
});
test('invalid values and unversioned feature rows are not plotted',()=>{
 assert.equal(levelSnapshot({...data,bars:[row(0,{prev_high_liquidity:Infinity,prev_low_liquidity:-10})]},styles,900000).levels.length,0);
 assert.equal(levelSnapshot({...data,bars:[row(0,{formula_version:2,prev_high_liquidity:123})]},styles,900000).levels.length,0);
});
test('dense prices retain separate readable labels without changing price positions',async()=>{
 const {labelPositions}=await import('../../Section_11_UI_UX/overlays/chart_liquidity/model.js');
 const points=[195,196,197,198];const placed=labelPositions(points,200);
 assert.deepEqual(points,[195,196,197,198]);assert(placed.at(-1)<=196);assert(placed[0]>=12);
 for(let i=1;i<placed.length;i++)assert(placed[i]-placed[i-1]>=14);
});
test('latest inferred levels are not projected into a historical viewport',async()=>{
 const {InferredLevels}=await import('../../Section_11_UI_UX/overlays/chart_liquidity/index.js');
 const layer=new InferredLevels();let lines=0;
 layer.chart={timeScale:()=>({timeToCoordinate:()=>500,options:()=>({barSpacing:6})})};
 layer.series={priceToCoordinate:()=>50};layer.snapshot={status:'ready',levels:[{price:110,sourceTime:0}]};
 layer.draw({useMediaCoordinateSpace:fn=>fn({mediaSize:{width:100,height:200},context:{beginPath(){lines++;}}})});
 assert.equal(lines,0);
});
