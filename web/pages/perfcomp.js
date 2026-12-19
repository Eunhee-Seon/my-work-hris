/* 평가·보상 분석 (People Analytics). Descriptive only: n, basis, as-of and currency shown; explicit review↔comp links only; no causal claims. */
App.page({title: '평가·보상 분석', crumb: [['summary.html', 'People Analytics'], '평가·보상 분석'],
  desc: '기술 통계만 제공합니다. 평가와 보상의 관계는 명시적으로 연결된 기록만 집계하며 인과로 해석하지 않습니다',
  render: async el => {
    const a = await App.api('/api/analytics/perfcomp'), E = App.esc, T = App.table, P = a.performance, C = a.comp, L = a.link, G = a.grades;
    const pct = (v, d = 1) => v === null || v === undefined ? '<span class="blank">산출 불가</span>' : `${App.fmt(v, d)}%`;
    const krw = (v, short) => v === null || v === undefined ? '<span class="blank">산출 불가</span>' : App.won(v, {short});
    const lastFinal = P.by_year.find(r => r.year === P.by_group_year) || {};
    const cur = P.by_year[P.by_year.length - 1] || {};
    const tot = C.totals[C.totals.length - 1] || {};
    const lastRaise = [...C.raise_by_year].reverse().find(r => r.year <= +a.as_of.slice(0, 4) && r.n) || {};
    const gcols = G.map(g => ({key: g, label: g, num: 1}));
    el.innerHTML = `<div class="note">기준일 ${E(a.as_of)} · 소집단 비공개 기준 ${a.k}명 미만 · ${E(a.fx_note)}</div>
      <div class="kpis"><div class="kpi"><b>${pct(cur.completion_pct)}</b><span>${E(cur.year)}년 평가 확정률 (${cur.final}/${cur.n})</span></div>
        <div class="kpi"><b>${lastFinal.year ? E(lastFinal.final) : '—'}</b><span>${E(lastFinal.year || '')}년 확정 평가 (최근 마감 연도)</span></div>
        <div class="kpi"><b>${pct(lastRaise.median_pct, 2)}</b><span>${E(lastRaise.year || '')}년 인상률 중앙값 (n=${lastRaise.n || 0}, 동일 통화)</span></div>
        <div class="kpi"><b>${krw(tot.total_krw, true)}</b><span>재직자 기본연봉 합계 (KRW 환산, ${E(tot.as_of || '')})</span></div>
        <div class="kpi"><b>${L.n_linked}/${L.n_changes}</b><span>평가가 명시 연결된 연봉 변경</span></div></div>
      <h2 class="sec">성과 평가</h2>
      <div class="grid2"><div class="panel"><h2>연도별 등급 분포 · 확정률</h2><div class="sub">확정(FINAL) 평가 기준. 진행 중 연도는 확정 건만 집계</div><div id="cg" class="chart"></div>
        ${T([{key: 'year', label: '연도'}, {key: 'n', label: '대상', num: 1}, {key: 'final', label: '확정', num: 1}, {key: 'completion_pct', label: '확정률', render: r => pct(r.completion_pct)}, ...gcols], P.by_year)}</div>
      <div class="panel"><h2>그룹별 등급 분포 (${E(P.by_group_year || '—')}년)</h2><div class="sub">평가연도 말 소속 그룹 기준 · ${a.k}명 미만 그룹 ${P.suppressed_groups}개 비공개</div>
        ${T([{key: 'group', label: '그룹'}, {key: 'n', label: 'n', num: 1}, ...gcols], P.by_group, {empty: '표시 가능한 그룹이 없습니다'})}
        <h2 style="margin-top:14px">개인별 등급 변화 (연속 2개 연도 확정)</h2><ul class="list-plain"><li>상향<span class="r">${P.grade_moves.up}건</span></li><li>유지<span class="r">${P.grade_moves.same}건</span></li><li>하향<span class="r">${P.grade_moves.down}건</span></li></ul></div></div>
      <h2 class="sec">보상</h2>
      <div class="grid2"><div class="panel"><h2>연도별 기본연봉 변경 인상률</h2><div class="sub">승인된 변경 (발효 예정 포함) · 변경 전후 통화가 같은 건만 · 발효일 기준 연도 · 고정 OT 포함 run-rate</div><div id="cr" class="chart"></div>
        ${T([{key: 'year', label: '연도', render: r => E(r.year) + (r.scheduled ? ` <span class="tag">예정 ${r.scheduled}건 포함</span>` : '')}, {key: 'n', label: 'n', num: 1}, {key: 'avg_pct', label: '평균', render: r => pct(r.avg_pct, 2)}, {key: 'median_pct', label: '중앙값', render: r => pct(r.median_pct, 2)}], C.raise_by_year)}</div>
      <div class="panel"><h2>연도말 재직자 기본연봉 합계</h2><div class="sub">통화별 원 통화 합계 · KRW 환산 합계는 기준일 환율(가정) 적용</div>
        ${T([{key: 'year', label: '연도'}, {key: 'as_of', label: '기준일'}, {key: 'k', label: 'KRW (n)', num: 1, render: r => r.by_currency.KRW ? `${App.won(r.by_currency.KRW.sum)} (${r.by_currency.KRW.n})` : '—'},
          {key: 'u', label: '기타 통화 (n)', render: r => Object.entries(r.by_currency).filter(([c]) => c !== 'KRW').map(([c, v]) => `${E(c)} ${App.fmt(v.sum)} (${v.n})`).join('<br>') || '—'}, {key: 'total_krw', label: 'KRW 환산', num: 1, render: r => krw(r.total_krw)}], C.totals)}</div></div>
      <div class="grid2"><div class="panel"><h2>그룹별 기본연봉 합계 (기준일)</h2><div class="sub">KRW 환산 · ${a.k}명 미만 그룹 비공개</div>
        ${T([{key: 'group', label: '그룹'}, {key: 'n', label: 'n', num: 1}, {key: 'base_total_krw', label: '합계', num: 1, render: r => krw(r.base_total_krw)}], C.cost_by_group)}</div>
      <div class="panel"><h2>연봉 변경 유형 분포</h2><div class="sub">한 변경에 유형이 여러 개면 각각 집계</div>
        ${T([{key: 'type', label: '유형'}, {key: 'n', label: '건', num: 1}], C.types)}
        <h2 style="margin-top:14px">연봉조정 라운드 예산 대비 실적</h2>
        ${T([{key: 'name', label: '라운드', render: r => `<a href="round.html?id=${encodeURIComponent(r.round_id)}">${E(r.name)}</a>`}, {key: 'effective_date', label: '발효일'}, {key: 'budget_krw', label: '예산', num: 1, render: r => r.budget_krw === null ? '<span class="blank">미입력</span>' : krw(r.budget_krw)},
          {key: 'applied_increase_krw', label: '적용 인상액', num: 1, render: r => krw(r.applied_increase_krw)}, {key: 'diff_krw', label: '잔여', num: 1, render: r => r.diff_krw === null || r.diff_krw === false ? '—' : krw(r.diff_krw)}], C.rounds, {empty: '적용 완료된 연봉조정 라운드가 없습니다'})}</div></div>
      <div class="grid2"><div class="panel"><h2>직무별 기본연봉 분포 (KRW)</h2><div class="sub">기준일 재직자 · KRW 지급 직원만 · ${a.k}명 미만 직무 비공개</div>
        ${T([{key: 'job_title', label: '직무'}, {key: 'n', label: 'n', num: 1}, {key: 'p25', label: 'P25', num: 1, render: r => krw(r.p25)}, {key: 'median', label: '중앙값', num: 1, render: r => krw(r.median)}, {key: 'p75', label: 'P75', num: 1, render: r => krw(r.p75)}], C.job_dist)}</div>
      <div class="panel"><h2>신규 입사자 vs 기존 직원 (직무별 중앙값)</h2><div class="sub">신규 = 기준일 기준 재직 12개월 미만 · 양쪽 각 2명 이상인 직무만 · 경력·레벨 차이를 보정하지 않은 단순 비교</div>
        ${T([{key: 'job_title', label: '직무'}, {key: 'n_new', label: '신규 n', num: 1}, {key: 'median_new', label: '신규 중앙값', num: 1, render: r => krw(r.median_new)}, {key: 'n_existing', label: '기존 n', num: 1}, {key: 'median_existing', label: '기존 중앙값', num: 1, render: r => krw(r.median_existing)}, {key: 'gap_pct', label: '차이', render: r => pct(r.gap_pct)}], C.new_vs_existing, {empty: '비교 가능한 직무가 없습니다'})}</div></div>
      <h2 class="sec">평가 ↔ 보상 (명시 연결만)</h2>
      <div class="grid2"><div class="panel"><h2>평가등급별 인상률</h2><div class="sub">연봉 변경에 평가가 명시 연결된 ${L.n_linked}건만 집계 · 미연계 ${L.n_changes - L.n_linked}건은 제외</div>
        ${T([{key: 'grade', label: '등급', render: r => App.ds.GRADES.includes(r.grade) ? App.ds.grade(r.grade) : App.esc(r.grade ?? '')}, {key: 'n', label: 'n', num: 1}, {key: 'avg_pct', label: '평균', render: r => r.n ? pct(r.avg_pct, 2) : '—'}, {key: 'median_pct', label: '중앙값', render: r => r.n ? pct(r.median_pct, 2) : '—'}], L.by_grade_raise)}</div>
      <div class="panel"><h2>평가등급별 PBB 지급률 (실적)</h2><div class="sub">PBB 지급 기록의 평가 연결 기준 · 지급률 = 확정 지급액 ÷ 성과연도 목표 PBB · 취소 건 제외</div>
        ${T([{key: 'grade', label: '등급', render: r => App.ds.GRADES.includes(r.grade) ? App.ds.grade(r.grade) : App.esc(r.grade ?? '')}, {key: 'n', label: 'n', num: 1}, {key: 'avg_rate_pct', label: '평균', render: r => r.n ? pct(r.avg_rate_pct) : '—'}, {key: 'median_rate_pct', label: '중앙값', render: r => r.n ? pct(r.median_rate_pct) : '—'}], L.by_grade_pbb)}</div></div>
      <div class="grid2"><div class="panel"><h2>평가 확정 후 보상 기록</h2><div class="sub">시점이 겹치는지만 보여줍니다 (인과 아님)</div>
        ${T([{key: 'year', label: '평가연도'}, {key: 'final', label: '확정', num: 1}, {key: 'linked_comp', label: '연봉변경 명시 연결', num: 1}, {key: 'comp_change_next_year', label: '다음 해 연봉변경 있음', num: 1}, {key: 'pbb_paid_or_scheduled', label: 'PBB 기록 연결', num: 1}], L.after_review)}</div>
      <div class="panel"><h2>고성과자 재직 현황</h2><div class="sub">고성과자 = 해당 연도 확정등급 ${E(G.slice(0, 2).join('·'))} · 이후 기준일까지 재직/퇴사</div>
        ${T([{key: 'year', label: '평가연도'}, {key: 'n', label: '고성과자', num: 1}, {key: 'employed_now', label: '현재 재직', num: 1}, {key: 'exited_since', label: '이후 퇴사', num: 1}], L.high_performers)}</div></div>
      <div class="panel"><h2>해석 시 유의</h2><ul class="list-plain">${a.notes.map(n => `<li>${E(n)}</li>`).join('')}</ul></div>`;
    const fin = P.by_year.filter(r => r.final);
    const gcol = g => getComputedStyle(document.body).getPropertyValue('--ds-grade-' + g.toLowerCase()).trim() || undefined;   // grade palette, not series colours
    App.chart(document.getElementById('cg'), {legend: {top: 0}, grid: {left: 44, right: 16, top: 48, bottom: 32}, xAxis: {type: 'category', data: fin.map(r => r.year)}, yAxis: {type: 'value', name: '명', minInterval: 1},
      series: G.map(g => ({type: 'bar', name: g, stack: 'g', data: fin.map(r => r[g]), itemStyle: {color: gcol(g)}}))});
    App.chart(document.getElementById('cr'), {legend: {top: 0}, grid: {left: 44, right: 16, top: 48, bottom: 32}, xAxis: {type: 'category', data: C.raise_by_year.map(r => r.year)}, yAxis: {type: 'value', name: '%'},
      series: [{type: 'line', name: '평균', data: C.raise_by_year.map(r => r.avg_pct)}, {type: 'line', name: '중앙값', data: C.raise_by_year.map(r => r.median_pct)}]});
  }});
