import test from 'node:test';
import assert from 'node:assert/strict';
import {higherOBSegments,enabledOBFrames} from '../../Section_11_UI_UX/overlays/zones/htf_ob.js';
import {normalizeStyles} from '../../Section_11_UI_UX/controls/settings/feature_styles.js';
const zone={id:'x',strict:true,side:'bull',kind:'ob',low:10,high:12,strength:2};
const row=(i,events)=>({time:i*3600,open_time:i*3600000,client:{open_time:i*3600000,close_time:(i+1)*3600000-1},features:{ob_zone_events:JSON.stringify(events)}});
const target=t=>[{time:t,client:{open_time:t*1000,close_time:t*1000+899999}}];
const styles=normalizeStyles({strict_1h_bull_ob_zones:{visible:true},strict_1h_bear_breaker_zones:{visible:true}});
test('new source controls are independent, off by default and only own/lower timeframe',()=>{
 assert.equal(normalizeStyles({}).strict_1h_bull_ob_zones.visible,false);
 assert.deepEqual(enabledOBFrames(styles,'15m'),['1h']);
 assert.deepEqual(enabledOBFrames(styles,'4h'),[]);
 assert.deepEqual(enabledOBFrames(styles,'1h'),['1h']);
});
test('strict order block starts at source close, never source open',()=>{
 const frame={'1h':{bars:[row(0,[zone]),row(1,[])]}};
 assert.equal(higherOBSegments(target(2700),styles,frame,'15m').length,0);
 const items=higherOBSegments(target(7200),styles,frame,'15m');
 assert.equal(items.length,1);assert.equal(items[0].start,3600);assert.equal(items[0].source,'1h');
 assert.equal(items[0].key,'strict_1h_bull_ob_zones');assert.equal(items[0].score,2);
});
test('breaker promotion appears only at promotion close and normal zones are excluded',()=>{
 const breaker={...zone,side:'bear',kind:'breaker',before:zone};
 const frame={'1h':{bars:[row(0,[zone,{...zone,id:'normal',strict:false}]),row(1,[breaker])]}};
 const items=higherOBSegments(target(7200),styles,frame,'15m');
 assert.equal(items.length,2);
 const block=items.find(z=>z.key.includes('_ob_')),brk=items.find(z=>z.key.includes('_breaker_'));
 assert.equal(block.end,7200);assert.equal(block.invalidated,true);assert.equal(brk.start,7200);
});
test('masked source evidence terminates validity; coverage cannot extend indefinitely',()=>{
 const masked=row(1,[]);masked.features={ob_zone_events:null};
 const items=higherOBSegments(target(20000),styles,{'1h':{bars:[row(0,[zone]),masked]}},'15m');
 assert.equal(items[0].truncated,true);assert.equal(items[0].end,3600);
 const active=higherOBSegments(target(20000),styles,{'1h':{bars:[row(0,[zone])]}},'15m');
 assert.equal(active[0].end,7200);
});
test('snapshot seeds a pre-window zone and undoes its later removal',()=>{
 const frame={'1h':{bars:[row(2,[]),row(3,[{id:'x',removed:true,before:zone}])],snapshot:{valid_until:14400,ob_zones:{}}}};
 const items=higherOBSegments(target(15000),styles,frame,'15m');
 assert.equal(items.length,1);assert.equal(items[0].start,10800);assert.equal(items[0].end,14400);assert.equal(items[0].invalidated,true);
});
