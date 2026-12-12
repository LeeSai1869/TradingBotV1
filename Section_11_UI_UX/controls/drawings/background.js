// Native bottom-layer primitive: background drawings really sit behind candles.
// Geometry comes from the same drawing projection as the SVG editor.
export class DrawingBackground {
    constructor(){this.shapes=[];this.signature='';}
    attached({requestUpdate}){this.requestUpdate=requestUpdate;}
    detached(){this.requestUpdate=null;}
    paneViews(){return [this];}
    renderer(){return this;}
    zOrder(){return 'bottom';}
    setShapes(shapes){
        const signature=JSON.stringify(shapes);
        if(signature===this.signature)return;
        this.signature=signature;this.shapes=shapes;this.requestUpdate?.();
    }
    draw(target){
        target.useMediaCoordinateSpace(({context:c})=>{
            for(const {tag,attrs:a,text} of this.shapes){
                c.save();
                if(tag==='line'){
                    c.strokeStyle=a.stroke;c.lineWidth=a['stroke-width']||2;
                    c.setLineDash(String(a['stroke-dasharray']||'').split(/\s+/).filter(Boolean).map(Number));
                    c.beginPath();c.moveTo(a.x1,a.y1);c.lineTo(a.x2,a.y2);c.stroke();
                }else if(tag==='rect'&&a.fill!=='none'){
                    c.fillStyle=a.fill;c.globalAlpha=a['fill-opacity']??1;
                    c.fillRect(a.x,a.y,a.width,a.height);
                }else if(tag==='text'){
                    c.fillStyle=a.fill;c.textAlign=a['text-anchor']==='end'?'right':a['text-anchor']==='middle'?'center':'left';c.font=`${a['font-size']||11}px sans-serif`;c.fillText(text||'',a.x,a.y);
                }
                c.restore();
            }
        });
    }
}
