export const TOOLS={line:2,rectangle:2,horizontal:1,retracement:2,extension:3,volume_profile:2};
export const RETRACEMENTS=[0,.236,.382,.5,.618,.786,1];
export const EXTENSIONS=[0,.618,1,1.272,1.618,2,2.618];
export function fibLevels(type,points){
    const [a,b,c]=points;
    return (type==='extension'?EXTENSIONS:RETRACEMENTS).map(ratio=>({ratio,
        price:type==='extension'?c.price+(b.price-a.price)*ratio:b.price+(a.price-b.price)*ratio}));
}
export function normalizeDrawings(value){
    return Array.isArray(value)?value.filter(d=>TOOLS[d?.type] && Array.isArray(d.anchors) && d.anchors.length===TOOLS[d.type] &&
        d.anchors.every(a=>a && Number.isFinite(a.time) && Number.isFinite(a.offset) && Math.abs(a.offset)<10000 && Number.isFinite(a.price)))
        .slice(-500).map(d=>({type:d.type,anchors:d.anchors.map(a=>({time:a.time,offset:a.offset,price:a.price}))})):[];
}

export function hitDrawing(regions,x,y){
    for(let i=regions.length-1;i>=0;i--){
        const r=regions[i];
        if(r.rect){if(x>=r.rect[0]&&x<=r.rect[2]&&y>=r.rect[1]&&y<=r.rect[3])return r.index;}
        else{
            const dx=r.b.x-r.a.x,dy=r.b.y-r.a.y,den=dx*dx+dy*dy;
            const t=den?Math.max(0,Math.min(1,((x-r.a.x)*dx+(y-r.a.y)*dy)/den)):0;
            if(Math.hypot(x-r.a.x-t*dx,y-r.a.y-t*dy)<=7)return r.index;
        }
    }
    return -1;
}
