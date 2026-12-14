// Existing closed-candle measurements only; no order/stop quantities are inferred.
export const LEVELS=[
 ['chart_liquidity_prior_high','prev_high_liquidity','Prior-window high','high'],
 ['chart_liquidity_prior_low','prev_low_liquidity','Prior-window low','low'],
 ['chart_liquidity_internal_high','internal_high_liquidity','Internal high','high'],
 ['chart_liquidity_internal_low','internal_low_liquidity','Internal low','low'],
 ['chart_liquidity_external_high','external_high_liquidity','External high','high'],
 ['chart_liquidity_external_low','external_low_liquidity','External low','low'],
];
const finite=value=>typeof value==='number'&&Number.isFinite(value);
export function levelSnapshot(data,styles,now=Date.now()){
 const enabled=LEVELS.filter(([key])=>styles[key]?.visible);
 if(!enabled.length)return {status:'disabled',levels:[]};
 const bars=(data.bars||[]).filter(bar=>!bar.provisional&&finite(bar.client?.close_time)&&bar.client.close_time<now);
 const bar=bars.at(-1);
 if(!bar)return {status:'Waiting for a closed candle',levels:[]};
 if((bar.symbol??bar.client.symbol)!==data.symbol||(bar.interval??bar.client.interval)!==data.timeframe)return {status:'Chart identity mismatch',levels:[]};
 if(bar.features?.formula_version!==3)return {status:'Waiting for current stored features',levels:[]};
 const levels=[];
 for(const [key,field,label,side] of enabled){
  const price=bar.features[field];if(!finite(price)||price<=0)continue;
  levels.push({key,field,label,side,price,color:styles[key].color,width:styles[key].width||1,style:styles[key].style??2,
   sourceTime:bar.time,availableMs:bar.client.close_time+1,timeframe:data.timeframe,
   relative:price===bar.client.close?'at close':price>bar.client.close?'above close':'below close'});
 }
 return {status:levels.length?'ready':'Stored liquidity levels unavailable',levels,missing:enabled.length-levels.length,availableMs:bar.client.close_time+1};
}

export function labelPositions(points,height){
 const floor=12,ceiling=Math.max(floor,height-4),gap=Math.min(14,(ceiling-floor)/Math.max(1,points.length-1));
 const positions=points.map(y=>Math.max(floor,Math.min(ceiling,y-4)));
 for(let i=1;i<positions.length;i++)positions[i]=Math.max(positions[i],positions[i-1]+gap);
 for(let i=positions.length-1;i>=0;i--)positions[i]=Math.min(positions[i],i===positions.length-1?ceiling:positions[i+1]-gap);
 return positions;
}
