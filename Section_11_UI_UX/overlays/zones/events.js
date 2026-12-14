// Legacy Pine lifecycle text may contain bare NaN/Infinity tokens. Preserve
// every event/ID while marking only those numeric values unavailable. Never eval.
export function parseZoneEvents(text){
 if(typeof text!=='string')return null;
 let value;
 try{value=JSON.parse(text);}catch{
  let cleaned='',quoted=false,escaped=false;
  for(let i=0;i<text.length;){
   const char=text[i];
   if(quoted){cleaned+=char;i++;if(escaped)escaped=false;else if(char==='\\')escaped=true;else if(char==='"')quoted=false;continue;}
   if(char==='"'){quoted=true;cleaned+=char;i++;continue;}
   const token=['-Infinity','Infinity','NaN'].find(token=>text.startsWith(token,i)&&
    (i===0||/[\s:[,]/.test(text[i-1]))&&(i+token.length===text.length||/[\s,}\]]/.test(text[i+token.length])));
   if(token){cleaned+='null';i+=token.length;}else{cleaned+=char;i++;}
  }
  try{value=JSON.parse(cleaned);}catch{return null;}
 }
 if(!Array.isArray(value)||value.some(event=>!event||typeof event!=='object'||Array.isArray(event)||
  !(typeof event.id==='string'&&event.id.length||typeof event.id==='number'&&Number.isFinite(event.id))))return null;
 return value;
}
