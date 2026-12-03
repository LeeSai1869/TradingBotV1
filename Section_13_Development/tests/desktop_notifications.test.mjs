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
