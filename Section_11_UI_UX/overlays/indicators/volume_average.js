// Optional chart-only SMA; stored volume_ma and strategy inputs are unchanged.
export function volumeAverages(bars,period){
    const result=new Map(),queue=[];let sum=0,previous;
    for(const bar of bars){
        const volume=bar.client?.volume;
        if(previous&&Number.isFinite(previous.client?.close_time)&&bar.open_time!==previous.client.close_time+1){queue.length=0;sum=0;}
        if(!Number.isFinite(volume)||volume<0){queue.length=0;sum=0;result.set(bar.time,null);previous=bar;continue;}
        queue.push(volume);sum+=volume;if(queue.length>period)sum-=queue.shift();
        result.set(bar.time,queue.length===period?sum/period:null);previous=bar;
    }
    return result;
}
