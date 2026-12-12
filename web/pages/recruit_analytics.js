/* 채용 분석: 기술 통계만. n·정의·기준일 표시, 채널 효과(인과) 주장 없음. */
App.page({title: '채용 분석', crumb: [['recruiting.html', '채용 관리'], '채용 분석'], desc: '관측 기술통계입니다. 표본이 작으면 해석하지 마세요',
  render: async el => {
    const a = await App.api('/api/analytics/recruiting'), E = App.esc, F = App.fmt, T = App.table, D = a.definitions, O = a.offers;
    const krw = v => v === null || v === undefined ? '<span class="blank">—</span>' : `₩${F(v)}`;
    const last = a.time_to_fill[a.time_to_fill.length - 1] || {};
    el.innerHTML = `<div class="note">기준일 ${E(a.as_of)} · TO ${a.n_groups}건 · ${E(a.fx_note)}</div>
      <div class="kpis"><div class="kpi"><b>${F(a.open_positions)}</b><span>미충원 인원 (진행 중 TO)</span></div>
        <div class="kpi"><b>${a.overdue.length}</b><span>목표 입사일 경과 TO</span></div>
        <div class="kpi"><b>${last.median_days ?? '—'}</b><span>${E(last.year || '')} 충원 소요일 중앙값 (n=${last.n || 0})</span></div>
        <div class="kpi"><b>${O.acceptance_pct === null ? '—' : F(O.acceptance_pct, 1) + '%'}</b><span>오퍼 수락률 (응답 ${O.accepted + O.declined}건)</span></div>
        <div class="kpi"><b>${O.base_vs_budget_median_pct === null ? '—' : F(O.base_vs_budget_median_pct, 1) + '%'}</b><span>오퍼 기본연봉 ÷ 예산 중앙값 (n=${O.n_vs_budget})</span></div></div>
      <div class="grid2"><div class="panel"><h2>연도별 충원 소요일</h2><div class="sub">${E(D.time_to_fill)}</div><div id="ct" class="chart"></div>
          ${T([{key: 'year', label: '입사 연도'}, {key: 'n', label: 'n', num: 1}, {key: 'median_days', label: '중앙값(일)', num: 1}, {key: 'p75_days', label: 'P75(일)', num: 1}], a.time_to_fill)}</div>
        <div class="panel"><h2>단계별 소요일 (병목)</h2><div class="sub">${E(D.stages)}</div>
          ${T([{key: 'step', label: '구간'}, {key: 'n', label: 'n', num: 1}, {key: 'median_days', label: '중앙값(일)', num: 1}, {key: 'avg_days', label: '평균(일)', num: 1, d: 1}], a.stage_durations)}
          <h2 style="margin-top:14px">보류 기록</h2>${T([{key: 'requisition_id', label: '채용 건'}, {key: 'days', label: '보류(일)', num: 1}, {key: 'on_hold', label: '현재', render: h => h.on_hold ? `<span class="tag t-warn">보류 중 (${E(h.since)}~)</span>` : '재개'}], a.holds, {empty: '보류 기록 없음'})}</div></div>
      <div class="grid2"><div class="panel"><h2>채용 퍼널 (후보자 기록)</h2><div class="sub">단계에 도달한 후보자 수 (전체 기간, 시드 포함)</div>
          ${T([{key: 'stage', label: '단계'}, {key: 'n', label: '후보자', num: 1}], a.funnel)}
          ${a.funnel_agg.length ? `<h2 style="margin-top:14px">집계 입력분</h2>` + T([{key: 'group_id', label: 'TO', render: r => `<a href="to.html?id=${encodeURIComponent(r.group_id)}">${E(r.group_id)}</a>`}, {key: 'stage', label: '단계'}, {key: 'n', label: '인원', num: 1}, {key: 'as_of_date', label: '기준일'}], a.funnel_agg) : ''}</div>
        <div class="panel"><h2>목표 입사일 경과 TO</h2>${T([{key: 'group_id', label: 'TO', render: r => `<a href="to.html?id=${encodeURIComponent(r.group_id)}">${E(r.group_id)}</a>`}, {key: 'job_title', label: '직무'}, {key: 'org_name', label: '조직'},
          {key: 'target_start_date', label: '목표 입사일'}, {key: 'open', label: '잔여', num: 1}, {key: 'status_ko', label: '상태'}], a.overdue, {empty: '없음'})}</div></div>
      <div class="panel"><h2>채널별 지원 · 입사 · 비용</h2><div class="sub">${E(D.channels)}</div>
        ${T([{key: 'channel', label: '채널'}, {key: 'type_ko', label: '유형'}, {key: 'applicants', label: '지원', num: 1}, {key: 'hires', label: '입사', num: 1}, {key: 'hire_rate_pct', label: '입사/지원', render: r => r.hire_rate_pct === null ? '—' : F(r.hire_rate_pct, 1) + '%'},
          {key: 'direct_krw', label: '직접−환불', num: 1, render: r => krw(r.direct_krw)}, {key: 'shared_alloc_krw', label: '공통 배분', num: 1, render: r => krw(r.shared_alloc_krw)}, {key: 'total_krw', label: '합계', num: 1, render: r => krw(r.total_krw)},
          {key: 'cost_per_hire_krw', label: '입사 1명당', num: 1, render: r => r.cost_per_hire_krw === null ? '<span class="blank">산출 불가</span>' : krw(r.cost_per_hire_krw)}], a.channels)}
        <div class="hint">${E(D.caution)}</div></div>
      <div class="grid2"><div class="panel"><h2>오퍼 결과</h2><div class="sub">${E(D.offers)}</div><ul class="list-plain"><li>전체<span class="r">${O.n}건</span></li><li>수락<span class="r">${O.accepted}</span></li><li>후보자 거절<span class="r">${O.declined}</span></li>
          <li>회사 철회<span class="r">${O.withdrawn}</span></li><li>응답 대기<span class="r">${O.pending}</span></li><li>수락 후 입사 포기<span class="r">${O.no_show ?? 0}</span></li></ul>
          <div class="hint">수락 후 입사 포기는 수락 건에 포함하되 입사로 세지 않습니다.</div></div>
        <div class="panel"><h2>오퍼 거절 사유 (10분류)</h2>${T([{key: 'reason', label: '사유'}, {key: 'n', label: '거절', num: 1}, {key: 'no_show', label: '입사 포기', num: 1}], O.decline_reasons)}</div></div>
      <div class="panel"><h2>기록된 병목 구간</h2><div class="sub">채용 건별로 기록된 지연 구간 (진행 중이면 기준일까지)</div>
        ${T([{key: 'category_ko', label: '구분'}, {key: 'n', label: '건', num: 1}, {key: 'median_days', label: '중앙값(일)', num: 1}, {key: 'total_days', label: '합계(일)', num: 1}], a.bottlenecks || [], {empty: '기록된 병목 없음'})}</div>`;
    App.chart(document.getElementById('ct'), {grid: {left: 44, right: 16, top: 30, bottom: 32}, xAxis: {type: 'category', data: a.time_to_fill.map(r => r.year)}, yAxis: {type: 'value', name: '일'},
      series: [{type: 'bar', name: '중앙값', data: a.time_to_fill.map(r => r.median_days)}, {type: 'line', name: 'P75', data: a.time_to_fill.map(r => r.p75_days)}], legend: {top: 0}});
  }});
