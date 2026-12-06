/* Shared 2D/3D package illustrations. Geometry here never participates in placement checks. */
(function (LP) {
  'use strict';
  const cache = new WeakMap();
  const silver = '#bbbec3', pin = '#d5b064', dark = '#333840', insulator = '#252b31';

  function describe(item) {
    if (cache.has(item)) return cache.get(item);
    const pads = item.visualPackage?.pads || [], geometry = [];
    const name = [item.label,item.display_name,item.footprint].filter(Boolean).join(' ');
    const partName = item.easyeda.illustration || '';
    const exact = item.visualPackage?.body;
    const w = item.w, h = item.h;
    const block = (x,y,w,h,z,height,color,round=0,angle=0) => {
      if (w > 0 && h > 0 && height > 0) geometry.push({x,y,w,h,z,height,color,round,angle});
    };
    const body = (bw,bh,height,color,round=0) => block(0,0,bw,bh,.06,height,color,round);
    let kind = '包围框';
    if (exact && [exact.w,exact.h,exact.z].every(v => Number.isFinite(v) && v>0)) {
      kind = '尺寸体块';
      block(exact.x||0,exact.y||0,exact.w,exact.h,.05,exact.z,dark,.06,exact.rot||0);
    } else if (/(?:USB|TYPE)[\s_-]*C(?:\b|型)/i.test(name) || partName === 'usb_c') {
      kind = 'USB-C 外壳示意';
      const contacts = pads.filter(p => p.layer !== 12 && /^[AB]\d+$/i.test(p.n));
      const toward = contacts.reduce((a,p) => ({x:a.x+p.x,y:a.y+p.y}),{x:0,y:0});
      // Convention for this illustration: rear contact row is local north.
      const turn = contacts.length && Math.hypot(toward.x,toward.y)>.1
        ? Math.round((Math.atan2(toward.y,toward.x)*180/Math.PI-90)/90)*90 : 0;
      const a = turn*Math.PI/180, sideways = Math.abs(Math.round(turn/90))%2===1;
      const width = (sideways?h:w)*.9, depth = (sideways?w:h)*.86, height = Math.min(3.1,width*.37);
      const shell = (x,y,bw,bh,z,bt,color,r) =>
        block(x*Math.cos(a)-y*Math.sin(a),x*Math.sin(a)+y*Math.cos(a),bw,bh,z,bt,color,r,turn);
      const wall = Math.min(.3,height*.12);
      shell(0,0,width,depth,.06,wall,silver,.2);
      shell(0,depth*.43,width,depth*.14,.06,height,'#707880',.12);
      for (const sign of [-1,1]) shell(sign*(width-wall)/2,0,wall,depth,.06,height,silver,.1);
      shell(0,-depth*.08,width*.76,depth*.73,height*.46,wall,insulator,.15);
      shell(0,depth*.015,width,depth*.97,height-wall,wall,'#c7cbd1',.18);
      for (const sign of [-1,1]) shell(sign*width*.29,depth*.2,width*.10,depth*.13,height+.003,.012,'#646c74',.04);
      shell(0,-depth*.43,width*.82,.13,height+.005,.01,'#e1e3e5',.02);
    } else if ((/排针|针排|P针|pin\s*header/i.test(name) || partName === 'header') && pads.some(p => p.layer===12)) {
      kind = '排针示意';
      const pins = pads.filter(p => p.layer===12);
      body(w*.96,h*.91,1.55,insulator,.14);
      for (const p of pins) {
        const width = Math.min(.64,Math.min(p.w,p.h)*.42);
        block(p.x,p.y,width,width,.07,4.25,pin,.045);
      }
    } else if (pads.length===2 && !item.through && (/^[RC]\d/i.test(item.ref) || item.role==='led')) {
      const [a,b] = pads, dx=b.x-a.x, dy=b.y-a.y;
      const cx=(a.x+b.x)/2, cy=(a.y+b.y)/2, span=Math.hypot(dx,dy);
      const angle = Math.atan2(dy,dx)*180/Math.PI;
      const width = span*1.04, depth = Math.min(w,h,Math.min(a.w,a.h)*1.06);
      const cap = Math.min(width*.18,depth*.32);
      const resistor = /^R/i.test(item.ref), led = item.role==='led';
      kind = led?'贴片发光二极管示意':resistor?'贴片电阻示意':'贴片电容示意';
      const height = Math.max(.16,Math.min(1.4,depth*(resistor?.47:.76)));
      block(cx,cy,width,depth,.05,height,led?'#f0e8c9':resistor?dark:'#bf9b6d',depth*.085,angle);
      for (const sign of [-1,1]) {
        const fraction = span ? (width-cap)/2/span : 0;
        block(cx+sign*dx*fraction,cy+sign*dy*fraction,cap,depth*1.01,.05,height+.012,silver,.015,angle);
      }
      if (led) block(cx,cy,width*.4,depth*.6,height+.05,height*.22,'#d8cf98',.05,angle);
    } else if (item.role==='ldo' && (pads.length===4 || /SOT[- ]?223/i.test(name))) {
      kind = '稳压器示意';
      for (const p of pads) {
        const x=p.x*.83,y=p.y*.83;
        block(x,y,Math.max(p.w*.56,Math.abs(p.x)*.6),Math.max(p.h*.5,Math.abs(p.y)*.35),.06,.24,silver,.025,p.rot||0);
      }
      body(w*.51,h*.86,1.65,dark,.14);
    } else if (item.role!=='other' && item.role!=='connector') {
      kind = '器件本体示意';
      body(w*.72,h*.71,Math.min(2.8,Math.min(w,h)*.5),dark,.12);
    }
    const result = {kind,geometry, height:Math.max(.15,...geometry.map(g => g.z+g.height))};
    cache.set(item,result);
    return result;
  }

  function draw(ctx, item) {
    for (const g of describe(item).geometry) {
      ctx.save(); ctx.translate(g.x,g.y); ctx.rotate(g.angle*Math.PI/180);
      const r = Math.min(g.round,g.w/2,g.h/2);
      ctx.beginPath(); ctx.roundRect(-g.w/2,-g.h/2,g.w,g.h,r);
      ctx.fillStyle = g.color; ctx.fill();
      const glint = ctx.createLinearGradient(0,-g.h/2,0,g.h/2);
      glint.addColorStop(0,'rgba(0,0,0,.17)'); glint.addColorStop(.6,'rgba(255,255,255,.035)'); glint.addColorStop(1,'rgba(255,255,255,.23)');
      ctx.fillStyle=glint; ctx.fill(); ctx.restore();
    }
  }

  function addModels(renderer, group, item) {
    for (const g of describe(item).geometry) {
      const radius = Math.min(g.round,g.w*.25,g.h*.25,g.height*.3);
      const geo = radius>.012 ? renderer.rbox(g.w,g.h,g.height,radius) : renderer.box(g.w,g.h,g.height);
      const metal = ['#bbbec3','#d5b064','#c7cbd1','#e1e3e5'].includes(g.color);
      const mat = renderer.std(g.color,metal?{metalness:.38,roughness:.37}:{roughness:.65});
      const mesh = renderer.meshOf(geo,mat,g.x,g.z,-g.y);
      mesh.rotation.y = g.angle*Math.PI/180; group.add(mesh);
    }
  }
  LP.packages = {describe,draw,addModels};
})(globalThis.LP = globalThis.LP || {});
