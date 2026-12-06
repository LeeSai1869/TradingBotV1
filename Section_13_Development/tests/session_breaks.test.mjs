import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeSessionBreaks,sessionStarts} from '../../Section_11_UI_UX/overlays/session_breaks/preferences.js';
import {SessionBreaks} from '../../Section_11_UI_UX/overlays/session_breaks/index.js';
const bars=(...values)=>values.map(value=>({time:Date.parse(value)/1000}));
test('daily separators use calendar boundaries including DST and missing candles',()=>{
    const utc=bars('2026-11-30T23:45:00Z','2026-12-01T00:00:00Z','2026-12-01T00:15:00Z');
    assert.deepEqual(sessionStarts(utc),[utc[1].time]);
    const ny=bars('2026-11-01T03:45:00Z','2026-11-01T04:00:00Z','2026-11-02T04:45:00Z','2026-11-02T05:00:00Z');
    assert.deepEqual(sessionStarts(ny,'America/New_York'),[ny[1].time,ny[3].time]);
    const gap=bars('2026-12-01T23:00:00Z','2026-12-03T01:00:00Z');
    assert.deepEqual(sessionStarts(gap),[gap[1].time]);
    assert.deepEqual(normalizeSessionBreaks({enabled:true,timezone:'bad',color:'bad'}),{enabled:true,timezone:'UTC',color:'#64748b'});
});
test('session display is optional, intraday-only and unchanged packets do not repaint',()=>{
    const p=new SessionBreaks();let updates=0;p.attached({chart:{},requestUpdate:()=>updates++});
    const data={symbol:'BTCUSDT',timeframe:'15m',bars:bars('2026-12-01T23:45:00Z','2026-12-02T00:00:00Z')};
    p.set(data,{enabled:true});assert.equal(p.times.length,1);p.set(data,{enabled:true});assert.equal(updates,1);
    p.set({...data,timeframe:'1d'},{enabled:true});assert.equal(p.times.length,0);
    p.set(data,{enabled:false});assert.equal(p.times.length,0);
});
