(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const data = JSON.parse(el('review-data').textContent);
  const {summary, rows} = data;
  const gerber = summary.gerber;
  const canvas = el('cam'), world = el('world'), marker = el('marker');
  const [[left, low], [right, high]] = data.bounds || [[0, 0], [1, 1]];
  const width = right - left, height = high - low;
  const centreX = (left + right) / 2, centreY = (low + high) / 2;
  const [xMin, xMax] = data.outline.reduce(([lo, hi], [x]) => [Math.min(lo, x), Math.max(hi, x)], [Infinity, -Infinity]);
  const mirrorX = data.outline.length ? (xMin + xMax) / 2 : centreX;
  const kinds = [
    ['铜', 'gtl', 'gbl', true], ['阻焊开窗', 'gts', 'gbs', false],
    ...Object.keys(data.counts).filter(k => /^g\d+$/.test(k))
      .sort((a,b) => Number(a.slice(1))-Number(b.slice(1)))
      .map(k => ['内层 ' + k.slice(1), k, k, false]),
    ['焊膏', 'gtp', 'gbp', false], ['丝印', 'gto', 'gbo', true],
    ['板框', 'gko', 'gko', true], ['钻孔 / 槽孔', 'drl', 'drl', true],
  ];
  const choices = new Map();
  let bottom = false, mirrorBottom = true, zoom = 1, cx = centreX, cy = centreY;
  let selected = null, selectedSilk = null, drag = null;
  const silk = summary.silkGraphics;
  const silkState = {overlap:'笔画与图形重叠', review:'边界相遇，需复核', unverified:'未核实', screened:'未见重叠'};
  const rank = ['overlap', 'review', 'unverified', 'screened'];
  const silkRows = [...silk.sides.top.rows, ...silk.sides.bottom.rows]
    .sort((a,b) => rank.indexOf(a.status)-rank.indexOf(b.status) || a.label.localeCompare(b.label));
  const silkFinding = el('silk-finding'), colors = el('silk-colors'), silkBox = el('silk-box');
  silkFinding.add(new Option('选择位号或文字', ''));
  silkRows.forEach((row,i) => silkFinding.add(new Option(
    [row.label, row.side === 'top' ? '顶面' : '底面', silkState[row.status]].join(' · '), String(i))));
  silkFinding.disabled = !silkRows.length;
  const mirror = () => bottom && el('mirror').checked;
  const screenX = x => mirror() ? 2 * mirrorX - x : x;
  const sideName = layer => ({1: '顶面', 2: '底面', 12: '通孔'}[layer] || '');

  function camera() {
    world.setAttribute('transform', mirror() ? 'translate(' + (2 * mirrorX) + ' 0) scale(-1 -1)' : 'scale(1 -1)');
    canvas.setAttribute('viewBox', [screenX(cx) - width / (2 * zoom), -cy - height / (2 * zoom),
      width / zoom, height / zoom].join(' '));
    const radius = 12 / Math.abs(world.getScreenCTM().a);
    for (const circle of marker.children) circle.setAttribute('r', radius);
  }

  function fit() {
    cx = centreX; cy = centreY; zoom = 1;
    camera();
  }

  function drawSilk() {
    const side = bottom ? 'bottom' : 'top', ext = bottom ? 'gbo' : 'gto';
    const face = silk.sides[side], overlay = el('silk-' + ext);
    const visible = el('layer-' + ext)?.getAttribute('display') === 'inline';
    colors.disabled = !gerber.passed || !overlay || !visible;
    for (const key of ['gto','gbo']) {
      el('silk-' + key)?.setAttribute('display', key === ext && colors.checked && !colors.disabled ? 'inline' : 'none');
    }
    const row = selectedSilk?.side === side ? selectedSilk : null;
    silkBox.setAttribute('display', row && visible ? 'inline' : 'none');
    if (row) {
      const [x,y,X,Y] = row.boundsMm;
      for (const [key, val] of Object.entries({x,y,width:X-x,height:Y-y})) silkBox.setAttribute(key, val);
    }
    const text = row ? row.label + ' · ' + row.strokes + ' 段已定位笔画 · ' + silkState[row.status] :
      (face.textObjects === null ? '' : face.rows.length + ' 处文字 · ' + face.textObjects +
       ' 段文字笔画 · ' + face.graphicObjects + ' 个图形对象。');
    el('silk-detail').textContent = [text, ...face.reasons].filter(Boolean).join(' ') ||
      '该面没有已采集的可见文字。';
  }

  function drawLayers() {
    el('top').setAttribute('aria-pressed', String(!bottom));
    el('bottom').setAttribute('aria-pressed', String(bottom));
    el('mirror').disabled = !bottom;
    el('mirror').checked = bottom && mirrorBottom;
    el('orientation').textContent = (bottom ? '底面' : '顶面') +
      (mirror() ? ' · 从底面观察（镜像）' : ' · 从顶面观察');
    for (const ext of Object.keys(data.counts)) el('layer-' + ext).setAttribute('display', 'none');
    const labels = [];
    for (const [name, topExt, bottomExt, defaultOn] of kinds) {
      const ext = bottom ? bottomExt : topExt;
      const group = el('layer-' + ext);
      const drills = gerber.drills;
      // An Excellon slot may contain multiple strokes. Report holes, not drawing commands.
      const count = ext === 'drl' && drills && [drills.round, drills.slots].every(n => Number.isInteger(n) && n >= 0)
        ? drills.round + drills.slots : data.counts[ext];
      const label = document.createElement('label');
      label.className = 'layer';
      const box = document.createElement('input');
      box.type = 'checkbox'; box.dataset.layer = ext;
      box.disabled = !group || !count; box.checked = !box.disabled && (choices.get(ext) ?? defaultOn);
      const swatch = document.createElement('span');
      swatch.className = 'swatch';
      swatch.style.background = group?.getAttribute('fill') || '#ddd';
      const stat = document.createElement('small');
      stat.textContent = count === undefined ? '无文件' : String(count);
      label.append(box, swatch, document.createTextNode(name), stat);
      labels.push(label);
      if (group) {
        group.setAttribute('display', box.checked ? 'inline' : 'none');
        box.onchange = () => {
          choices.set(ext, box.checked);
          group.setAttribute('display', box.checked ? 'inline' : 'none');
          drawSilk();
        };
      }
    }
    el('layers').replaceChildren(...labels);
    const point = selected?.pointMm;
    if (point && (selected.layer === 12 || (selected.layer === 2) === bottom)) {
      marker.setAttribute('transform', 'translate(' + point.join(' ') + ')');
      marker.setAttribute('display', 'inline');
    } else marker.setAttribute('display', 'none');
    drawSilk();
    camera();
  }

  const stats = ['Gerber ' + (gerber.passed ? '已核对' : '待复核')];
  if (summary.placement) stats.push('贴片坐标' + (summary.placement.passed ? '已核对' : '待复核'));
  stats.push('原生 DRC ' + summary.drc.total + ' 项');
  stats.push('丝印文字与图形' + ({overlap:'有重叠',review:'待复核',incomplete:'缺测',screened:'未见重叠'}[silk.status]));
  el('checks').textContent = stats.join(' · ');
  const passed = summary.status === 'checks-passed';
  el('verdict').textContent = passed ? '本次检查通过' : (summary.status === 'blocked' ? '打样受阻' : '待复核');
  el('verdict').classList.toggle('blocked', !passed);
  el('project').textContent = data.project;
  const revision = summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256;
  el('revision').textContent = 'PCB 版次 ' + (revision ? revision.slice(0, 12) : '未提供');
  el('revision').title = revision || '';
  const kind = summary.editorSourceBodySha256 ? '原生正文'
    : summary.localBoardContentSha256 ? '本地板内容' : summary.semanticSha256 ? '历史语义' : '';
  el('revision').dataset.kind = kind;
  el('revision').setAttribute('aria-label', kind ? kind + '摘要 ' + revision : '未提供版次摘要');
  const workMode = new Map([['online', '全在线'], ['half_offline', '半离线'], ['offline', '离线']])
    .get(typeof summary.workMode === 'string' ? summary.workMode.toLowerCase() : '');
  el('client').textContent = '嘉立创 EDA 专业版 ' + summary.desktopVersion + ' · ' +
    (workMode ? workMode + '采集' : '采集模式未记录');
  el('empty-art').hidden = !!data.bounds;
  el('substrate').setAttribute('points', data.outline.map(p => p.join(',')).join(' '));
  el('size').textContent = gerber.outline
    ? gerber.outline.widthMm.toFixed(2) + ' × ' + gerber.outline.heightMm.toFixed(2) + ' mm' : '板框待复核';
  const issues = [...gerber.issues, ...(summary.placement?.issues || [])];
  if (issues.length) {
    el('issues').hidden = false;
    for (const issue of issues) {
      const item = document.createElement('li');
      item.textContent = issue; el('issues').querySelector('ul').append(item);
    }
  }

  el('drc-count').textContent = (summary.drc.passed ? '通过' : '未通过') + ' · ' + rows.length + ' 项';
  const counts = new Map();
  const padCounts = new Map();
  for (const row of rows) {
    counts.set(row.net, (counts.get(row.net) || 0) + 1);
    if (row.pad) padCounts.set(row.pad, (padCounts.get(row.pad) || 0) + 1);
  }
  const nets = [...counts.keys()].sort();
  const net = el('net'), finding = el('finding');
  net.add(new Option('全部网络', ''));
  for (const [index, name] of nets.entries()) {
    net.add(new Option((name || '无网络') + ' · ' + counts.get(name), String(index)));
  }
  function selectFinding() {
    selectedSilk = null;
    silkFinding.value = '';
    selected = finding.value === '' ? null : rows[Number(finding.value)];
    const point = selected?.pointMm;
    if (point) {
      if (selected.layer !== 12) bottom = selected.layer === 2;
      [cx, cy] = point;
      zoom = Math.min(32, Math.max(1, Math.min(width, height) / 8));
    } else fit();
    drawLayers();
    const detail = el('detail');
    if (!selected) {
      const located = rows.filter(row => row.pointMm).length;
      detail.textContent = rows.length ? located + ' 项可定位到制造图层。' : '原生报告中没有检查项。';
    } else {
      const location = point ? selected.pad + ' · ' + point.map(n => n.toFixed(3)).join(', ') + ' mm' :
        (gerber.passed ? '此项没有可核实的焊盘位置。' : 'Gerber 核对受阻，已暂停焊盘定位。');
      detail.textContent = [location, selected.ruleName, selected.message].filter(Boolean).join('  ');
    }
  }
  function listFindings() {
    finding.replaceChildren(new Option('选择检查项', ''));
    rows.forEach((row, i) => {
      if (net.value !== '' && row.net !== nets[Number(net.value)]) return;
      const repeatedPad = row.pointMm && padCounts.get(row.pad) > 1;
      const location = repeatedPad ? row.pointMm.map(n => n.toFixed(3)).join(', ') + ' mm' : '';
      const label = [row.pad || row.rule, row.net, row.pointMm ? sideName(row.layer) : '无定位', location].filter(Boolean).join(' · ');
      finding.add(new Option(label, String(i)));
    });
    selectFinding();
  }
  net.onchange = listFindings;
  finding.onchange = () => {
    selectFinding();
    if (selected?.pointMm && matchMedia('(max-width:820px)').matches) {
      canvas.scrollIntoView({block:'center'});
    }
  };
  colors.onchange = drawSilk;
  silkFinding.onchange = () => {
    const index = silkFinding.value;
    finding.value = '';
    selectFinding();
    if (index === '') return;
    silkFinding.value = index;
    selectedSilk = silkRows[Number(index)];
    bottom = selectedSilk.side === 'bottom';
    choices.set(bottom ? 'gbo' : 'gto', true);
    colors.checked = true;
    const [x,y,X,Y] = selectedSilk.boundsMm;
    cx = (x+X)/2; cy = (y+Y)/2;
    zoom = Math.max(1, Math.min(48, width/Math.max((X-x)*4, 2), height/Math.max((Y-y)*4, 2)));
    drawLayers();
    if (matchMedia('(max-width:820px)').matches) canvas.scrollIntoView({block:'center'});
  };
  el('filters').hidden = !rows.length;

  function setSide(value) {
    if (value === bottom) return;
    bottom = value;
    selectedSilk = null;
    silkFinding.value = '';
    if (selected?.pointMm && selected.layer !== 12) {
      finding.value = ''; selectFinding();
    } else drawLayers();
  }
  el('top').onclick = () => setSide(false);
  el('bottom').onclick = () => setSide(true);
  el('mirror').onchange = () => {
    if (bottom) mirrorBottom = el('mirror').checked;
    drawLayers();
  };
  el('fit').onclick = fit;
  function changeZoom(factor, anchor) {
    const next = Math.max(0.5, Math.min(64, zoom * factor));
    if (anchor) {
      cx += (anchor.x - cx) * (1 - zoom / next);
      cy += (anchor.y - cy) * (1 - zoom / next);
    }
    zoom = next; camera();
  }
  el('plus').onclick = () => changeZoom(1.5);
  el('minus').onclick = () => changeZoom(1 / 1.5);
  function worldPoint(event) {
    return new DOMPoint(event.clientX, event.clientY).matrixTransform(world.getScreenCTM().inverse());
  }
  canvas.addEventListener('wheel', event => {
    event.preventDefault();
    changeZoom(event.deltaY < 0 ? 1.2 : 1 / 1.2, worldPoint(event));
  }, {passive:false});
  canvas.onpointerdown = event => {
    if (event.button !== 0 || !event.isPrimary) return;
    drag = {id:event.pointerId, point:worldPoint(event)};
    canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    if (!drag || event.pointerId !== drag.id) return;
    const p = worldPoint(event);
    cx += drag.point.x - p.x; cy += drag.point.y - p.y; camera();
  };
  canvas.onlostpointercapture = event => { if (event.pointerId === drag?.id) drag = null; };
  new ResizeObserver(camera).observe(canvas);
  listFindings();
})();
