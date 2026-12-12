const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const calls=[];
const context={window:{},URLSearchParams,AbortController,setTimeout,clearTimeout,console,
 fetch:(url,{signal})=>new Promise((resolve,reject)=>{calls.push({url,resolve,signal});signal.addEventListener('abort',()=>reject(Object.assign(new Error('aborted'),{name:'AbortError'})));})};
vm.runInNewContext(fs.readFileSync('Section_11_UI_UX/web_root/data_cache.js','utf8'),context);
const cache=context.window.DataCache;cache.liveEnabled=false;
const client={symbol:'BTCUSDT',interval:'5m',open_time:60000,close_time:119999,open:1,high:2,low:1,close:2,volume:1};
const packet={symbol:'BTCUSDT',interval:'5m',storage_epoch:'0:0',bars:[{symbol:'BTCUSDT',interval:'5m',time:60,open_time:60000,client}],next_before:null};
(async()=>{
 const loading=cache.loadInitial('BTCUSDT','5m',null,{pricesFirst:true});
 assert.equal(calls.length,2,'feature read must start before candle preview completes');
 const core=calls.find(c=>c.url.startsWith('/api/bars?')),preview=calls.find(c=>c.url.startsWith('/api/chart_price?'));
 assert.equal(new URL(core.url,'http://localhost').searchParams.get('limit'),'300');
 assert.equal(new URL(core.url,'http://localhost').searchParams.get('defer_analysis'),'1');
 // Keep preview stalled: the full stored page must still display immediately.
 core.resolve({ok:true,json:async()=>packet});
 assert.equal(await Promise.race([loading,new Promise(resolve=>setTimeout(()=>resolve(false),100))]),true);
 assert(preview.signal.aborted);assert.equal(cache.latestBar.open_time,60000);
 for(const call of calls.slice(2))call.resolve({ok:true,json:async()=>packet});
 await new Promise(setImmediate);
 console.log('PASS: stored features and candle preview start concurrently; first page is bounded and analysis deferred');
})().catch(error=>{console.error(error);process.exitCode=1;});
