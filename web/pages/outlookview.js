/* 인사 전망 · 사전 대응 renderer, shared by People Analytics (all cards) and the home / Executive Report (top items).
   Input = GET /api/analytics/outlook (or the copy frozen in a report run). Every value shows its kind: 실제 · 확정 일정 · 통계적 예측 · 가정 시뮬레이션. */
window.OutlookView = (() => {
  const E = App.esc, F = App.fmt;
  const KIND = {ACTUAL: '실제', CONFIRMED: '확정 일정', FORECAST: '통계적 예측', SIMULATION: '가정 시뮬레이션'};
  const SEC = {PRIORITY: '우선 검토', PREPARE: '사전 준비', LONG_TERM: '중장기 전망'};
  const kind = k => `<span class="ds-kind k-${E(k)}" title="${E(KIND[k])}">${E(KIND[k])}</span>`;
  const val = (v, u) => v === null || v === undefined ? '<span class="blank">—</span>'
    : Array.isArray(v) ? `${F(v[0])}~${F(v[1])}${E(u)}` : u === 'KRW' ? App.won(v) : typeof v === 'number' ? `${F(v, Number.isInteger(v) ? 0 : 1)}${E(u)}` : E(v);
  const cellv = v => v === null || v === undefined ? '<span class="blank">—</span>' : typeof v === 'number' ? F(v, Number.isInteger(v) ? 0 : 1) : E(v);
  const secTag = s => `<span class="tag ${s === 'PRIORITY' ? 't-bad' : s === 'PREPARE' ? 't-warn' : 't-mute'}">${E(SEC[s])}</span>`;
  const card = (c, {compact = false} = {}) => `<article class="ds-finding s-${E(c.section)}${compact ? ' compact' : ''}" id="ol-${E(c.id)}">
    <header><span class="no">${E(c.no)}</span><h3>${E(c.title)}</h3>${secTag(c.section)}${c.status === 'PARTIAL' ? '<span class="tag t-mute" title="일부 항목은 데이터가 없어 분석하지 않음">일부 분석 불가</span>' : ''}</header>
    <dl><dt>현재 상태</dt><dd>${E(c.current)}</dd><dt>예상 변화</dt><dd>${E(c.change)}</dd><dt>발생 예상 시점</dt><dd>${E(c.when)}</dd>
      ${compact ? '' : `<dt>분석 근거</dt><dd>${E(c.basis)}</dd>${c.rule ? `<dt>점검 기준</dt><dd>${E(c.rule)}</dd>` : ''}`}<dt>권장 대응</dt><dd class="act">${E(c.action)}</dd></dl>
    ${compact ? '' : `<div class="vals">${c.values.map(v => `<div>${kind(v.kind)}<span>${E(v.label)}</span><b>${val(v.value, v.unit)}</b>${v.note ? `<small>${E(v.note)}</small>` : ''}</div>`).join('')}</div>`}
    ${!compact && c.missing.length ? `<ul class="miss">${c.missing.map(m => `<li><b>분석 불가</b> · ${E(m.reason)} → 필요한 데이터: ${E(m.need)}</li>`).join('')}</ul>` : ''}
    ${!compact && c.rows && c.rows.length ? `<details><summary>근거 표 (${c.rows.length}행)</summary>${App.table(c.columns.map(([k, l]) => ({key: k, label: l, num: c.rows.some(r => typeof r[k] === 'number'), render: r => cellv(r[k])})), c.rows)}</details>` : ''}
    <div class="ai" data-ai="${E(c.id)}" hidden></div>
    ${compact ? `<div><a class="btn sm" href="outlook.html#ol-${E(c.id)}">근거 보기 →</a></div>` : c.href ? `<div><a class="btn sm" href="${E(c.href)}">관련 화면 →</a></div>` : ''}</article>`;
  const legend = () => `<span class="muted">값 구분:</span> ${Object.keys(KIND).map(kind).join(' ')}`;
  // home / report: the frozen top items, compact
  const top = (o, {link = 'outlook.html'} = {}) => {
    const ids = o.top || [], cs = ids.map(i => o.cards.find(c => c.id === i)).filter(Boolean);
    return cs.length ? `<div class="ds-findings">${cs.map(c => card(c, {compact: true})).join('')}</div>
      <div class="hint">기준일 ${E(o.as_of)} · 규칙 기반 (AI 아님) · 개인별 예측 없음 · <a href="${E(link)}">전체 ${o.cards.length}개 항목과 근거 →</a></div>` : App.ds.empty('표시할 항목 없음');
  };
  return {KIND, SEC, kind, card, legend, top, val};
})();
