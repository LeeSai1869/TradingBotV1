import test from 'node:test';
import assert from 'node:assert/strict';
import {DrawingBackground} from '../../Section_11_UI_UX/controls/drawings/background.js';
test('background geometry renders on the native bottom layer without pointer surfaces',()=>{
    const primitive=new DrawingBackground();let invalidations=0;
    primitive.attached({requestUpdate:()=>invalidations++});
    const shapes=[{tag:'rect',attrs:{x:1,y:2,width:3,height:4,fill:'#ff0000','fill-opacity':.4}},
        {tag:'line',attrs:{x1:1,y1:2,x2:4,y2:6,stroke:'#fff','stroke-width':2,'stroke-dasharray':'8 5'}},
        {tag:'text',attrs:{x:1,y:2,fill:'#fff'},text:'50%'}];
    primitive.setShapes(shapes);primitive.setShapes(structuredClone(shapes));
    assert.equal(primitive.zOrder(),'bottom');assert.equal(invalidations,1,'unchanged geometry must not repaint');
    const calls=[];
    const context={save(){},restore(){},fillRect(...args){calls.push(['fillRect',...args]);},setLineDash(v){calls.push(['dash',...v]);},beginPath(){},moveTo(){},lineTo(){},stroke(){calls.push(['stroke']);},fillText(t){calls.push(['text',t]);}};
    primitive.draw({useMediaCoordinateSpace:fn=>fn({context})});
    assert.deepEqual(calls,[['fillRect',1,2,3,4],['dash',8,5],['stroke'],['text','50%']]);
    primitive.setShapes([]);assert.equal(invalidations,2);
    primitive.detached();primitive.setShapes(shapes);assert.equal(invalidations,2);
});
