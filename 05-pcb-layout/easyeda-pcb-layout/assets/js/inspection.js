/* Trace geometry comes from the PCB dump. Error locations come from native DRC. */
(function (LP) {
  'use strict';
  const el = id => document.getElementById(id);
  const mil = 0.0254;
  let tracks, findings, selected, zoomed, layerPaths;

  function world(app, point) {
    const origin = app.p.easyeda.originMil;
    return [(point[0] - origin.x) * mil, (point[1] - origin.y) * mil];
  }

  function compatible(app) {
    return !!app.inspection && LP.routes.matchesPlacement(app, app.inspection.source);
  }

  function paths(app) {
    if (!compatible(app) || app.view !== '2d') return [];
    return layerPaths[app.flipped ? 2 : 1];
  }

  function setTracks(app, subset) {
    tracks = subset;
    layerPaths = {1: [], 2: []};
    for (const t of tracks) layerPaths[t.layer].push({
      points: t.pointsMil.map(p => world(app, p)), width: t.widthMil * mil,
      color: t.layer === 1 ? '#ff675d' : '#66b9ff'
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

  function draw(renderer) {
    const app = renderer.app;
    LP.routes.drawPaths(renderer, paths(app));
    if (!selected?.pointMil || !compatible(app) || app.view !== '2d' ||
        (selected.layer !== 12 && selected.layer !== (app.flipped ? 2 : 1))) return;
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
      const side = {1: '顶层', 2: '底层', 12: '多层'}[row.layer];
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
    el('inspection-status').textContent = !same ? '试排已改变布局，恢复原布局后可查看快照标记。' :
      app.view !== '2d' ? '实际走线和检查标记显示在 2D 页。' : '';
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
      el('inspection-panel').hidden = !valid || (data.known && !data.tracks.length && !data.skipped && !data.drc);
      el('native-drc').hidden = !valid || !data.drc;
      setTracks(app, []); findings = []; selected = null; zoomed = false;
      if (!valid) return;
      filterTracks = netMenu('copper-net', data.tracks, '全部走线网络', '未命名网络');
      setTracks(app, filterTracks());
      el('copper-count').textContent = data.known ?
        '顶底层直线共 ' + tracks.length + ' 段' + (data.skipped ? '，另有 ' + data.skipped + ' 段未显示' : '') :
        '快照缺少可核实的直线清单。';
      el('copper-tools').hidden = !tracks.length;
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
    el('copper-net').addEventListener('change', () => {
      setTracks(app, filterTracks());
      if (tracks.length && tracks.every(t => t.layer === tracks[0].layer)
          && (tracks[0].layer === 2) !== app.flipped) LP.ui.flipBoard();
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
        if (selected.layer !== 12 && (selected.layer === 2) !== app.flipped) LP.ui.flipBoard();
        fit(app, [world(app, selected.pointMil)], 4);
      }
      refresh(app); app.redraw();
    });
    for (const event of ['change', 'view', 'dragmove', 'dragend']) app.on(event, () => refresh(app));
  }

  LP.inspection = {init, draw, paths, refresh};
})(globalThis.LP = globalThis.LP || {});
