import test from 'node:test';
import assert from 'node:assert/strict';
import {parseZoneEvents} from '../../Section_11_UI_UX/overlays/zones/events.js';
import {srSegments} from '../../Section_11_UI_UX/overlays/zones/sr.js';

test('legacy non-finite literals become unavailable without changing quoted strings or IDs',()=>{
 const value=parseZoneEvents('[{"id":"NaN-Infinity","low":NaN,"high":Infinity,"before":{"low":-Infinity},"note":"NaN, \\"Infinity\\""}]');
 assert.equal(value[0].id,'NaN-Infinity');assert.equal(value[0].low,null);assert.equal(value[0].high,null);
 assert.equal(value[0].before.low,null);assert.equal(value[0].note,'NaN, "Infinity"');
 assert.equal(parseZoneEvents('[{"id":"x","low":NaNfoo}]'),null);
 assert.equal(parseZoneEvents('[{"id":"x","low":(globalThis.zoneAttack=1)}]'),null);
 assert.equal(globalThis.zoneAttack,undefined);
 assert.equal(parseZoneEvents(null),null);
 assert.equal(parseZoneEvents('[null]'),null);
});
const row=(i,text)=>({time:i*60,client:{open_time:i*60000,close_time:(i+1)*60000-1},features:{sr_zone_events:text}});
const support={side:'support',low:.0941,high:.0995,institutional:false};
const institutional={side:'support',low:.0764,high:.0787,institutional:true,origin_time:0};
const config={support_zones:{visible:true},resistance_zones:{visible:true},inst_support_zones:{visible:true}};
test('ENA-style bad resistance updates do not truncate valid current or institutional supports',()=>{
 const rows=[row(0,JSON.stringify([{id:'support',...support,before:null},{id:'institutional',...institutional,before:null}])),
  row(1,'[{"id":"bad-resistance","side":"resistance","low":NaN,"high":NaN,"institutional":false}]'),
  row(2,'[]'),row(3,'[{"id":"bad-resistance","low":NaN,"high":NaN}]')];
 const result=srSegments(rows,config,{through:180,zones:{support,institutional}});
 for(const key of ['support_zones','inst_support_zones']){
  const zone=result.find(z=>z.key===key);assert(zone,key);assert.equal(zone.end,180);assert.equal(zone.until,240);
  assert(!zone.truncated&&!zone.invalidated);
 }
 assert(!result.some(z=>z.identity.endsWith('bad-resistance')));
});
test('bad bounds stop only their own previously valid zone and real removals still retire zones',()=>{
 const rows=[row(0,JSON.stringify([{id:'a',...support,before:null},{id:'b',...support,before:null}])),
  row(1,'[{"id":"a","side":"support","low":NaN,"high":NaN}]'),
  row(2,JSON.stringify([{id:'b',removed:true,before:support}])),row(3,'[]')];
 const result=srSegments(rows,config),a=result.find(z=>z.identity==='support_zones:a'),b=result.find(z=>z.identity==='support_zones:b');
 assert(a.truncated);assert(!a.invalidated);assert.equal(a.end,0);
 assert(b.invalidated);assert.equal(b.end,120);
});
