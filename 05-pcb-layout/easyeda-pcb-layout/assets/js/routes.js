/* Local, independently checked route candidates over the captured placement. */
(function (LP) {
  'use strict';
  const mil = 0.0254;
  const colors = ['#ffb84a', '#7fe6fa', '#ddafff', '#ff99b3'];
  let boardAtLoad, selected, zoomed;

  function matchesPlacement(app, source) {
    return source === app.p.source &&
      !app.drag && JSON.stringify(app.p.board) === boardAtLoad &&
      app.p.parts.every(part => part.placed && part.sourcePose &&
        ['x', 'y', 'rot', 'side'].every(key => part.placed[key] === part.sourcePose[key]));
  }

  function matches(app) {
    return !!app.routeReview && matchesPlacement(app, app.routeReview.source);
  }

  function currentPaths(app) {
    if (app.view !== '2d' || !matches(app) || app.routeReview.status !== 'pass') return [];
    const layer = app.flipped ? 2 : 1;
    const origin = app.routeReview.originMil;
    return app.routeReview.routes.flatMap((route, i) => {
      if (!selected.has(i) || route.layer !== layer) return [];
      const points = route.pointsMil.map(([x, y]) => [(x - origin.x) * mil, (y - origin.y) * mil]);
      return [{points, width: route.widthMil * mil, color: colors[i % colors.length]}];
    });
  }

  function draw(renderer) {
    drawPaths(renderer, currentPaths(renderer.app));
  }

  function drawPaths(renderer, paths) {
    const ctx = renderer.ctx;
    for (const path of paths) {
      ctx.save();
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.lineWidth = path.width * renderer.s;
      ctx.strokeStyle = path.color;
      ctx.beginPath();
      path.points.forEach(([x, y], i) => {
        const pixel = renderer.boardToScreen(x, y);
        if (i === 0) ctx.moveTo(pixel.x, pixel.y);
        else ctx.lineTo(pixel.x, pixel.y);
      });
      ctx.stroke();
      ctx.restore();
    }
  }

  function zoom(app) {
    if (zoomed) {
      zoomed = false;
      app.renderer.fit(!app.reducedMotion);
      refresh(app);
      return;
    }
    const points = currentPaths(app).flatMap(path => path.points);
    if (!points.length) return;
    fitPoints(app, points);
    zoomed = true;
    refresh(app);
  }

  function fitPoints(app, points, pad = 2, inset = app.insets()) {
    const r = app.renderer;
    const bounds = LP.geometry.outlineBBox({type: 'polygon', points});
    const width = r.W - inset.left - inset.right, height = r.H - inset.top - inset.bottom;
    const scale = Math.min(150, width / (bounds.x1 - bounds.x0 + 2 * pad),
                           height / (bounds.y1 - bounds.y0 + 2 * pad));
    const center = LP.geometry.center(bounds);
    r.setView({s: scale, ox: inset.left + width / 2 - r.mirrorX(center.x) * scale,
               oy: inset.top + height / 2 + center.y * scale}, !app.reducedMotion);
  }

  function refresh(app) {
    const review = app.routeReview;
    const panel = document.getElementById('routes-panel');
    panel.hidden = !review;
    if (!review) return;
    const compatible = matches(app);
    const available = compatible && app.view === '2d' && review.status === 'pass';
    let message = '图中为通过板级几何复验的候选走线。';
    if (review.status === 'fail') message = '存在未通过的检查，可打开各条路径的报告定位原因。';
    else if (review.status === 'incomplete') message = '复验资料不足，可打开报告查看缺项。';
    else if (!compatible) message = '摆位已变化，候选已隐藏。恢复原布局或对新版重新求解。';
    else if (app.view !== '2d') message = '切换到 2D 可查看候选走线。';
    else if (!review.routes.some(route => route.layer === (app.flipped ? 2 : 1))) message = '这一面没有候选走线，可翻板查看。';
    const status = document.getElementById('routes-status');
    if (status.textContent !== message) status.textContent = message;
    for (const input of panel.querySelectorAll('input')) input.disabled = !available;
    const fit = document.getElementById('routes-fit');
    fit.textContent = zoomed ? '返回整板' : '放大候选走线';
    fit.disabled = app.view !== '2d' || (!zoomed && !currentPaths(app).length);
  }

  function init(app) {
    app.on('load', () => {
      const review = app.routeReview;
      boardAtLoad = JSON.stringify(app.p.board);
      selected = new Set();
      zoomed = false;
      const list = document.getElementById('routes-list');
      list.replaceChildren();
      if (review) {
        review.routes.forEach((route, i) => {
          const row = document.createElement('li'), label = document.createElement('label');
          const toggle = document.createElement('input'), info = document.createElement('small');
          toggle.type = 'checkbox'; toggle.checked = review.status === 'pass';
          if (toggle.checked) selected.add(i);
          label.style.setProperty('--route-color', colors[i % colors.length]);
          toggle.addEventListener('change', () => {
            if (toggle.checked) selected.add(i); else selected.delete(i);
            refresh(app); app.redraw();
          });
          const side = route.layer === 1 ? '顶层' : '底层';
          label.append(toggle, route.net + ' · ' + side + ' · ' + route.widthMil + ' mil');
          const evidence = document.createElement('a');
          evidence.textContent = route.evidence.endsWith('-check.json') ? '复验报告' : '求解报告';
          evidence.href = 'routes/' + route.evidence;
          evidence.target = '_blank'; evidence.rel = 'noopener';
          const length = route.status === 'pass' ? (route.lengthMil * mil).toFixed(2) + ' mm' : route.status;
          info.append(route.from + ' → ' + route.to + ' · ' + length + ' · ', evidence);
          row.append(label, info); list.append(row);
        });
        const gap = document.getElementById('routes-gap');
        const tightest = review.spacing.reduce((best, pair) => !best || pair.gapMil < best.gapMil ? pair : best, null);
        gap.textContent = tightest ? '同层异网最小铜边净距 ' + tightest.gapMil.toFixed(2) + ' mil' +
          (tightest.requiredMil == null ? '，缺少板级线间距规则。' : '，板级规则 ' + tightest.requiredMil.toFixed(2) + ' mil。') : '';
      }
      refresh(app);
    });
    for (const event of ['change', 'view', 'dragmove', 'dragend']) app.on(event, () => refresh(app));
    document.getElementById('routes-fit').addEventListener('click', () => zoom(app));
  }

  LP.routes = {init, draw, currentPaths, refresh, matchesPlacement, drawPaths, fitPoints};
})(globalThis.LP = globalThis.LP || {});
