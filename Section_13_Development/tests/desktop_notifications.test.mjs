import test from 'node:test';
import assert from 'node:assert/strict';
import {desktopPermission,requestDesktopPermission,sendDesktopNotification} from '../../Section_11_UI_UX/controls/alerts/desktop_notifications.js';
test('native delivery works without browser Notification API and uses native permission',async()=>{
 const calls=[];
 globalThis.window={__TAURI__:{core:{invoke:async(name,args)=>{calls.push([name,args]);return name.endsWith('is_permission_granted')?true:undefined;}}}};
 const old=globalThis.Notification;delete globalThis.Notification;
 try{
  assert.equal(await desktopPermission(),'granted');
  await sendDesktopNotification({title:'DI',lines:['DI− crossed below 25.']},{seq:1},()=>{});
  assert.equal(calls.at(-1)[0],'plugin:notification|notify');
  assert.equal(calls.at(-1)[1].options.body,'DI− crossed below 25.');
 }finally{delete globalThis.window;globalThis.Notification=old;}
});
test('permission requests happen explicitly; denied delivery is surfaced',async()=>{
 const calls=[];
 globalThis.window={__TAURI__:{core:{invoke:async name=>{calls.push(name);return name.endsWith('is_permission_granted')?false:'granted';}}}};
 try{
  await assert.rejects(sendDesktopNotification({title:'DI',lines:[]},{seq:1},()=>{}),/not permitted/);
  assert.ok(!calls.some(name=>name.endsWith('request_permission')));
  assert.equal(await requestDesktopPermission(),'granted');
  assert.ok(calls.some(name=>name.endsWith('request_permission')));
 }finally{delete globalThis.window;}
});
test('WebKit enrollment is explicit and background delivery is not duplicated by the chart',async()=>{
 const oldFetch=globalThis.fetch,oldLocation=globalThis.location,oldNotification=globalThis.Notification;
 const calls=[];let enabled=false;
 globalThis.window={};globalThis.location={hostname:'127.0.0.1'};delete globalThis.Notification;
 globalThis.fetch=async(path,options={})=>{
  calls.push([path,options.method||'GET']);
  if(path==='/api/desktop/enable'){enabled=true;return {ok:true,json:async()=>({permission:'granted',enabled:true})};}
  if(path==='/api/desktop/test')return {ok:true,json:async()=>({accepted:true})};
  return {ok:true,json:async()=>({available:true,enabled,permission:enabled?'granted':'default'})};
 };
 try{
  assert.equal(await desktopPermission(),'default');
  assert.equal(calls.filter(c=>c[1]==='POST').length,0);
  assert.equal(await requestDesktopPermission(),'granted');
  const result=await sendDesktopNotification({title:'Signal',lines:['Stored event']},{seq:2},()=>{});
  assert.equal(result.queued_by,'background desktop worker');
  assert.deepEqual(calls.filter(c=>c[1]==='POST').map(c=>c[0]),['/api/desktop/enable']);
 }finally{globalThis.fetch=oldFetch;globalThis.location=oldLocation;globalThis.Notification=oldNotification;delete globalThis.window;}
});
