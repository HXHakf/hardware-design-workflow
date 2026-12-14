const $=id=>document.getElementById(id);
const select=selector=>[...document.querySelectorAll(selector)];
const lang=new URLSearchParams(location.search).get('lang');
let en=lang?lang==='en':!navigator.language.startsWith('zh');
const tr=(zh,english)=>en?english:zh;
let board,mode='all',view='iso',spin=false,zoom=1,panX=0,panY=0;
const presets={top:[0,0,0,0],iso:[-.62,-.18,.35,0],bottom:[0,Math.PI,0,0],split:[-1.04,0,.31,1]};
let pose=presets.iso.slice(),anim=0,last;
const stage=$('stage');
const modes={
 all:[['全板走线','Board overview'],['ESP32-S3 主控，单节锂电和四节 AAA 两种装配方案。选择网络，查看它在两层间的路径。','One ESP32-S3 board, two battery options. Select a circuit to follow its routing across both copper layers.'],[]],
 web:[['联网版 · 单节锂电','Web · Single Li-ion cell'],['装 U10 充电器和 U7 升降压支路，R130 将输出接到常供电网络。R132 留空。','Fit U10 and U7. R130 links the buck-boost output to the always-on rail. Leave R132 open.'],['SYS_IN','WEB_3V3','3V3_AON']],
 tf:[['离线版 · 四节 AAA','TF · Four AAA cells'],['U11 降压，R132 接入常供电网络。R130 与锂电充电器 U10 均不贴。','U11 steps down the input. Fit R132 to feed the controller. Omit R130 and charger U10.'],['SYS_IN','TF_3V3','3V3_AON']],
 clock:[['屏幕与 TF 时钟','Display and TF clocks'],['黄色从 U1 的 6 脚引出，绿色从 8 脚引出。两条网络各有两个过孔。','Gold starts at U1 pin 6. Mint starts at pin 8. Each clock net uses two vias.'],['EPD_SCLK','SD_SCLK']],
 usb:[['USB 下载通路','USB programming'],['D+ 经过 R83，D− 经过 R82。两种装配均保留 U6。注意比较串联电阻两侧的走线。','D+ crosses R83, D− crosses R82. Both builds keep U6. Compare the traces on both sides of the series resistors.'],['USB_DP_CONN','USB_DP_MCU','USB_DM_CONN','USB_DM_MCU']]
};
const colors=['#ffca70','#67f1c9','#a2baff'];
const labels=select('[data-en]').map(e=>[e,e.textContent]);
const data=await fetch('lab/metrics.json').then(r=>r.json());

function info(){
  document.documentElement.lang=en?'en':'zh-CN';
  $('language').textContent=tr('EN','中文');
  labels.forEach(([e,t])=>{e.textContent=tr(t,e.dataset.en)});
  const [heading,copy,nets]=modes[mode];
  $('headline').textContent=heading[+en];
  $('explain').textContent=copy[+en];
  const facts=mode==='all'?[[133,tr('器件','parts')],[410,tr('焊盘','pads')],[1259,tr('直线段','segments')],[232,tr('过孔','vias')]]:
    [[nets.reduce((n,k)=>n+data[k].segments.reduce((a,b)=>a+b),0),tr('所选直线段','segments')],[nets.reduce((n,k)=>n+data[k].vias,0),tr('所选过孔','vias')]];
  $('facts').innerHTML=facts.map(([v,k])=>'<div><strong>'+v+'</strong><small>'+k+'</small></div>').join('');
  $('readout').textContent=mode==='all'?tr('PCB1 · 双层板','PCB1 · TWO LAYERS'):tr('直线长度 / 线宽','TRACK LENGTH / WIDTH');
  $('metrics').replaceChildren();
  if(!nets.length)$('metrics').textContent='66.167 × 53.467 mm';
  for(const [i,key] of nets.entries()){
    const m=data[key], el=document.createElement('div');
    const color=colors[mode==='usb'?Math.floor(i/2):i];
    el.className='metric';
    const max=Math.max(...nets.map(k=>data[k].totalMm));
    el.innerHTML='<span>'+m.totalMm.toFixed(3)+' mm</span>'+key+
      '<div class="bar"><i style="background:'+color+';width:'+100*m.totalMm/max+'%"></i></div>'+
      '<small>'+m.widthsMil.join('/')+' mil · '+tr('顶 / 底 ','T / B ')+m.segments.join(' / ')+tr(' 段',' tracks')+'</small>';
    $('metrics').appendChild(el);
  }
  $('note').textContent=tr('按 PCB1 快照统计，长度不含过孔和焊盘。为方便读图省略铺铜，板厚与层间距为示意。','PCB1 geometry excludes vias and pads from lengths. Pours omitted. Thickness and layer gaps are illustrative.');
  select('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===mode));
  $('spin').textContent=spin?tr('暂停','Pause'):tr('旋转','Orbit');
}
function draw(){
  if(board)board.draw({x:pose[0],y:pose[1],z:pose[2],split:pose[3],zoom,mode,panX,panY});
  else $('fallback').src='images/'+(mode==='all'?(view==='bottom'?'bottom':'top'):'net-'+mode)+'.webp';
}
function setSpin(value){
  spin=value;last=0;
  $('spin').setAttribute('aria-pressed',value);
  $('spin').textContent=value?tr('暂停','Pause'):tr('旋转','Orbit');
  if(value){
    const tick=t=>{
      if(!spin)return;
      if(last)pose[1]+=Math.min(45,t-last)*.00065;
      last=t;draw();anim=requestAnimationFrame(tick);
    };
    cancelAnimationFrame(anim);anim=requestAnimationFrame(tick);
  }
}
function stop(){cancelAnimationFrame(anim);setSpin(false)}
function preset(key){
  stop();view=key;zoom=1;panX=panY=0;zoomBy(1);
  select('[data-view]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.view===key));
  const from=pose.slice(),to=presets[key],start=performance.now();
  from[1]-=Math.round((from[1]-to[1])/(2*Math.PI))*2*Math.PI;
  const move=t=>{
    const u=matchMedia('(prefers-reduced-motion: reduce)').matches?1:Math.min(1,(t-start)/590);
    pose=from.map((a,i)=>a+(to[i]-a)*u*u*(3-2*u));draw();
    if(u<1)anim=requestAnimationFrame(move)
  };
  anim=requestAnimationFrame(move);
}
function zoomBy(factor){
  zoom=Math.max(.6,Math.min(4,zoom*factor));
  if(zoom<=1)panX=panY=0;
  $('help').textContent=zoom>1?tr('拖动平移 · 双击复位','Drag to pan · Double-click to reset'):tr('拖动旋转 · 滚轮缩放','Drag to orbit · Scroll to zoom');
  draw();
}
select('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;info();draw()});
select('[data-view]').forEach(b=>b.onclick=()=>preset(b.dataset.view));
$('language').onclick=()=>{en=!en;info();zoomBy(1)};
$('spin').onclick=()=>setSpin(!spin);
$('plus').onclick=()=>zoomBy(1.25);
$('minus').onclick=()=>zoomBy(.8);
$('reset').onclick=stage.ondblclick=()=>preset('iso');
stage.addEventListener('wheel',e=>{if(!board)return;e.preventDefault();zoomBy(Math.exp(-e.deltaY*.0018))},{passive:false});
let drag;
stage.onpointerdown=e=>{if(!board)return;stop();stage.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY]};
stage.onpointermove=e=>{
  if(!drag)return;
  const dx=e.clientX-drag[0],dy=e.clientY-drag[1];
  drag=[e.clientX,e.clientY];
  if(zoom>1){
    const limit=(v,n)=>Math.max(-n/2,Math.min(n/2,v));
    panX=limit(panX+dx,stage.clientWidth);panY=limit(panY+dy,stage.clientHeight);
  }else{
    pose[1]+=dx*.009;pose[0]=Math.max(-1.45,Math.min(1.45,pose[0]+dy*.009));
    select('[data-view]').forEach(b=>b.setAttribute('aria-pressed',false));
  }
  draw();
};
stage.onlostpointercapture=()=>drag=null;
info();
try{
  const {createBoard}=await import('./board.js');
  board=await createBoard(stage);
  await board.ready;
  $('fallback').hidden=true;
  preset('iso');new ResizeObserver(draw).observe(stage);
}catch(error){
  console.warn(error);
  board=null;
  stage.querySelector('canvas')?.remove();
  $('fallback').hidden=false;

  document.querySelector('.tools').style.display=document.querySelector('.foot').style.display='none';
  stage.style.touchAction='auto';
  stage.ondblclick=null;
  const link=document.createElement('a');
  link.href='explore.html';
  link.appendChild($('fallback'));
  stage.appendChild(link);
  draw();
}
