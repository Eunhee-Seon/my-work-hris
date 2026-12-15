/* 조직 규모 전망 리포트 (GET /api/analytics/org-forecast): 본부별 3·6·12개월 추세와 과거 오차 범위, 확정 일정, 미충원 TO.
   인쇄/PDF와 CSV로 내보낼 수 있습니다. 계산은 서버(Python)에서 하고 화면은 표시만 합니다. */
window.renderOrgReport = async (el) => {
  const E = App.esc, F = App.fmt;
  el.innerHTML = '<div class="empty">조직 규모 전망 계산 중…</div>';
  const d = await App.api('/api/analytics/org-forecast');
  const H = d.horizons, t = d.total, r12 = rs => rs.find(r => r.horizon === 12);
  const rng = r => r.trend_hc === null ? '<span class="blank">산출 불가</span>' : `<b>${F(r.trend_hc, 0)}</b> <span class="muted">${F(r.low, 0)}~${F(r.high, 0)}</span>`;
  const chg = (a, b) => { const x = Math.round(b - a); return `${x > 0 ? '+' : ''}${F(x)}`; };
  el.innerHTML = `<div class="panel org-report" id="orgrep">
    <div class="ph"><h2>조직 규모 전망 리포트</h2><span class="muted">기준일 ${E(d.as_of)} · 완결 월 ${d.complete_months}개 · 본부 단위</span>
      <div class="acts no-print"><button class="sm" id="orPrint">인쇄 / PDF</button><button class="sm" id="orCsv">CSV 내려받기</button></div></div>
    <div class="or-head">${t.rows.map(r => `<div class="or-card"><h4>${r.horizon}개월 후 <small>${E(r.date)}</small></h4>
        <div class="or-big">${F(r.trend_hc, 0)}<small>명</small></div><div class="muted">추세 범위 ${F(r.low, 0)}~${F(r.high, 0)} · 현재 대비 ${chg(t.headcount, r.trend_hc)}</div>
        <div class="hint">확정 일정만 ${F(r.confirmed_hc)}명 · 기한 내 미충원 TO ${F(r.open_to)}건 · 최근 ${r.window}개월 평균(월 ${F(r.monthly_change, 2)}명), MAE ${F(r.mae, 1)}명</div></div>`).join('')}
      <div class="or-card now"><h4>현재</h4><div class="or-big">${F(t.headcount)}<small>명</small></div><div class="muted">본부 ${d.units.filter(u => u.headcount).length}개 · 팀 ${d.teams.length}개</div></div></div>
    <div id="orc" class="chart" style="height:260px"></div>
    ${App.table([{key: 'name', label: '본부', render: u => `${E(u.name)}${u.small ? ' <span class="tag t-warn" title="인원이 적어 오차가 큼">소규모</span>' : ''}${u.current ? '' : ' <span class="tag t-mute">현재 인원 없음</span>'}`},
      {key: 'headcount', label: '현재', num: 1},
      ...H.map(h => ({key: 'h' + h, label: `${h}개월 (범위)`, num: 1, render: u => rng(u.rows.find(r => r.horizon === h))})),
      {key: 'c12', label: '12개월 변화', num: 1, render: u => r12(u.rows).trend_hc === null ? '' : chg(u.headcount, r12(u.rows).trend_hc)},
      {key: 'conf', label: '확정 (12개월)', num: 1, render: u => `${F(r12(u.rows).confirmed_hc)} <span class="muted">(${chg(0, r12(u.rows).confirmed_change)})</span>`},
      {key: 'to', label: '미충원 TO', num: 1, render: u => F(r12(u.rows).open_to)},
      {key: 'm', label: '방법 · MAE (12개월)', render: u => r12(u.rows).window ? `최근 ${r12(u.rows).window}개월 · ±${F(r12(u.rows).mae, 1)}` : '—'}],
      d.units.filter(u => u.headcount || r12(u.rows).open_to), {empty: '본부 없음'})}
    <div class="hint">본부별 추세의 합은 전사 추세와 다를 수 있습니다(본부마다 다른 기간 평균을 쓰기 때문). 전사 값은 전사 월말 인원으로 따로 계산합니다.</div>
    <details class="fold"><summary>팀별 현재 인원 <span class="muted">(예측하지 않음)</span></summary>
      ${App.table([{key: 'unit', label: '본부', render: x => E((d.units.find(u => u.unit === x.unit) || {}).name || x.unit)}, {key: 'org_name', label: '팀/조직'}, {key: 'headcount', label: '현재 인원', num: 1}], d.teams)}</details>
    <h3 class="or-h3">계산 방법과 한계</h3><ul class="fc-notes">${d.notes.map(n => `<li>${E(n)}</li>`).join('')}</ul></div>`;
  // chart: company month-end HC (24 months) + trend with past-error band
  const hist = t.history, last = hist[hist.length - 1].month, fut = [];
  for (let i = 1; i <= 12; i++) { const [y, m] = last.split('-').map(Number), x = new Date(y, m - 1 + i, 1); fut.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`); }
  const xs = [...hist.map(h => h.month), ...fut], at = h => hist.length - 1 + h;
  const pick = f => xs.map((_, i) => i === hist.length - 1 ? hist[hist.length - 1].hc : (t.rows.find(r => at(r.horizon) === i) ? f(t.rows.find(r => at(r.horizon) === i)) : null));
  App.chart(document.getElementById('orc'), {legend: {top: 0, icon: 'roundRect'}, grid: {left: 44, right: 16, top: 36, bottom: 28},
    xAxis: {type: 'category', data: xs, axisTick: {show: false}, axisLabel: {color: '#8C929B', fontSize: 11}},
    yAxis: {type: 'value', scale: true, splitLine: {lineStyle: {color: '#EEF0F3'}}, axisLabel: {color: '#8C929B'}},
    series: [{type: 'line', name: '실제 월말 인원 (전사)', data: hist.map(h => h.hc), showSymbol: false, lineStyle: {width: 2, color: '#22252A'}, itemStyle: {color: '#22252A'}},
      {type: 'line', name: '추세', data: pick(r => r.trend_hc), connectNulls: true, symbolSize: 8, lineStyle: {width: 2, type: 'dashed', color: '#245D99'}, itemStyle: {color: '#245D99'}},
      {type: 'line', name: '과거 오차 범위', data: pick(r => r.high), connectNulls: true, showSymbol: false, lineStyle: {width: 1, color: '#A9C4E2'}, itemStyle: {color: '#A9C4E2'}},
      {type: 'line', name: '과거 오차 범위', data: pick(r => r.low), connectNulls: true, showSymbol: false, lineStyle: {width: 1, color: '#A9C4E2'}, itemStyle: {color: '#A9C4E2'}},
      {type: 'line', name: '확정 일정만', data: pick(r => r.confirmed_hc), connectNulls: true, symbolSize: 6, lineStyle: {width: 1.5, type: 'dotted', color: '#8C929B'}, itemStyle: {color: '#8C929B'}}]});
  document.getElementById('orPrint').onclick = () => { el.querySelectorAll('details').forEach(x => { x.open = true; }); document.body.classList.add('print-org'); window.print(); setTimeout(() => document.body.classList.remove('print-org'), 500); };
  document.getElementById('orCsv').onclick = () => {
    const head = ['본부', '현재', ...H.flatMap(h => [`${h}개월_추세`, `${h}개월_하한`, `${h}개월_상한`, `${h}개월_확정`, `${h}개월_미충원TO`, `${h}개월_방법(개월)`, `${h}개월_MAE`]), '소규모'];
    const row = (name, hc, rows, small) => [name, hc, ...H.flatMap(h => { const r = rows.find(x => x.horizon === h); return [r.trend_hc, r.low, r.high, r.confirmed_hc, r.open_to, r.window, r.mae]; }), small ? 'Y' : ''];
    const lines = [head, row('전사', t.headcount, t.rows, false), ...d.units.map(u => row(u.name, u.headcount, u.rows, u.small))];
    const csv = '﻿' + `# 조직 규모 전망 (기준일 ${d.as_of}, 합성 데이터). 범위=±과거 백테스트 MAE, 신뢰구간 아님\n` + lines.map(l => l.map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], {type: 'text/csv'})); a.download = `org_forecast_${d.as_of}.csv`; a.click(); };
};
