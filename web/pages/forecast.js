/* People Analytics 상세 > 전망: live forecast (GET /api/analytics/forecast). Confirmed / data-based / user assumption kept apart. */
window.renderForecast = async (el) => {
  const E = App.esc, F = App.fmt, T = App.table;
  const LAYER = {conf: ['확정 일정', '#8C929B'], data: ['데이터 기반 예측', '#245D99'], scen: ['사용자 가정', '#C99A06']};
  const tag = k => `<span class="fc-tag" style="--c:${LAYER[k][1]}">${LAYER[k][0]}</span>`;
  el.innerHTML = '<div id="fcmain"><div class="empty">전망 계산 중…</div></div><div id="fco"></div>';
  const main = el.querySelector('#fcmain');
  let d = await App.api('/api/analytics/forecast');
  const draw = () => {
    const best = H => (d.backtest.find(b => b.horizon === H && b.best) || {}).window;
    const dflt = d.defaults, used = d.assumptions_used, comp = 'raise_pct' in used;
    const inp = (k, label, unit, step) => `<label>${label}<span class="fc-in"><input type="number" name="${k}" step="${step}" value="${used[k] ?? ''}">${unit}</span>
      <small>데이터 기본값 ${dflt[k].value ?? '미확인'}${unit} · ${E(dflt[k].basis)} (n=${dflt[k].n})</small></label>`;
    main.innerHTML = `<div class="panel"><div class="ph"><h2>인력 전망 3 · 6 · 12개월</h2><span class="muted">기준일 ${E(d.as_of)} · 현재 재직 ${F(d.headcount)}명 · 완결 월 ${d.complete_months}개</span></div>
        <div class="fc-legend">${tag('conf')} 이미 등록·확정된 입퇴사만 ${tag('data')} 과거 월평균 순증 추세 ${tag('scen')} 아래 입력한 충원율·퇴사율·인상률</div>
        <div class="fc-cards">${d.rows.map(r => `<div class="fc-card"><h4>${r.horizon}개월 후 <small>${E(r.date)}</small></h4>
          <div class="fc-v" style="--c:${LAYER.conf[1]}"><span>확정</span><b>${F(r.confirmed_hc)}</b><em>+${r.confirmed_hires} / −${r.confirmed_exits}</em></div>
          <div class="fc-v" style="--c:${LAYER.data[1]}"><span>데이터 (${best(r.horizon) ? `최근 ${best(r.horizon)}개월` : '—'})</span><b>${best(r.horizon) ? F(r.data_hc[best(r.horizon)], 1) : '미확인'}</b><em>과거 오차가 가장 작은 방법</em></div>
          <div class="fc-v" style="--c:${LAYER.scen[1]}"><span>가정</span><b>${F(r.scenario_hc, 1)}</b><em>충원 +${F(r.scenario_fill, 1)} · 추가 퇴사 −${F(r.scenario_extra_exits, 1)}</em></div>
          ${r.scenario_base_krw !== undefined ? `<div class="fc-cost">가정 인건비 (기본연봉 run-rate) <b>${App.won(r.scenario_base_krw, {short: true})}</b></div>` : ''}</div>`).join('')}</div>
        <div id="fcc" class="chart" style="height:300px"></div></div>
      <div class="grid2"><div class="panel"><h2>${tag('scen')} 시나리오</h2><div class="sub">값을 바꾸고 다시 계산하면 사용자 가정만 바뀝니다. 확정·데이터 기반 값은 그대로입니다.</div>
        <form id="fcf" class="fc-form">${inp('fill_pct', '채용 충원율', '%', 'any')}${inp('exit_pct', '월간 퇴사율', '%', 'any')}${comp ? inp('raise_pct', '연봉 인상률', '%', 'any') : '<div class="hint">연봉 인상률·인건비는 보상 분석 권한(analytics.comp) 계정에서만 표시됩니다.</div>'}
          <div class="acts"><button class="primary">다시 계산</button><button type="button" id="fcr">데이터 기본값으로</button></div></form>
        ${comp ? `<div class="hint">현재 기본연봉 run-rate ${App.won(d.base_run_rate_krw)} · 1인 평균 ${App.won(d.avg_base_krw)} (KRW 환산, USD×가상 환율)</div>` : ''}</div>
      <div class="panel"><h2>${tag('data')} 예측 방법 비교 · 백테스트</h2><div class="sub">MAE = 과거 각 시점에서 같은 방법으로 예측했을 때 실제 월말 인원과의 평균 오차(명)</div>
        ${T([{key: 'method', label: '방법'}, ...[3, 6, 12].flatMap(H => [{key: 'p' + H, label: `${H}개월 예측`, num: 1}, {key: 'm' + H, label: `MAE`, num: 1, render: r => r['m' + H] == null ? '—' : `<span class="nw">${r['b' + H] ? '✓ ' : ''}${F(r['m' + H], 2)}</span>`}])],
          [0, 3, 6, 12].map(w => Object.assign({method: w ? `최근 ${w}개월 평균 (월 ${F(d.recent_net[w], 2)}명)` : '변화 없음 (기준선)'},
            ...[3, 6, 12].map(H => { const b = d.backtest.find(x => x.horizon === H && x.window === w), r = d.rows.find(x => x.horizon === H);
              return {['p' + H]: w ? r.data_hc[w] : d.headcount, ['m' + H]: b.mae, ['b' + H]: b.best}; }))))}
        <div class="hint">✓ = 해당 기간에서 오차가 가장 작은 방법. 과거 오차가 미래 정확도를 보장하지 않습니다.</div></div></div>
      <div class="panel"><h2>계산 방법과 한계</h2><ul class="fc-notes">${d.notes.map(n => `<li>${E(n)}</li>`).join('')}<li>사용자 가정의 TO는 이미 승인된 TO만 포함합니다. 이후 새로 승인될 TO는 반영하지 않아 12개월 값이 6개월보다 낮을 수 있습니다.</li></ul></div>`;
    const hist = d.history.slice(-24), last = hist[hist.length - 1].month, fut = [];
    for (let i = 1; i <= 12; i++) { const [y, m] = last.split('-').map(Number), x = new Date(y, m - 1 + i, 1); fut.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`); }
    const xs = [...hist.map(h => h.month + (h.partial ? '*' : '')), ...fut], at = H => hist.length - 1 + H;
    const line = (name, color, pick, dash) => ({type: 'line', name, connectNulls: true, symbolSize: 8, lineStyle: {width: 2, type: dash, color}, itemStyle: {color},
      data: xs.map((_, i) => i === hist.length - 1 ? d.headcount : (d.rows.find(r => at(r.horizon) === i) ? pick(d.rows.find(r => at(r.horizon) === i)) : null))});
    App.chart(document.getElementById('fcc'), {legend: {top: 0, icon: 'roundRect'}, grid: {left: 44, right: 16, top: 36, bottom: 28},
      xAxis: {type: 'category', data: xs, axisTick: {show: false}, axisLabel: {color: '#8C929B', fontSize: 11}}, yAxis: {type: 'value', scale: true, splitLine: {lineStyle: {color: '#EEF0F3'}}, axisLabel: {color: '#8C929B'}},
      series: [{type: 'line', name: '실제 월말 인원', data: hist.map(h => h.headcount), showSymbol: false, lineStyle: {width: 2, color: '#22252A'}, itemStyle: {color: '#22252A'}},
        line(LAYER.conf[0], LAYER.conf[1], r => r.confirmed_hc, 'dashed'),
        line(LAYER.data[0] + ' (최소 MAE)', LAYER.data[1], r => best(r.horizon) ? r.data_hc[best(r.horizon)] : null, 'dashed'),
        line(LAYER.scen[0], LAYER.scen[1], r => r.scenario_hc, 'solid')]});
    const f = el.querySelector('#fcf');
    f.onsubmit = async e => { e.preventDefault(); const q = new URLSearchParams(Object.entries(App.form(f)).filter(([, v]) => v !== '' && v != null));
      try { d = await App.api('/api/analytics/forecast?' + q); draw(); } catch (x) { App.toast(x.message, true); } };
    el.querySelector('#fcr').onclick = async () => { d = await App.api('/api/analytics/forecast'); draw(); };
  };
  draw();
  if (window.renderOrgReport) window.renderOrgReport(el.querySelector('#fco')).catch(x => { el.querySelector('#fco').innerHTML = `<div class="note">${E(x.message)}</div>`; });
};
