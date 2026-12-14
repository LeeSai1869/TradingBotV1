import test from 'node:test';
import assert from 'node:assert/strict';
import {AccountPreferenceStorage} from '../../Section_11_UI_UX/controls/settings/account_preferences.js';
import {ChartPreferences} from '../../Section_11_UI_UX/controls/settings/chart_preferences.js';
function memory(){const values=new Map();return {get length(){return values.size;},key:i=>[...values.keys()][i],getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)};}
function server(){
 const accounts=new Map(),posts=[];
 return {accounts,posts,request:account=>async(path,options={})=>{
  assert.equal(path,'/api/chart_preferences');
  if(!accounts.has(account))accounts.set(account,new Map());const data=accounts.get(account);
  let metadata=null;
  if(options.method==='POST'){
   const row=JSON.parse(options.body);posts.push([account,row]);
   const id=JSON.stringify([row.scope,row.symbol,row.timeframe]);
   if(row.remove)data.delete(id);else {row.revision=posts.filter(([owner])=>owner===account).length;data.set(id,row);metadata={revision:row.revision,apply_to_all:row.apply_to_all===true};}
  }
  return {ok:true,json:async()=>({preferences:[...data.values()],metadata})};
 }};
}
test('fresh browser contexts restore account scopes, workspace and feature removals',async()=>{
 const api=server(),store=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 const prefs=new ChartPreferences(store,'alice',{ema:true});
 await prefs.write('BTCUSDT','15m',{ema:false});await store.remember('BTCUSDT','15m');
 const restored=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 const p=new ChartPreferences(restored,'alice',{ema:true});
 assert.equal(p.read('BTCUSDT','15m').ema,false);assert.equal(p.read('SUIUSDT','15m').ema,true);
 assert.deepEqual(restored.workspace(),{symbol:'BTCUSDT',timeframe:'15m'});
 const bob=await new AccountPreferenceStorage(memory(),'bob',api.request('bob')).load();
 assert.equal(new ChartPreferences(bob,'bob',{ema:true}).read('BTCUSDT','15m').ema,true);
});
test('account persistence works even when browser storage is unavailable',async()=>{
 const api=server(),store=await new AccountPreferenceStorage(null,'alice',api.request('alice')).load();
 await new ChartPreferences(store,'alice',{}).write('BTCUSDT','15m',{ema:false});
 const restored=await new AccountPreferenceStorage(null,'alice',api.request('alice')).load();
 assert.equal(new ChartPreferences(restored,'alice',{}).read('BTCUSDT','15m').ema,false);
 assert.equal(restored.loadError,null);
});
test('migration imports only this account and keeps existing server saves stronger',async()=>{
 const api=server(),local=memory();
 const a=new ChartPreferences(local,'alice',{}),b=new ChartPreferences(local,'bob',{});
 a.write('BTCUSDT','15m',{source:'local'});a.write('SUIUSDT','5m',{source:'local SUI'});b.write('BTCUSDT','15m',{source:'bob'});
 const first=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 await new ChartPreferences(first,'alice',{}).write('BTCUSDT','15m',{source:'server'});
 api.posts.length=0;
 const restored=await new AccountPreferenceStorage(local,'alice',api.request('alice')).load();
 const prefs=new ChartPreferences(restored,'alice',{});
 assert.equal(prefs.read('BTCUSDT','15m').source,'server');assert.equal(prefs.read('SUIUSDT','5m').source,'local SUI');
 assert.equal(api.posts.length,1);assert.equal(api.posts[0][0],'alice');
 assert.equal(local.getItem('tradingbot.chart-settings.server-migrated.v1:alice'),'true');
});
test('removed server scopes are not resurrected from a migrated stale browser cache',async()=>{
 const api=server(),local=memory();const store=await new AccountPreferenceStorage(local,'alice',api.request('alice')).load();
 const prefs=new ChartPreferences(store,'alice',{});await prefs.write('BTCUSDT','15m',{ema:false});
 api.accounts.get('alice').clear();api.posts.length=0;
 const reloaded=await new AccountPreferenceStorage(local,'alice',api.request('alice')).load();
 assert.equal(reloaded.getItem(prefs.key('BTCUSDT','15m')),null);assert.equal(api.posts.length,0);
});
test('rapid display writes commit in order and save errors reach the caller',async()=>{
 const api=server(),store=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 const prefs=new ChartPreferences(store,'alice',{});
 await Promise.all([prefs.write('BTCUSDT','15m',{ema:false}),prefs.write('BTCUSDT','15m',{ema:true})]);
 const restored=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 assert.equal(new ChartPreferences(restored,'alice',{}).read('BTCUSDT','15m').ema,true);
 store.request=async()=>({ok:false});await assert.rejects(prefs.write('BTCUSDT','15m',{}),/could not be saved/);
 store.request=api.request('alice');await prefs.remove('BTCUSDT','15m');
 assert.equal(api.accounts.get('alice').size,0);
});
test('a failed account load cannot overwrite existing server preferences with defaults',async()=>{
 const api=server(),request=api.request('alice');
 const first=await new AccountPreferenceStorage(memory(),'alice',request).load();
 await new ChartPreferences(first,'alice',{}).write('BTCUSDT','15m',{ema:false});
 const failed=await new AccountPreferenceStorage(memory(),'alice',async()=>({ok:false})).load();
 assert.ok(failed.loadError);failed.request=request;
 await assert.rejects(new ChartPreferences(failed,'alice',{}).write('BTCUSDT','15m',{ema:true}),/Load saved account settings/);
 const restored=await new AccountPreferenceStorage(memory(),'alice',request).load();
 assert.equal(new ChartPreferences(restored,'alice',{}).read('BTCUSDT','15m').ema,false);
});
test('account-wide removed features survive remembering another timeframe and a fresh context',async()=>{
 const api=server(),request=api.request('alice');
 const store=await new AccountPreferenceStorage(memory(),'alice',request).load();
 await store.remember('BTCUSDT','5m');await store.setRemovedFeatures(new Set(['ADX']));
 await store.remember('BTCUSDT','4h');
 const restored=await new AccountPreferenceStorage(memory(),'alice',request).load();
 assert.deepEqual(restored.workspace(),{symbol:'BTCUSDT',timeframe:'4h',removedFeatures:['ADX']});
 assert.equal((await new AccountPreferenceStorage(memory(),'bob',api.request('bob')).load()).workspace(),null);
});
test('all-chart default supersedes older overrides without deleting them and survives fresh storage',async()=>{
 const api=server(),store=await new AccountPreferenceStorage(memory(),'alice',api.request('alice')).load();
 const p=new ChartPreferences(store,'alice',{});
 await p.write('BTCUSDT','5m',{color:'old chart'});
 await p.write('SUIUSDT','15m',{color:'old coin'},'coin');
 await p.write('BTCUSDT','5m',{color:'new default'},'default');
 for(const [s,t] of [['BTCUSDT','5m'],['SUIUSDT','15m'],['ETHUSDT','4h']])assert.equal(p.read(s,t).color,'new default');
 assert.equal(JSON.parse(store.getItem(p.key('BTCUSDT','5m'))).color,'old chart','old preferences must remain intact');
 const fresh=await new AccountPreferenceStorage(null,'alice',api.request('alice')).load(),restored=new ChartPreferences(fresh,'alice',{});
 assert.equal(restored.read('BTCUSDT','5m').color,'new default');
 await restored.write('BTCUSDT','5m',{color:'later explicit customization'});
 assert.equal(restored.read('BTCUSDT','5m').color,'later explicit customization');
 assert.equal(restored.read('SUIUSDT','15m').color,'new default');
});
test('account visibility survives a native app restart without browser storage',async()=>{
 const api=server(),store=await new AccountPreferenceStorage(null,'alice',api.request('alice')).load();
 await store.remember('BTCUSDT','5m');await store.setVisibility({hidden:new Set(['EMA']),removed:new Set(['ADX']),hud:false});
 await store.remember('SUIUSDT','4h');
 const fresh=await new AccountPreferenceStorage(null,'alice',api.request('alice')).load();
 assert.deepEqual(fresh.workspace(),{symbol:'SUIUSDT',timeframe:'4h',hiddenFeatures:['EMA'],removedFeatures:['ADX'],hudVisible:false});
});
