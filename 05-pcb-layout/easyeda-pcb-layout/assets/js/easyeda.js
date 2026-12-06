/* EasyEDA Pro integration. Board-local millimetres, y up, from the top. */
(function (LP) {
  'use strict';
  const M = LP.model, G = LP.geometry;
  const format = 'easyeda-placement-v1';

  function originalOverhang(outline, part, pose) {
    const original = part.sourcePose;
    return original && ['x','y','rot','side'].every(k => pose[k] === original[k]) &&
      G.pointInBoard(outline,pose) && !G.rectInBoard(outline,M.footprint(part,pose));
  }

  function verifyPose(app, part, pose) {
    if (!pose) throw new Error(`${part.ref} 尚未放置。请先在板内放下该器件。`);
    if (![pose.x, pose.y, pose.rot].every(Number.isFinite) || !part.sides.includes(pose.side))
      throw new Error(`${part.ref} 的坐标、角度或安装面无效。`);
    const sourceAngle = part.easyeda?.rotationDeg;
    if (Number.isFinite(sourceAngle)) {
      const turns = (pose.rot-sourceAngle)/90;
      if (Math.abs(turns-Math.round(turns)) > 1e-9) throw new Error(`${part.ref} 的角度须为源角度加 90° 的整数倍。`);
    }
    if (app.sourceLocked.has(part.ref)) {
      const src = app.sourceLocked.get(part.ref);
      if (!src || ['x', 'y', 'rot', 'side'].some(k => pose[k] !== src[k]))
        throw new Error(`${part.ref} 已由源 PCB 或项目约束锁定，候选位置须与快照相同。`);
    }
    if (!G.rectInBoard(app.p.board.outline, M.footprint(part, pose)) &&
        !originalOverhang(app.p.board.outline,part,pose))
      throw new Error(`${part.ref} 的封装包围框超出板框，请核对器件位置。`);
  }

  function verifyConflicts(p, poses) {
    const projected = {...p, parts:p.parts.map(part => ({...part, placed:poses.get(part.ref)}))};
    const changed = new Set(projected.parts.filter(q => q.sourcePose &&
      ['x','y','rot','side'].some(k => q.placed[k] !== q.sourcePose[k])).map(q => q.ref));
    if (!changed.size) return;
    const issue = LP.rules.check(projected,{}).find(i =>
      ['silk','overlap','inside_board'].includes(i.rule) && i.refs.some(ref => changed.has(ref)));
    if (issue) throw new Error(issue.msg);
  }

  function candidate(app) {
    const placements = app.p.parts.map(part => {
      verifyPose(app, part, part.placed);
      const {x, y, rot, side} = part.placed;
      return {ref: part.ref, x, y, rot, side};
    });
    verifyConflicts(app.p, new Map(placements.map(pl => [pl.ref, pl])));
    const constraintsFingerprint = app.p.easyeda?.constraintsFingerprint;
    const output = {format, source: app.p.source, placements};
    if (constraintsFingerprint) output.constraintsFingerprint = constraintsFingerprint;
    const sourceOverhangs = app.p.parts.filter(p => originalOverhang(app.p.board.outline,p,p.placed)).map(p => p.ref);
    if (sourceOverhangs.length) output.sourceOverhangs = sourceOverhangs;
    return output;
  }

  function loadCandidate(app, data) {
    if (data?.format !== format || data.source !== app.p.source || !Array.isArray(data.placements))
      throw new Error('请选择从本 PCB 快照导出的候选布局文件。');
    if (data.constraintsFingerprint !== app.p.easyeda?.constraintsFingerprint)
      throw new Error('候选文件与当前 PCB 的布局约束不一致。');
    const poses = new Map();
    for (const row of data.placements) {
      if (!row || typeof row.ref !== 'string' || poses.has(row.ref)) throw new Error('候选布局中有重复或缺失的位号。');
      poses.set(row.ref, row);
    }
    if (poses.size !== app.p.parts.length) throw new Error('候选文件的位号数量与源 PCB 不符。');
    for (const part of app.p.parts) verifyPose(app, part, poses.get(part.ref));
    verifyConflicts(app.p, poses);
    if (app.drag) LP.interactionApi.cancelDrag();
    app.commit('载入候选布局', () => {
      for (const part of app.p.parts) {
        const {x, y, rot, side} = poses.get(part.ref);
        part.placed = {x, y, rot, side};
      }
    }, {noAnim:true});
  }

  function padCenters(part, pin) {
    const points = part.physicalPads?.find(row => row.n === pin)?.xy;
    return (points || []).map(([x, y]) => M.toWorld(x, y, part.placed));
  }

  function attachmentIssues(project) {
    const issues = [];
    for (const child of project.parts) {
      if (!child.placed || !child.placementParent || !Number.isFinite(child.placementMaxDistance)) continue;
      const [ref, pin] = child.placementParent;
      const parent = M.partByRef(project, ref);
      if (!parent?.placed) continue;
      const start = padCenters(parent, pin), end = padCenters(child, child.placementChildPin);
      if (!start.length || !end.length) continue;
      const distance = Math.min(...start.flatMap(a => end.map(b => G.dist(a,b))));
      if (distance <= child.placementMaxDistance + 1e-8) continue;
      issues.push({id:'pad-distance:' + child.ref, rule:'pad-distance', severity:'P1',
        check:'焊盘距离', refs:[child.ref, ref],
        msg:`${child.ref} 到 ${ref} 的指定焊盘距离为 ${distance.toFixed(2)} mm，超过 ${child.placementMaxDistance} mm。`,
        fix:'核对引脚配对并将周边件移近指定引脚。'});
    }
    return issues;
  }

  function envelope(item) {
    return item.easyeda.envelopeLocal || G.corners(G.rectFromCenter(0,0,item.w,item.h)).map(q => [q.x,q.y]);
  }

  function path(ctx, points) {
    ctx.beginPath();
    points.forEach(([x,y],i) => i ? ctx.lineTo(x,y) : ctx.moveTo(x,y));
    ctx.closePath();
  }

  // Pads without measured size are shown as crosses. Oval is a capsule, ellipse is not.
  function polygonVertices(pad) {
    return Array.from({length:pad.sides},(_,i) => {
      const a = i * 2 * Math.PI / pad.sides;
      return [Math.cos(a)*pad.w/2, Math.sin(a)*pad.h/2];
    });
  }

  function padPath(ctx, pad) {
    const {w,h} = pad, shape = String(pad.shape).toUpperCase();
    const radius = shape === 'OVAL' ? Math.min(w,h)/2 : Math.max(0, Math.min(pad.cornerRadius || 0,w/2,h/2));
    ctx.beginPath();
    if (['ELLIPSE','CIRCLE','ROUND'].includes(shape)) ctx.ellipse(0,0,w/2,h/2,0,0,2*Math.PI);
    else if (shape === 'NGON') path(ctx,polygonVertices(pad));
    else ctx.roundRect(-w/2,-h/2,w,h,radius);
  }

  function drawFootprint(ctx, item, opts) {
    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
    const side = opts?.viewSide;
    const faceAway = !!side && (opts.pose?.side || item.placed?.side) !== side;
    const visible = layer => !side || !layer || layer === 12 || layer === (side === 'top' ? 1 : 2);
    path(ctx, envelope(item));
    ctx.fillStyle = opts?.ghost || faceAway ? 'rgba(193,204,202,.07)' : 'rgba(14,37,39,.72)';
    ctx.fill();
    ctx.setLineDash(opts?.ghost ? [.3,.18] : []);
    ctx.lineWidth = .075;
    ctx.strokeStyle = opts?.ghost ? 'rgba(205,222,215,.38)' : '#aec5bf';
    ctx.stroke(); ctx.setLineDash([]);

    const pads = item.visualPackage?.pads || [];
    for (const pad of pads) {
      if (!visible(pad.layer)) continue;
      ctx.save(); ctx.translate(pad.x,pad.y); ctx.rotate((pad.rot || 0)*Math.PI/180);
      padPath(ctx,pad);
      if (pad.shape === 'BBOX') {
        ctx.strokeStyle = '#e5ad69'; ctx.lineWidth = .09; ctx.setLineDash([.12,.11]); ctx.stroke();
      } else {
        ctx.fillStyle = '#ecc477'; ctx.fill();
      }
      if (Number.isFinite(pad.drillMm) && pad.drillMm > 0) {
        ctx.beginPath(); ctx.arc(0,0,pad.drillMm/2,0,Math.PI*2);
        ctx.fillStyle = '#323b38'; ctx.fill();
      }
      ctx.restore();
    }
    if (!opts?.ghost && !faceAway && LP.App.layers.bodies) LP.packages.draw(ctx,item);
    ctx.strokeStyle = '#ffe1a2'; ctx.lineWidth = .09;
    for (const pad of item.physicalPads || []) for (const [i,[x,y]] of pad.xy.entries()) {
      if (!visible(pad.layers?.[i])) continue;
      if (pads.some(p => p.n === pad.n && Math.abs(p.x-x) < 1e-6 && Math.abs(p.y-y) < 1e-6)) continue;
      ctx.beginPath(); ctx.moveTo(x-.16,y); ctx.lineTo(x+.16,y);
      ctx.moveTo(x,y-.16); ctx.lineTo(x,y+.16); ctx.stroke();
    }
  }

  function footprintModel(renderer, item) {
    const T = renderer.T, group = new T.Group();
    const vertices = envelope(item);
    const bodyShape = new T.Shape(vertices.map(([x,y]) => new T.Vector2(x,y)));
    const cacheKey = 'envelope:' + item.ref;
    if (!renderer.geoCache.has(cacheKey)) {
      const geo = new T.ExtrudeGeometry(bodyShape, {depth: Math.max(.15,item.z), bevelEnabled: false});
      geo.rotateX(-Math.PI/2);
      renderer.geoCache.set(cacheKey, geo);
    }
    const body = new T.Mesh(renderer.geoCache.get(cacheKey), renderer.std(0x597076,{transparent:true, opacity:.40, depthWrite:false}));
    body.position.y = .06;
    const holes = renderer.app.p.board.holes.filter(h => h.ref === item.ref);
    if (!holes.length || item.physicalPads.length !== 1) {
      if (renderer.app.layers.bodies && LP.packages.describe(item).geometry.length) LP.packages.addModels(renderer,group,item);
      else if (renderer.app.layers.bodies) group.add(body);
    }
    const copper = renderer.std(0xf0c379,{metalness:.25});
    for (const pad of item.visualPackage?.pads || []) {
      const drill = pad.drillMm > 0 ? {d:pad.drillMm} : holes.find(h => h.pad === pad.n);
      const key = 'land:' + [pad.shape,pad.w,pad.h,pad.sides||0,pad.cornerRadius||0,drill?.d||0].join(':');
      if (!renderer.geoCache.has(key)) {
        const shape = new T.Shape();
        const {w,h} = pad, radius = String(pad.shape).toUpperCase() === 'OVAL' ? Math.min(w,h)/2 : Math.min(pad.cornerRadius||0,w/2,h/2);
        if (['ELLIPSE','CIRCLE','ROUND'].includes(String(pad.shape).toUpperCase()))
          shape.absellipse(0,0,w/2,h/2,0,2*Math.PI,false,0);
        else if (pad.shape === 'NGON') {
          const points = polygonVertices(pad);
          points.forEach(([x,y],i) => i ? shape.lineTo(x,y) : shape.moveTo(x,y));
          shape.closePath();
        } else {
          const l=-w/2, r=w/2, b=-h/2, t=h/2;
          shape.moveTo(l+radius,b); shape.lineTo(r-radius,b); shape.quadraticCurveTo(r,b,r,b+radius);
          shape.lineTo(r,t-radius); shape.quadraticCurveTo(r,t,r-radius,t);
          shape.lineTo(l+radius,t); shape.quadraticCurveTo(l,t,l,t-radius);
          shape.lineTo(l,b+radius); shape.quadraticCurveTo(l,b,l+radius,b);
        }
        if (drill) {
          const ring = new T.Path();
          ring.absarc(0,0,drill.d/2,0,Math.PI*2,true);
          shape.holes.push(ring);
        }
        const geo = new T.ExtrudeGeometry(shape,{depth:.04,bevelEnabled:false,curveSegments:12});
        geo.rotateX(-Math.PI/2); renderer.geoCache.set(key,geo);
      }
      const front = item.easyeda.side === 'bottom' ? 2 : 1;
      const layers = pad.layer === 12 ? [1,2] : [pad.layer || front];
      const mat = pad.shape === 'BBOX' ? renderer.std(0xe5ad69,{wireframe:true}) : copper;
      for (const layer of layers) {
        const land = new T.Mesh(renderer.geoCache.get(key),mat);
        land.position.set(pad.x,layer === front ? .01 : -renderer.thick-.05,-pad.y);
        land.rotation.y = (pad.rot||0)*Math.PI/180;
        group.add(land);
      }
    }
    return group;
  }

  function drawRatsnest(renderer) {
    const {app,ctx} = renderer;
    if (!app.layers.ratsnest || !app.ev) return;
    const selected = app.drag?.ref || app.sel?.ref;
    const selectedNets = new Set(app.p.nets.filter(n => n.pins.some(([ref]) => ref === selected)).map(n => n.name));
    ctx.save(); ctx.lineWidth = 1.2;
    for (const e of app.ev.metrics.edges) {
      if (selected && !selectedNets.has(e.net)) continue;
      const point = end => {
        const pl = app.drag?.visible && app.drag?.ref === end.ref ? app.drag.pl : null;
        const q = pl ? M.pinWorld(M.partByRef(app.p,end.ref),end.pin,pl) : end;
        return renderer.boardToScreen(q.x,q.y);
      };
      const a = point(e.a), b = point(e.b);
      ctx.globalAlpha = selected ? .9 : .48;
      ctx.strokeStyle = M.NET_CLASSES[e.cls].color;
      ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
    }
    ctx.restore();
  }

  function addRatsnest3D(renderer, group) {
    const app = renderer.app, T = renderer.T;
    const selected = app.sel?.ref;
    const nets = selected && new Set(app.p.nets.filter(n => n.pins.some(([ref]) => ref === selected)).map(n => n.name));
    const points = [], colors = [];
    for (const edge of app.ev?.metrics.edges || []) {
      if (nets && !nets.has(edge.net)) continue;
      const color = new T.Color(M.NET_CLASSES[edge.cls].color);
      for (const end of [edge.a,edge.b]) {
        const side = M.partByRef(app.p,end.ref).placed.side;
        points.push(renderer.local(end.x,end.y,side === 'bottom' ? -.08 : renderer.thick+.08));
        colors.push(color.r,color.g,color.b);
      }
    }
    if (!points.length) return;
    const geo = new T.BufferGeometry().setFromPoints(points);
    geo.setAttribute('color',new T.Float32BufferAttribute(colors,3));
    group.add(new T.LineSegments(geo,new T.LineBasicMaterial({vertexColors:true,transparent:true,opacity:.8})));
  }

  LP.easyeda = {originalOverhang, addRatsnest3D, candidate, loadCandidate, attachmentIssues, drawFootprint, footprintModel, drawRatsnest};
})(globalThis.LP = globalThis.LP || {});
