/* People Analytics > 인건비 (추정). basis is always shown; estimates never mixed with payroll actuals (none in the DB). Small groups show n only. */
App.page({title: '인건비 분석', crumb: [['summary.html', 'People Analytics'], '인건비'],
  desc: '월말 재직자의 기본연봉 + 목표 PBB로 계산한 추정 인건비입니다. 실제 지급액이 아니며, 원인을 판정하지 않습니다',
  render: async (el, {today}) => {
    const E = App.esc, F = App.fmt, ds = App.ds, P = Object.fromEntries(App.qs);
    const DIM = {org: '조직', function: '직군(조직 기능)', position: '직책', degree: '최종학력', exp: '실무경력', tenure: '근속기간', country: '근무 국가'};
    const won = v => v === null || v === undefined ? '<span class="blank">n<5</span>' : `₩${F(Math.round(v / 1e6))}M`;
    const pct = v => v === null || v === undefined ? '<span class="blank">—</span>' : `${v > 0 ? '+' : ''}${F(v, 2)}%`;
    const opts = (o, v) => Object.entries(o).map(([k, l]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${E(l)}</option>`).join('');
    const cur = today.slice(0, 7);
    el.innerHTML = `<form class="ds-filterbar" role="search" id="f">
        <label>기간 시작<input type="month" name="from" value="${E(P.from || '')}" max="${cur}"></label>
        <label>기간 끝<input type="month" name="to" value="${E(P.to || cur)}" max="${cur}"></label>
        <label>기준 월<input type="month" name="month" value="${E(P.month || cur)}" max="${cur}"></label>
        <label>구분 기준<select name="by">${opts(DIM, P.by || 'org')}</select></label>
        <label>조직 단위<select name="level">${opts({group: '그룹', team: '팀'}, P.level || 'group')}</select></label>
        <label>교차<select name="col"><option value="">없음</option>${opts(DIM, P.col || '')}</select></label>
        <button class="primary">조회</button></form><div id="out"><div class="ds-empty">불러오는 중…</div></div>`;
    const f = document.getElementById('f');
    async function load() {
      const v = App.form(f);
      history.replaceState(null, '', '?' + new URLSearchParams(Object.entries(v).filter(([, x]) => x)));
      const q = s => new URLSearchParams(Object.fromEntries(Object.entries(s).filter(([, x]) => x)));
      const [m, b, br, x] = await Promise.all([App.api('/api/analytics/laborcost?' + q({from: v.from, to: v.to})),
        App.api('/api/analytics/laborcost?' + q({by: v.by, level: v.level, month: v.month})), App.api('/api/analytics/laborcost/bridge?' + q({month: v.month})),
        v.col && v.col !== v.by ? App.api('/api/analytics/laborcost/cross?' + q({row: v.by, col: v.col, level: v.level, month: v.month})) : null]);
      const row = m.rows.find(r => r.month === v.month) || m.rows[m.rows.length - 1] || {};
      const max = Math.max(1, ...br.steps.map(s => Math.abs(s.krw)));
      const cell = (r, c) => x.cells.find(z => z.row === r && z.col === c);
      document.getElementById('out').innerHTML = ds.callout(`<b>추정 인건비</b> (basis: ESTIMATE) · ${E(m.actual_note)} · ${E(m.budget_note)}`, 'info')
        + ds.stats([{label: `월 인건비 (${E(row.month || '')}${row.partial ? ', 기준일까지' : ''})`, value: won(row.monthly_krw)},
          {label: `${E((row.month || '').slice(0, 4))}년 누적`, value: won(row.ytd_krw)},
          {label: '1인당 평균 (연)', value: won(row.avg_annual_krw), sub: `재직 ${F(row.n)}명 · 휴직 ${F(row.on_leave)}명 포함`},
          {label: '1인당 중앙값 (연)', value: won(row.median_annual_krw)}, {label: '전월 대비', value: pct(row.mom_pct)}, {label: '전년 동월 대비', value: pct(row.yoy_pct)}])
        + `<div class="grid2"><div class="panel">${ds.sec('월별 인건비 (추정)', {sub: '막대 = 월 인건비. 마지막 달이 기준일 이전이면 기준일까지'})}<div id="lc1" class="chart"></div></div>
          <div class="panel">${ds.sec('전월 대비 변화 요인', {sub: `${E(br.from_date)} → ${E(br.to_date)} · 산술 분해 (원인 아님)`})}
            <div class="lc-br"><div><span>전월</span><b>${won(br.start_krw)}</b></div>${br.steps.map(s => `<div><span>${E(s.label)}</span><i class="${s.krw < 0 ? 'neg' : ''}" style="width:${Math.abs(s.krw) / max * 60}%"></i><b>${s.krw < 0 ? '−' : '+'}${won(Math.abs(s.krw))}</b></div>`).join('')}
            <div class="tot"><span>이번 달</span><b>${won(br.end_krw)}</b></div></div>
            <ul class="ds-hints"><li>재직자 보상 변경은 전월 환율로, 환율 변동은 같은 사람의 환율 차이만 계산합니다.</li><li>조직 이동은 전체 합계에 영향이 없습니다.</li></ul></div></div>
        <div class="panel">${ds.sec(`${E(b.by_label)}별 인건비${b.by === 'org' ? ` (${v.level === 'team' ? '팀' : '그룹'})` : ''}`, {sub: `${E(b.date)} 기준 · ${b.k}명 미만 집단은 금액 숨김 (${b.suppressed_groups}개) · 합계는 전체 포함`})}
          ${App.table([{key: 'key', label: b.by_label, render: r => r._tot ? '<b>합계</b>' : E(r.key)}, {key: 'n', label: '인원', num: 1}, {key: 'monthly_krw', label: '월 인건비', num: 1, render: r => won(r.monthly_krw)},
            {key: 'avg_annual_krw', label: '1인당 평균 (연)', num: 1, render: r => won(r.avg_annual_krw)}, {key: 'median_annual_krw', label: '중앙값 (연)', num: 1, render: r => r.suppressed ? won(null) : r.median_annual_krw === null ? '<span class="blank">—</span>' : won(r.median_annual_krw)},
            {key: 'yoy_pct', label: '전년 동월 대비', num: 1, render: r => pct(r.yoy_pct)}], [...b.rows, {_tot: 1, key: '', ...b.total, yoy_pct: row.yoy_pct}])}</div>
        ${x ? `<div class="panel">${ds.sec(`교차: ${E(DIM[x.row])} × ${E(DIM[x.col])}`, {sub: `월 인건비 · ${x.k}명 미만 칸은 인원만`})}
          ${App.table([{key: 'r', label: `${DIM[x.row]} / ${DIM[x.col]}`}, ...x.cols.map(c => ({key: c, label: c, num: 1, render: r => { const z = cell(r.r, c); return z ? (z.suppressed ? `<span class="blank">${z.n}명</span>` : `${won(z.monthly_krw)} <span class="muted">(${z.n})</span>`) : ''; }}))], x.rows.map(r => ({r})))}</div>` : ''}
        <details class="fold panel"><summary>월별 표 보기</summary>${App.table([{key: 'month', label: '월', render: r => E(r.month) + (r.partial ? '*' : '')}, {key: 'n', label: '재직', num: 1}, {key: 'on_leave', label: '휴직', num: 1},
          {key: 'base_monthly_krw', label: '기본연봉분', num: 1, render: r => won(r.base_monthly_krw)}, {key: 'pbb_monthly_krw', label: '목표 PBB분', num: 1, render: r => won(r.pbb_monthly_krw)},
          {key: 'monthly_krw', label: '월 인건비', num: 1, render: r => won(r.monthly_krw)}, {key: 'ytd_krw', label: '연 누적', num: 1, render: r => won(r.ytd_krw)},
          {key: 'mom_pct', label: '전월 대비', num: 1, render: r => pct(r.mom_pct)}, {key: 'yoy_pct', label: '전년 동월 대비', num: 1, render: r => pct(r.yoy_pct)}], [...m.rows].reverse())}</details>
        <ul class="ds-hints"><li>${E(m.note)}</li><li>평가등급별 보상은 평가가 명시 연결된 기록만 쓰므로 <a href="perfcomp.html">평가·보상 분석</a>에서 봅니다.</li><li>금액 단위 ₩M = 백만 원, KRW 환산.</li></ul>`;
      App.chart(document.getElementById('lc1'), {xAxis: {type: 'category', data: m.rows.map(r => r.month + (r.partial ? '*' : ''))}, yAxis: {type: 'value', name: '백만 원'},
        tooltip: {trigger: 'axis', valueFormatter: v => `₩${F(v)}M`}, series: [{type: 'bar', name: '월 인건비', data: m.rows.map(r => Math.round(r.monthly_krw / 1e6)), itemStyle: {borderRadius: [4, 4, 0, 0]}}]});
    }
    f.onsubmit = e => { e.preventDefault(); load(); };
    f.querySelectorAll('select').forEach(s => s.onchange = load);
    await load();
  }});
