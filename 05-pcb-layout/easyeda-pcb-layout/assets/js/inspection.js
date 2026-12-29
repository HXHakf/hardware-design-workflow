/* Trace geometry comes from the PCB dump. Error locations come from native DRC. */
(function (LP) {
  'use strict';
  const el = id => document.getElementById(id);
  const mil = 0.0254;
  let tracks, findings, selected, zoomed, layerPaths, inner = 0;

  function world(app, point) {
    const origin = app.p.easyeda.originMil;
    return [(point[0] - origin.x) * mil, (point[1] - origin.y) * mil];
  }

  function compatible(app) {
    return !!app.inspection && LP.routes.matchesPlacement(app, app.inspection.source);
  }

  function paths(app) {
    if (!compatible(app) || app.view !== '2d') return [];
    return layerPaths[inner || (app.flipped ? 2 : 1)] || [];
  }

  function setTracks(app, subset) {
    tracks = subset;
    layerPaths = {1: [], 2: []};
    for (const t of tracks) (layerPaths[t.layer] ??= []).push({
      points: t.pointsMil.map(p => world(app, p)), width: t.widthMil * mil,
      color: t.layer === 1 ? '#ff675d' : t.layer === 2 ? '#66b9ff' : '#15b992'
    });
  }

  function fit(app, points, pad) {
    const inset = app.insets();
    if (el('app').classList.contains('narrow')) {
      el('app').classList.remove('show-right', 'show-left');
      inset.left = inset.right = 0;
    }
    LP.routes.fitPoints(app, points, pad, inset);
    zoomed = true;
  }

  // Match the physical projections in placement_copper.py. Keep unknown
  // native shapes explicit and let the command recalculate from the raw board.
  function edges(points, closed) {
    const result = [];
    for (let i = 1; i < points.length; i++) result.push([points[i-1], points[i]]);
    if (closed || points.length === 1) result.push([points[points.length-1], points[0]]);
    return result;
  }

  function gap(pad, points, object) {
    const g = LP.geometry, copper = object.points.map(([x,y]) => ({x,y}));
    if ((pad.closed && g.pointInPolygon(copper[0], points)) ||
        (object.closed && g.pointInPolygon(points[0], copper))) return 0;
    const segments = edges(copper, object.closed);
    let d = Infinity;
    for (const [a,b] of edges(points, pad.closed)) for (const [c,e] of segments) {
      if (g.segIntersect(a,b,c,e)) return 0;
      d = Math.min(d, g.pointSegDist(a,c,e), g.pointSegDist(b,c,e), g.pointSegDist(c,a,b), g.pointSegDist(e,a,b));
    }
    return Math.max(0, d - pad.radius - object.radius);
  }

  function landingIssues(project, data) {
    if (project.source !== data.source) return [];
    const {pads, objects, unresolved} = data.landing;
    const issues = [], origin = project.easyeda.originMil;
    const moved = project.parts.filter(p => p.placed && p.sourcePose &&
      ['x','y','rot','side'].some(k => p.placed[k] !== p.sourcePose[k]));
    if (moved.length && unresolved.length) {
      issues.push({id:'landing-unknown', rule:'landing-review', severity:'P1', check:'原生铜形状',
        refs:moved.map(p => p.ref), msg:'有 '+unresolved.length+' 项铜形状或间距规则待核对。', fix:'用原生 DRC 复核实际间距。'});
    }
    for (const item of moved) for (const pad of pads[item.ref] || []) {
      const points = pad.points.map(([x,y]) => {
        const pos = LP.model.toWorld(x, y, item.placed);
        return {x:pos.x / mil + origin.x, y:pos.y / mil + origin.y};
      });
      const xs = points.map(p => p.x), ys = points.map(p => p.y);
      const x0 = Math.min(...xs)-pad.radius, y0 = Math.min(...ys)-pad.radius;
      const x1 = Math.max(...xs)+pad.radius, y1 = Math.max(...ys)+pad.radius;
      for (const obj of objects) {
        // Two missing names give no evidence of either a common or a different net.
        const known = [pad.net, obj.net].every(n => typeof n === 'string' && n.trim() !== '');
        if ((known && pad.net === obj.net) ||
            (pad.layer !== 12 && obj.layer !== 12 && pad.layer !== obj.layer)) continue;
        const custom = data.landing.spacingOverrides;
        const nativeOnly = custom.includes('*') || custom.includes(pad.net) || custom.includes(obj.net);
        const clearance = nativeOnly ? 0 : obj.clearance[pad.layer === 12 ? 1 : 0];
        const [a,b,c,d] = obj.bounds;
        if (x0 > c+clearance || x1 < a-clearance || y0 > d+clearance || y1 < b-clearance) continue;
        const distance = gap(pad, points, obj);
        if (distance > 1e-8 && distance+1e-8 >= clearance) continue;
        const contact = distance <= 1e-8;
        const detail = contact ? '接触' : '净距 '+distance.toFixed(3)+' mil，小于 '+clearance+' mil';
        const pair = item.ref+'.'+pad.pin;
        issues.push({id:'landing:'+pair+':'+obj.id, rule:known?'landing-copper':'landing-network',
          severity:known && contact?'P0':'P1', check:known?'异网铜间距':'网络归属', refs:[item.ref],
          msg:known ? pair+' ('+pad.net+') 与 '+obj.net+' 异网铜'+detail+'。' :
            pair+' 与铜图元 '+(obj.id || '')+' '+detail+'，网络归属待核。',
          fix:known ? '调整摆位或核对原走线，再检查铜间距。' : '结合原生网表核对焊盘与铜图元的实际网络。',
          obstacle:obj,
          marker:[(x0+x1)/2,(y0+y1)/2], layer:pad.layer === 12 ? obj.layer : pad.layer});
      }
    }
    return issues;
  }

  function drawConflicts(renderer) {
    const app = renderer.app, ctx = renderer.ctx;
    for (const issue of app.ev?.issues || []) {
      if (!issue.obstacle || (issue.layer !== 12 && issue.layer !== (app.flipped ? 2 : 1))) continue;
      const obj = issue.obstacle, line = obj.points.map(p => world(app, p));
      if (obj.closed) line.push(line[0]);
      if (line.length > 1) LP.routes.drawPaths(renderer, [{points:line, color:'#ff674e', width:Math.max(.05, obj.radius*2*mil)}]);
      const p = renderer.boardToScreen(...world(app,issue.marker));
      ctx.save(); ctx.beginPath(); ctx.arc(p.x,p.y,14,0,2*Math.PI);
      ctx.lineWidth = 5; ctx.strokeStyle = '#4e1812'; ctx.stroke();
      ctx.lineWidth = 2.5; ctx.strokeStyle = '#ff876a'; ctx.stroke(); ctx.restore();
    }
  }

  function draw(renderer) {
    const app = renderer.app;
    LP.routes.drawPaths(renderer, paths(app));
    if (compatible(app) && app.view === '2d') {
      const ctx = renderer.ctx;
      ctx.save();
      const filtered = el('copper-net').value !== '';
      for (const via of app.inspection.throughVias || []) {
        if (filtered && !tracks.some(t => t.net === via.net)) continue;
        const p = renderer.boardToScreen(...world(app,via.at));
        for (const [diam, color] of [[via.d,'#ebbe6c'], [via.hole,'#193339']]) {
          ctx.fillStyle = color;
          ctx.beginPath(); ctx.arc(p.x,p.y,diam * mil * renderer.s/2,0,2*Math.PI); ctx.fill();
        }
      }
      ctx.restore();
    }
    drawConflicts(renderer);
    if (!selected?.pointMil || !compatible(app) || app.view !== '2d' ||
        (selected.layer !== 12 && selected.layer !== (inner || (app.flipped ? 2 : 1)))) return;
    const p = renderer.boardToScreen(...world(app, selected.pointMil));
    const ctx = renderer.ctx;
    ctx.save();
    ctx.beginPath(); ctx.arc(p.x, p.y, 12, 0, 2 * Math.PI);
    ctx.strokeStyle = '#38250b'; ctx.lineWidth = 5; ctx.stroke();
    ctx.strokeStyle = '#ffdb5c'; ctx.lineWidth = 2.5; ctx.stroke();
    ctx.restore();
  }

  function netMenu(id, rows, all, unnamed) {
    const select = el(id);
    const nets = [...new Set(rows.map(row => row.net))].sort();
    const counts = new Map();
    for (const row of rows) counts.set(row.net, (counts.get(row.net) || 0) + 1);
    select.replaceChildren(new Option(all, ''));
    nets.forEach((net, i) => select.add(new Option((net || unnamed) + ' · ' + counts.get(net), String(i))));
    return () => select.value === '' ? rows : rows.filter(row => row.net === nets[Number(select.value)]);
  }

  function findingList(app) {
    selected = null;
    const menu = el('drc-finding');
    menu.replaceChildren(new Option('选择检查项', ''));
    findings.forEach((row, i) => {
      const side = {1: '顶层', 2: '底层', 12: '多层'}[row.layer] || '内层 ID ' + row.layer;
      const name = row.pad || (row.rule === 'Netlist Error' ? '网表错误' : row.rule);
      const location = row.pointMil ? side + ' · ' + row.pointMil.join(', ') + ' mil' : '无板上定位';
      menu.add(new Option(name + ' · ' + location, String(i)));
    });
    refresh(app); app.redraw();
  }

  function refresh(app) {
    const data = app.inspection;
    if (!data || !app.p || data.source !== app.p.source) return;
    const same = compatible(app);
    const visible = same && app.view === '2d';
    if (data.silkGraphicsStatus) {
      const status = {screened:'未见文字与图形重叠', overlap:'文字与图形重叠', review:'有待复核位置', incomplete:'丝印缺测'};
      el('cam-silk-state').textContent = same ? status[data.silkGraphicsStatus] :
        '试排已改变，写回并重新导出后可核对新摆位的制造图。';
    }
    const conflicts = app.ev?.issues.some(i => i.obstacle);
    el('inspection-status').textContent = !same && conflicts ? '红圈标出需复核的焊盘。移动后须重新做原生 DRC。' :
      !same ? '试排已改变布局，恢复原布局后可查看快照标记。' :
      app.view !== '2d' ? '实际走线和检查标记显示在 2D 页。' :
      inner ? '当前内层直线 ' + paths(app).length + ' 段。表面封装仅供定位，铺铜需查光绘。' : '';
    el('copper-layer').disabled = !visible;
    el('copper-net').disabled = !visible;
    el('copper-fit').disabled = !visible || !paths(app).length;
    el('inspection-reset').hidden = !zoomed || !visible;
    if (!data.drc) return;
    el('drc-finding').disabled = !same || !findings.length;
    const detail = el('drc-detail');
    if (!selected) detail.textContent = '';
    else {
      const location = !selected.pointMil ? '此项没有可定位的外层坐标。' : '';
      let message = selected.message || selected.rule;
      if (selected.pad && message.includes('disconnected from other objects of the same network'))
        message = selected.pad + ' 与 ' + selected.net + ' 上的其他对象断连。';
      if (selected.rule === 'Netlist Error' && message.includes('PCB and schematic netlist does not match'))
        message = 'PCB 与原理图网表不匹配。在立创中打开「导入变更」可查看具体差异。';
      detail.textContent = message + (location ? ' ' + location : '');
    }
  }

  function init(app) {
    let filterTracks, filterFindings;
    app.on('load', () => {
      const data = app.inspection;
      const valid = data && data.source === app.p.source;
      el('cam-silk').hidden = !valid || !data.silkGraphicsStatus;
      el('inspection-panel').hidden = !valid || (data.known && !data.tracks.length && !data.skipped &&
        !data.throughVias?.length && !data.otherVias && !data.drc && !data.landing && !(data.stack?.layers.length > 2));
      inner = 0;
      el('native-drc').hidden = !valid || !data.drc;
      setTracks(app, []); findings = []; selected = null; zoomed = false;
      if (!valid) return;
      const layers = data.stack?.layers || [], picker = el('copper-layer');
      picker.replaceChildren(new Option('随正反面显示外层', ''));
      for (const row of layers.slice(1, -1)) {
        picker.add(new Option('L' + row.order + ' · ' + row.name + ' · ' + (row.type === 'PLANE' ? '内电层' : '信号层'), String(row.id)));
      }
      picker.hidden = layers.length <= 2;
      filterTracks = netMenu('copper-net', data.tracks, '全部走线网络', '未命名网络');
      setTracks(app, filterTracks());
      el('copper-count').textContent = data.known ?
        (layers.length > 2 ? layers.length + ' 层' : '顶底层') + '直线共 ' + tracks.length + ' 段' +
        (data.throughVias?.length ? ' · 通孔 ' + data.throughVias.length + ' 个' : '') +
        (data.otherVias ? ' · ' + data.otherVias + ' 个过孔待核' : '') +
        (data.skipped ? '，另有 ' + data.skipped + ' 段未显示' : '') :
        (data.stack?.reason || '快照缺少可核实的直线清单。');
      el('copper-tools').hidden = !tracks.length && layers.length <= 2;
      if (data.drc) {
        const rows = data.drc.rows;
        el('drc-count').textContent = (data.drc.passed ? '通过' : '未通过') + ' · ' + rows.length + ' 项';
        el('drc-controls').hidden = !rows.length;
        filterFindings = netMenu('drc-net', rows, '全部检查项', '无网络');
        findings = filterFindings();
        findingList(app);
      }
      refresh(app);
    });
    el('copper-layer').addEventListener('change', e => {
      inner = Number(e.target.value);
      refresh(app); app.redraw();
    });
    el('copper-net').addEventListener('change', () => {
      setTracks(app, filterTracks());
      if (tracks.length && tracks.every(t => t.layer === tracks[0].layer)) {
        const layer = tracks[0].layer;
        inner = layer > 2 ? layer : 0;
        el('copper-layer').value = inner || '';
        if (!inner && (layer === 2) !== app.flipped) LP.ui.flipBoard();
      }
      refresh(app); app.redraw();
    });
    el('copper-fit').addEventListener('click', () => {
      const points = paths(app).flatMap(path => path.points);
      if (points.length) fit(app, points, 2);
      refresh(app);
    });
    el('inspection-reset').addEventListener('click', () => {
      zoomed = false; selected = null; el('drc-finding').value = '';
      app.renderer.fit(!app.reducedMotion); refresh(app);
    });
    el('drc-net').addEventListener('change', () => { findings = filterFindings(); findingList(app); });
    el('drc-finding').addEventListener('change', async event => {
      const index = event.target.value;
      selected = index === '' ? null : findings[Number(index)];
      if (selected?.pointMil && compatible(app)) {
        await LP.ui.setView('2d');
        inner = selected.layer >= 15 ? selected.layer : 0;
        el('copper-layer').value = inner || '';
        if (!inner && selected.layer !== 12 && (selected.layer === 2) !== app.flipped) LP.ui.flipBoard();
        fit(app, [world(app, selected.pointMil)], 4);
      }
      refresh(app); app.redraw();
    });
    for (const event of ['change', 'view', 'dragmove', 'dragend']) app.on(event, () => refresh(app));
  }

  LP.inspection = {init, draw, paths, refresh, landingIssues};
})(globalThis.LP = globalThis.LP || {});
