/* 인사 전망 · 사전 대응 renderer, shared by People Analytics (all items) and the home / Executive Report (top issues).
   Input = GET /api/analytics/outlook (or the copy frozen in a report run). Each item reads: conclusion → situation → chart or table →
   what HR should review → basis and assumptions (folded). Values keep their kind: 실제 · 확정 일정 · 통계적 예측 · 가정 시뮬레이션.
   Frozen runs made before the report-style text existed (no headline) fall back to the short fields. */
window.OutlookView = (() => {
  const E = App.esc, F = App.fmt;
  const KIND = {ACTUAL: '실제', CONFIRMED: '확정 일정', FORECAST: '통계적 예측', SIMULATION: '가정 시뮬레이션'};
  const SEC = {PRIORITY: '우선 검토', PREPARE: '사전 준비', LONG_TERM: '중장기 전망'};
  const LEVEL = {PRIORITY: ['긴급', 't-bad'], PREPARE: ['주의', 't-warn'], LONG_TERM: ['참고', 't-mute']};
  const SERIES = ['var(--ds-data-1)', 'var(--ds-data-2)', 'var(--ds-data-3)'];
  const kind = k => `<span class="ds-kind k-${E(k)}" title="${E(KIND[k])}">${E(KIND[k])}</span>`;
  const level = s => `<span class="tag ${LEVEL[s][1]}">${LEVEL[s][0]}</span>`;
  const people = (v, u, k) => u === '명' && (k === 'FORECAST' || k === 'SIMULATION') && typeof v === 'number' && !Number.isInteger(v);
  // head-count forecasts show whole people; the computed value stays on hover
  const val = (v, u, k) => v === null || v === undefined ? '<span class="blank">—</span>'
    : Array.isArray(v) ? `${F(v[0])}~${F(v[1])}${E(u)}` : u === 'KRW' ? App.won(v)
    : people(v, u, k) ? `<span title="계산값 ${E(F(v, 1))}${E(u)}">${F(Math.round(v))}${E(u)}</span>`
    : typeof v === 'number' ? `${F(v, Number.isInteger(v) ? 0 : 1)}${E(u)}` : E(v);
  const cellv = v => v === null || v === undefined || v === '' ? '<span class="blank">—</span>' : typeof v === 'number' ? F(v, Number.isInteger(v) ? 0 : 1) : E(v);
  const num = (v, u) => u === 'KRW' ? App.wonText(v, {short: true}) : `${F(v, Number.isInteger(v) ? 0 : 1)}${u === '%' ? '%' : u ? u : ''}`;
  const legacy = c => !c.headline;

  // ---- visuals (data → marks by code; one axis; text in text colour; hover = title)
  function line(v) {
    const W = 600, H = 200, L = 56, R = 168, T = 14, B = 28, xs = v.x, n = xs.length;
    const all = v.series.flatMap(s => s.values).filter(x => x !== null && x !== undefined);
    let lo = Math.min(...all), hi = Math.max(...all);
    const padv = (hi - lo) * 0.12 || Math.abs(hi) * 0.05 || 1; lo -= padv; hi += padv;
    const X = i => L + (W - L - R) * (n === 1 ? 0.5 : i / (n - 1)), Y = y => T + (H - T - B) * (1 - (y - lo) / (hi - lo));
    const ticks = [0, 0.5, 1].map(t => lo + (hi - lo) * t);
    const grid = ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}" class="g"/><text x="${L - 6}" y="${Y(t) + 4}" class="ax" text-anchor="end">${E(v.unit === 'KRW' ? num(t, 'KRW') : F(Math.round(t)))}</text>`).join('');
    const xl = xs.map((x, i) => (n <= 6 || i % 3 === 0 || i === n - 1) ? `<text x="${X(i)}" y="${H - 8}" class="ax" text-anchor="middle">${E(x)}</text>` : '').join('');
    const ends = [];
    const paths = v.series.map((s, si) => {
      const pts = s.values.map((y, i) => y === null || y === undefined ? null : [X(i), Y(y), y, i]).filter(Boolean);
      const col = SERIES[si % SERIES.length], dash = s.kind === 'FORECAST' || s.kind === 'SIMULATION' ? ' stroke-dasharray="5 4"' : '';
      const last = pts[pts.length - 1];
      if (last) ends.push({y: last[1], txt: `${s.name} ${num(last[2], v.unit)}`, col});
      return `<path d="${pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('')}" fill="none" stroke="${col}" stroke-width="2"${dash}/>`
        + pts.map(p => `<circle cx="${p[0]}" cy="${p[1]}" r="4" fill="${col}" stroke="var(--ds-surface)" stroke-width="2"><title>${E(`${s.name} · ${xs[p[3]]}: ${num(p[2], v.unit)}`)}</title></circle>`).join('');
    }).join('');
    ends.sort((a, b) => a.y - b.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 14) ends[i].y = ends[i - 1].y + 14;   // keep end labels apart
    const labels = ends.map(e => `<text x="${W - R + 8}" y="${e.y + 4}" class="lb" fill="var(--ds-text)">${E(e.txt)}</text>`).join('');
    const legend = v.series.length > 1 ? `<div class="ol-legend">${v.series.map((s, i) => `<span><i style="background:${SERIES[i % SERIES.length]}"></i>${E(s.name)} ${kind(s.kind)}</span>`).join('')}</div>` : '';
    return `<figure class="ol-viz"><figcaption>${E(v.title)}</figcaption>${legend}<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${E(v.title)}">${grid}${xl}${paths}${labels}</svg></figure>`;
  }
  function bars(v) {
    const items = v.items.filter(i => i.value !== null && i.value !== undefined);
    if (!items.length) return '';
    const max = Math.max(...items.map(i => i.value), v.ref ? v.ref.value : 0) || 1;
    const ref = v.ref && v.ref.value !== null && v.ref.value !== undefined ? v.ref : null;
    return `<figure class="ol-viz"><figcaption>${E(v.title)}${v.kind ? ' ' + kind(v.kind) : ''}</figcaption><div class="ol-bars">${items.map(i => `
      <div class="r" title="${E(`${i.label}: ${num(i.value, v.unit)}${i.note ? ` (${i.note})` : ''}`)}"><span class="l">${E(i.label)}</span>
        <span class="t"><b style="width:${(i.value / max * 100).toFixed(1)}%"></b>${ref ? `<em style="left:${(ref.value / max * 100).toFixed(1)}%"></em>` : ''}</span>
        <span class="v">${E(num(i.value, v.unit))}${i.note ? `<small>${E(i.note)}</small>` : ''}</span></div>`).join('')}</div>
      ${ref ? `<div class="ol-foot"><em class="refkey"></em> ${E(ref.label)} ${E(num(ref.value, v.unit))}</div>` : ''}${v.foot ? `<div class="ol-foot">${E(v.foot)}</div>` : ''}</figure>`;
  }
  const timeline = v => `<figure class="ol-viz"><figcaption>${E(v.title)}${v.kind ? ' ' + kind(v.kind) : ''}</figcaption>
    ${v.items.length ? `<ol class="ol-tl">${v.items.map(i => `<li class="${i.value ? '' : 'z'}"><span class="d">${E(i.label)}</span><b>${E(num(i.value, v.unit))}</b>${i.value_label ? `<span class="k">${E(i.value_label)}</span>` : ''}${i.note ? `<small>${E(i.note)}</small>` : ''}</li>`).join('')}</ol>` : App.ds.empty('예정된 일정 없음')}</figure>`;
  const tbl = v => `<figure class="ol-viz"><figcaption>${E(v.title)}</figcaption>${App.table(v.columns.map(([k, l]) => ({key: k, label: l, num: v.rows.some(r => typeof r[k] === 'number'), render: r => cellv(r[k])})), v.rows, {empty: v.empty || '해당 없음'})}</figure>`;
  const visual = v => !v ? '' : v.type === 'line' ? line(v) : v.type === 'bars' ? bars(v) : v.type === 'timeline' ? timeline(v) : v.type === 'table' ? tbl(v) : '';
  const compare = cp => !cp ? '' : `<figure class="ol-viz ol-compare"><figcaption>${E(cp.title)}</figcaption>
    ${App.table(cp.columns.map(([k, l]) => ({key: k, label: l, render: r => k === 'method' ? `${E(r.method)} ${kind(r.kind)}` : cellv(r[k])})), cp.rows)}
    <p class="ol-note"><b>결과가 다른 이유와 활용</b> · ${E(cp.note)}</p></figure>`;

  const basis = c => `<details class="ol-basis"><summary>산출 근거 · 가정 · 점검 기준</summary>
    <div class="vals">${c.values.map(v => `<div>${kind(v.kind)}<span>${E(v.label)}</span><b>${val(v.value, v.unit, v.kind)}</b>${v.note ? `<small>${E(v.note)}</small>` : ''}</div>`).join('')}</div>
    <p><b>계산 방법</b> · ${E(c.basis)}</p>${c.rule ? `<p><b>점검 기준</b> · ${E(c.rule)}</p>` : ''}${c.impact_rule ? `<p><b>긴급 분류 기준</b> · ${E(c.impact_rule)}</p>` : ''}
    ${c.rows && c.rows.length ? `<details><summary>근거 표 전체 (${c.rows.length}행)</summary>${App.table(c.columns.map(([k, l]) => ({key: k, label: l, num: c.rows.some(r => typeof r[k] === 'number'), render: r => cellv(r[k])})), c.rows)}</details>` : ''}</details>`;

  function card(c) {
    if (legacy(c)) return `<article class="ds-finding s-${E(c.section)}" id="ol-${E(c.id)}"><header><h3>${E(c.title)}</h3>${level(c.section)}</header>
      <p class="ol-hl">${E(c.current)}</p><p class="ol-sit">${E(c.change)} · ${E(c.when)}</p><div class="ol-chk"><b>검토할 사항</b><ul><li>${E(c.action)}</li></ul></div>${basis(c)}</article>`;
    const wide = c.compare || (c.visual && c.visual.type === 'line');
    return `<article class="ds-finding s-${E(c.section)}${wide ? ' wide' : ''}" id="ol-${E(c.id)}">
      <header><h3>${E(c.title)}</h3>${level(c.section)}</header>
      <p class="ol-hl">${E(c.headline)}</p>
      <div class="ol-body"><p class="ol-sit">${E(c.situation)}</p>${visual(c.visual)}</div>
      ${compare(c.compare)}
      ${c.checks.length ? `<div class="ol-chk"><b>HR 검토 사항</b><ul>${c.checks.map(x => `<li>${E(x)}</li>`).join('')}</ul></div>` : ''}
      ${basis(c)}
      ${c.status === 'PARTIAL' ? `<div class="ol-partial">일부 내용은 데이터가 없어 분석하지 않았습니다 · <a href="#ol-gaps">필요한 데이터 보기</a></div>` : ''}
      <div class="ai" data-ai="${E(c.id)}" hidden></div>
      ${c.href ? `<div><a class="btn sm" href="${E(c.href)}">관련 화면 →</a></div>` : ''}</article>`;
  }
  const legend = () => `<span class="muted">값 구분:</span> ${Object.keys(KIND).map(kind).join(' ')}`;
  // the 3-5 issues to read first (outlook page top, home, Executive Report)
  function issues(o, {link = '', full = false} = {}) {
    const cs = (o.top || []).map(i => o.cards.find(c => c.id === i)).filter(Boolean);
    if (!cs.length) return App.ds.empty('표시할 항목 없음');
    return `<ol class="ol-issues">${cs.map(c => `<li class="s-${E(c.section)}">${level(c.section)}<div><b>${E(c.title)}</b>
        <p>${E(legacy(c) ? `${c.current} · ${c.change}` : c.headline)}</p>
        ${full ? '' : `<p class="muted">${E(legacy(c) ? c.action : (c.checks[0] || ''))}</p>`}</div>
        <a class="btn sm" href="${E(link)}#ol-${E(c.id)}">${full ? '자세히' : '근거'} →</a></li>`).join('')}</ol>`;
  }
  const top = (o, {link = 'outlook.html'} = {}) => issues(o, {link}) + `<div class="hint">기준일 ${E(o.as_of)} · 규칙 기반 (AI 아님) · 개인별 예측 없음 · <a href="${E(link)}">전체 ${o.cards.length}개 항목과 근거 →</a></div>`;
  return {KIND, SEC, LEVEL, kind, level, card, legend, top, issues, val};
})();
