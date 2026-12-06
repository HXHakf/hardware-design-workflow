/* Native printed text extents use board coordinates, including the bottom-side mirror. */
(function (LP) {
  'use strict';
  const G = LP.geometry;

  function placedText(item, part, pose) {
    if (!item.ref) return item;
    if (!part?.sourcePose || !pose) return null;
    const source = part.sourcePose, r = item.rect, center = G.center(r);
    const turns = ((Math.round((pose.rot - source.rot) / 90) % 4) + 4) % 4;
    const dx = center.x - source.x, dy = center.y - source.y;
    const [x,y] = [[dx,dy],[-dy,dx],[-dx,-dy],[dy,-dx]][turns];
    const w = G.width(r), h = G.height(r);
    return {...item, rect:G.rectFromCenter(pose.x+x, pose.y+y, turns%2 ? h : w, turns%2 ? w : h)};
  }

  function placed(p, ref, pose, include) {
    const parts = new Map(p.parts.map(part => [part.ref, part]));
    const items = [];
    for (const item of p.board.silk?.items || []) {
      if (item.ref && include && !include(item.ref)) continue;
      const part = parts.get(item.ref);
      const text = placedText(item, part, ref && item.ref === ref ? pose : part?.placed);
      if (text) items.push(text);
    }
    return items;
  }

  function collides(a,b) { return a.side === b.side && G.overlaps(a.rect,b.rect); }

  function hit(p, part, pose, include) {
    if (!p.board.silk?.items.some(item => item.ref === part.ref)) return null;
    const items = placed(p,part.ref,pose,include);
    for (const a of items) {
      if (a.ref !== part.ref) continue;
      const b = items.find(b => b.id !== a.id && collides(a,b));
      if (b) return {reason:'silk', with:a.label+' / '+b.label};
    }
    return null;
  }

  function issues(p) {
    const items = placed(p);
    const found = [];
    for (let i=0; i<items.length; i++) {
      const a = items[i];
      for (let j=i+1; j<items.length; j++) {
        const b = items[j];
        if (!collides(a,b)) continue;
        found.push({id:'silk:'+JSON.stringify([a.id,b.id]), rule:'silk', severity:'P0', check:'丝印文字',
          refs:[...new Set([a.ref,b.ref].filter(Boolean))], silkIds:[a.id,b.id], side:a.side, rect:G.union(a.rect,b.rect),
          msg:(a.side==='top' ? '顶面' : '底面')+'丝印重叠：'+a.label+' / '+b.label,
          fix:'移开相关器件，或在立创中调整文字后重新采集。'});
      }
    }
    return found;
  }

  function draw(renderer, drag) {
    const {app,ctx} = renderer;
    if (!app.layers.silk) return;
    const moving = drag?.visible && drag.kind === 'part' ? drag : null;
    const items = placed(app.p,moving?.ref,moving?.pl).filter(i => renderer.onSide(i.side));
    const red = new Set((app.ev?.issues || []).flatMap(i => i.silkIds || []));
    if (moving) {
      for (const a of items.filter(i => i.ref === moving.ref)) {
        for (const b of items) if (a.id !== b.id && collides(a,b)) { red.add(a.id); red.add(b.id); }
      }
    }
    ctx.save();
    for (const item of items) {
      const r = renderer.screenRect(item.rect);
      ctx.strokeStyle = red.has(item.id) ? '#fa5148' : '#ecd9a1';
      ctx.lineWidth = red.has(item.id) ? 2 : 1;
      ctx.strokeRect(r.x,r.y,r.w,r.h);
      ctx.fillStyle = ctx.strokeStyle;
      ctx.font = Math.min(14,Math.max(6,r.h*.77))+'px system-ui';
      ctx.textAlign='center'; ctx.textBaseline='middle';
      ctx.fillText(item.label,r.x+r.w/2,r.y+r.h/2,Math.max(1,r.w-2));
    }
    ctx.restore();
  }

  LP.silk = {hit, issues, placed, draw};
})(globalThis.LP = globalThis.LP || {});
