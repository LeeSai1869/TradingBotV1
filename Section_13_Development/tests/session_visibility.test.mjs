import test from 'node:test';
import assert from 'node:assert/strict';
import {SessionVisibility} from '../../Section_11_UI_UX/controls/settings/session_visibility.js';
import {migrateStyles} from '../../Section_11_UI_UX/controls/settings/feature_styles.js';
test('session hide survives timeframe/symbol restores without altering selected outputs or styles',()=>{
 const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
 const base={outputs:migrateStyles(),hiddenFeatures:{},ema:true,hud:{visible:true}};
 base.outputs.ema50.visible=true;base.outputs.ema50.color='#123abc';
 const visibility=new SessionVisibility(storage,'alice');visibility.change('EMA','hide');visibility.setHud(false);
 for(const frame of ['5m','15m','4h']){
  const view=visibility.apply(base);assert.equal(view.outputs.ema50.visible,false);assert.equal(view.hud.visible,false);
  assert.equal(base.outputs.ema50.visible,true);assert.equal(base.hud.visible,true);
 }
 const restored=new SessionVisibility(storage,'alice');assert.equal(restored.apply(base).outputs.ema50.visible,false);
 assert.equal(new SessionVisibility(storage,'bob').apply(base).outputs.ema50.visible,true);
 restored.change('EMA','show');assert.equal(restored.apply(base).outputs.ema50.visible,true);
 assert.equal(restored.apply(base).outputs.ema50.color,'#123abc');
});
test('removed features override another timeframe until explicitly re-enabled',()=>{
 const state=new SessionVisibility();const base={outputs:migrateStyles(),hiddenFeatures:{},hud:{visible:true}};
 base.outputs.adx.visible=true;state.change('ADX','remove');
 assert.equal(state.apply(base).outputs.adx.visible,false);
 assert.equal(base.outputs.adx.visible,true);
 assert(!state.apply(base).hiddenFeatures.ADX,'removed features do not retain a hidden legend row');
 state.change('ADX','show');assert.equal(state.apply(base).outputs.adx.visible,true);
});
