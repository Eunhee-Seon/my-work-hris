/* 퇴사 분석 (People Analytics). Live DB aggregates; sample sizes and definitions shown; no causal claims. */
App.page({title: '퇴사 분석', crumb: [['summary.html', 'People Analytics'], '퇴사 분석'], desc: '표본 수·관찰기간·산식을 함께 표시합니다. 퇴사 사유와 다른 인사정보의 관계는 상관이며 인과로 해석하지 않습니다',
  render: async el => {
    const a = await App.api('/api/analytics/attrition'), E = App.esc, T = App.table, D = a.definitions;
    const pct = v => v === null || v === undefined ? '<span class="blank">비공개·산출 불가</span>' : `${App.fmt(v, 1)}%`;
    const cur = a.by_year[a.by_year.length - 1];
    el.innerHTML = `<div class="note">기준일 ${E(a.as_of)} · 관찰기간 ${E(a.observation)} · 전체 퇴사 ${a.total_exits}건 · 소집단 비공개 기준 ${a.min_group_size}명 미만</div>
      <div class="kpis"><div class="kpi"><b>${pct(cur.rate_pct)}</b><span>${E(cur.year)}년 퇴사율${cur.partial ? ' (진행 중)' : ''} · n=${cur.exits}</span></div>
        <div class="kpi"><b>${pct(a.early.cohort_rate_pct)}</b><span>조기퇴사율 (코호트 n=${a.early.cohort_hires})</span></div>
        <div class="kpi"><b>${pct(a.interviews.rate_pct)}</b><span>퇴사면담 실시율 (${a.interviews.conducted}/${a.interviews.exits})</span></div>
        <div class="kpi"><b>${a.regrettable.assessed ? pct(a.regrettable.rate_of_assessed_pct) : '<span class="blank">판단 기록 없음</span>'}</b><span>Regrettable (판단 ${a.regrettable.assessed}건 중)</span></div></div>
      <div class="grid2"><div class="panel"><h2>연도별 퇴사율 · 유형</h2><div class="sub">${E(D.rate)}</div><div id="cy" class="chart"></div>
        ${T([{key: 'year', label: '연도', render: r => E(r.year) + (r.partial ? ' *' : '')}, {key: 'exits', label: '퇴사', num: 1}, {key: 'voluntary', label: '자발', num: 1}, {key: 'involuntary', label: '비자발', num: 1}, {key: 'contractual', label: '계약만료', num: 1}, {key: 'other', label: '기타', num: 1}, {key: 'avg_headcount', label: '평균 인원', num: 1, d: 1}, {key: 'rate_pct', label: '퇴사율 %', num: 1, d: 1}], a.by_year)}</div>
      <div class="panel"><h2>월별 퇴사 (최근 24개월)</h2><div id="cm" class="chart"></div></div></div>
      <div class="grid2"><div class="panel"><h2>그룹별 퇴사율 (최근 12개월)</h2><div class="sub">${E(D.groups)}</div>${T([{key: 'group', label: '그룹'}, {key: 'exits', label: '퇴사', num: 1}, {key: 'avg_headcount', label: '평균 인원', num: 1, d: 1}, {key: 'rate_pct', label: '퇴사율', render: r => pct(r.rate_pct)}], a.by_group_12m)}</div>
      <div class="panel"><h2>재직기간별 퇴사 · 조기퇴사</h2><div class="sub">${E(D.early)}</div>${T([{key: 'bucket', label: '재직기간'}, {key: 'exits', label: '퇴사', num: 1}], a.tenure)}
        <div class="hint" style="margin-top:6px">퇴사자 중 조기퇴사 ${a.early.exits_under}건 (${pct(a.early.share_of_exits_pct)}) · 퇴사자 재직기간 중앙값 ${App.fmt(a.early.median_tenure_months)}개월 · 코호트 조기퇴사 ${a.early.cohort_early_exits}/${a.early.cohort_hires}</div></div></div>
      <div class="grid2"><div class="panel"><h2>퇴사 사유</h2><div class="sub">${E(D.reasons)}</div><div class="grid2"><div><div class="sub"><b>공식 사유</b> (퇴사 처리 입력)</div>${T([{key: 'reason', label: '사유', render: r => E(App.L('exitReason', r.reason))}, {key: 'exits', label: '건', num: 1}], a.official_reasons)}</div>
        <div><div class="sub"><b>면담 주요 사유</b></div>${T([{key: 'reason', label: '사유'}, {key: 'exits', label: '건', num: 1}], a.interview_primary_reasons)}</div></div></div>
      <div class="panel"><h2>퇴사면담 · 리텐션 · Regrettable</h2><ul class="list-plain">
        <li>면담 실시 ${a.interviews.conducted} · 직원 거부 ${a.interviews.declined} · 미실시 ${a.interviews.not_conducted} · 기록 없음 ${a.interviews.no_record}<span class="r">${pct(a.interviews.rate_pct)}</span></li>
        <li>리텐션 시도 ${a.retention.attempted}건 → 잔류 ${a.retention.retained} · 거절 ${a.retention.declined} · 결과 미기록 ${a.retention.unknown}</li>
        <li>Regrettable: 판단 ${a.regrettable.assessed}건 중 ${a.regrettable.regrettable}건 (자발적 퇴사 ${a.regrettable.voluntary_exits}건)<span class="r">${a.regrettable.assessed ? pct(a.regrettable.rate_of_assessed_pct) : '—'}</span></li></ul>
        <div class="hint">${E(D.regrettable)}</div></div></div>
      <div class="grid2"><div class="panel"><h2>채용경로별 조기퇴사</h2><div class="sub">TO 연계 입사자만 (창업 멤버 등 TO 없는 입사 제외) · 입사 ${a.min_group_size}명 미만 경로는 비율 비공개</div>
        ${T([{key: 'channel', label: '채용경로'}, {key: 'hires', label: '입사', num: 1}, {key: 'early_exits', label: '조기퇴사', num: 1}, {key: 'early_rate_pct', label: '조기퇴사율', render: r => pct(r.early_rate_pct)}], a.channels, {empty: '관찰 가능한 TO 연계 입사자가 없습니다 (현재 TO는 2027년 입사 예정)'})}
        <div class="hint">${E(D.cost)}</div></div>
      <div class="panel"><h2>인사발령·조직개편 이후 퇴사</h2><div class="sub">${E(D.transfer)}</div><ul class="list-plain"><li>발령 후 90일 내 퇴사<span class="r"><b>${a.after_transfer.exits_within_90d_after_transfer}</b>건</span></li><li>발령 경험 직원 (누적)<span class="r">${a.after_transfer.employees_ever_transferred}명</span></li></ul></div></div>`;
    App.chart(document.getElementById('cy'), {legend: {top: 0}, grid: {left: 48, right: 44, top: 56, bottom: 36}, xAxis: {type: 'category', data: a.by_year.map(r => r.year + (r.partial ? '*' : ''))}, yAxis: [{type: 'value', name: '건'}, {type: 'value', name: '%'}],
      series: [{type: 'bar', name: '자발', stack: 'x', data: a.by_year.map(r => r.voluntary)}, {type: 'bar', name: '비자발·기타', stack: 'x', data: a.by_year.map(r => r.exits - r.voluntary)},
        {type: 'line', name: '퇴사율', yAxisIndex: 1, data: a.by_year.map(r => r.rate_pct)}]});
    App.chart(document.getElementById('cm'), {legend: {top: 0}, grid: {left: 48, right: 16, top: 56, bottom: 36}, xAxis: {type: 'category', data: a.monthly.map(r => r.month)}, yAxis: {type: 'value', name: '건', minInterval: 1},
      series: [{type: 'bar', name: '퇴사', data: a.monthly.map(r => r.exits)}, {type: 'bar', name: '자발', data: a.monthly.map(r => r.voluntary)}]});
  }});
