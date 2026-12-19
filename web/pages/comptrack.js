/* 보상 관리 > 연도별 추적: 그해 계획(라운드의 직책 기본률·등급 가산 %p·추가 재원·예산)과 실제(승인된 기본연봉 변경),
   인건비(기본연봉 + 목표 PBB) run-rate 변화와 산술 분해. 인과 주장 없음. */
App.page({title: '연도별 보상 추적', crumb: [['compensation.html', '보상 관리'], '연도별 추적'], desc: '그해 인상 계획(직책 기본률 · 등급 가산 %p)과 실제 인상률, 인건비 변화율을 연도별로 봅니다',
  render: async el => {
    const E = App.esc, F = App.fmt;
    const d = await App.api('/api/comp/tracking');
    const M = v => App.won(v);                                                                   // '—' when missing, exact won on hover
    const WS = (v, sign) => App.wonText(v, {short: true, sign});
    const P = (v, sign = true) => v === null || v === undefined ? '—' : `${sign && v > 0 ? '+' : ''}${F(v, 2)}%`;
    const S = x => x.suppressed ? `<span class="muted" title="${d.k}명 미만">비공개</span>` : P(x.avg_pct, false);
    const yrs = d.years, past = yrs.filter(y => !y.future);
    let sel = (past[past.length - 1] || yrs[yrs.length - 1]).year;
    el.innerHTML = `<div class="filters"><label>연도<select id="yr">${yrs.map(y => `<option value="${y.year}" ${y.year === sel ? 'selected' : ''}>${y.year}${y.future ? ' (계획)' : y.partial ? ' (진행 중)' : ''}</option>`).join('')}</select></label>
        <span class="hint" style="padding-bottom:7px">기준일 ${E(d.as_of)} · 금액에 마우스를 올리면 원 단위</span></div>
      <div id="one"></div>
      <div class="panel"><div class="sect"><h3>연도별 추이</h3><span class="hint">실제 = 승인된 기본연봉 변경 · 계획 = 연봉조정 라운드 입력값</span></div>
        <div id="trend" style="height:240px"></div><div id="ttab"></div></div>
      <div class="panel"><div class="sect"><h3>계산 기준과 한계</h3></div><ul class="notes">${d.notes.map(n => `<li>${E(n)}</li>`).join('')}</ul></div>`;
    document.getElementById('yr').onchange = e => { sel = +e.target.value; one(); };

    function one() {
      const y = yrs.find(x => x.year === sel), c = y.cost, a = y.actual, pl = y.plans;
      const tag = t => `<span class="src-tag">${t}</span>`;
      const lines = [];
      if (c) lines.push(`인건비 run-rate ${M(c.start_krw)} → ${M(c.end_krw)} (${c.change_pct === null ? '연초 0' : P(c.change_pct)}) ${y.partial ? `· ${E(y.period_end)}까지` : ''} ${tag('자동 계산')}`);
      if (c) lines.push(`변화 분해: 계속 재직자 기본연봉 ${M(c.stay_base_krw)} · 목표 PBB ${M(c.stay_pbb_krw)} · 입사 ${App.won(c.joined_krw, {sign: true})} (${c.n_joined}명) · 퇴사 ${App.won(-c.left_krw)} (${c.n_left}명) ${tag('자동 계산')}`);
      if (a) lines.push(`실제 기본연봉 인상: ${a.n}건, 평균 ${S(a)} · 가중 ${P(a.weighted_pct, false)}${a.scheduled ? ` · 효력 예정 ${a.scheduled}건 제외` : ''} ${tag('자동 계산')}`);
      lines.push(pl.length ? pl.map(p => `계획 「${E(p.name)}」(${App.statusTag(p.status)}): 기본 인상 ${P(p.base_increase_pct, false)}, 인건비 ${P(p.comp_change_pct)}${p.budget_krw !== null ? ` · 예산 ${M(p.budget_krw)}` : ''} ${tag('사람이 정함')}`).join('<br>')
        : `계획: 이 해의 연봉조정 라운드 없음 — 정책 기록 없음 ${tag('기록 없음')}`);
      const posRows = Object.entries(d.positions).map(([k, ko]) => ({ko, plan: pl.map(p => p.position[k] ?? null), act: a && a.by_position.find(x => x.position === k)}));
      const grRows = d.grades.map(g => ({g, plan: pl.map(p => p.grade_bonus[g] ?? null), act: a && a.by_grade.find(x => x.grade === g),
        sim: pl.map(p => (p.by_grade.find(x => x.grade === g && x.currency === 'KRW') || {}).increase_pct ?? null)}));
      const pcol = (i, lab) => pl.map((p, j) => ({key: '_p' + j + i, label: pl.length > 1 ? `${lab} · ${p.effective_date.slice(5)}` : lab, num: 1, render: r => r.plan[j] === null ? '<span class="muted">미입력</span>' : (i === 'g' ? (r.plan[j] > 0 ? '+' : '') + F(r.plan[j], 2) + '%p' : F(r.plan[j], 2) + '%')}));
      document.getElementById('one').innerHTML = `<div class="panel"><div class="sect"><h3>${y.year}년 요약</h3>${y.future ? '<span class="tag t-info">계획 연도</span>' : y.partial ? '<span class="tag t-warn">진행 중</span>' : ''}</div>
          <ul class="ct-lines">${lines.map(l => `<li>${l}</li>`).join('')}</ul>
          ${c ? `<div class="kpirow"><div>연초 인건비<b>${M(c.start_krw)}</b></div><div>${y.partial ? '기준일' : '연말'} 인건비<b>${M(c.end_krw)}</b></div><div>인건비 변화율<b>${c.change_pct === null ? '—' : P(c.change_pct)}</b></div>
            <div>계속 재직자 기본연봉 변화<b>${P(c.stay_base_pct)}</b></div><div>실제 평균 인상률<b>${a ? S(a) : '—'}</b></div><div>인상 건수<b>${a ? a.n : '—'}</b></div><div>평가 명시 연결<b>${a ? a.linked_n : '—'}건</b></div></div>` : ''}</div>
        ${c ? `<div class="panel"><div class="sect"><h3>인건비 변화 분해</h3><span class="hint">산술 분해 (원인 판정 아님)</span></div><div id="wf" style="height:280px"></div></div>` : ''}
        <div class="grid2">
          <div class="panel"><div class="sect"><h3>직책별 기본률</h3><span class="hint">계획 = 라운드 입력 · 실제 = 그해 승인된 변경 평균</span></div>
            ${App.table([{key: 'ko', label: '직책'}, ...pcol('p', '계획'), {key: 'n', label: '실제 n', num: 1, render: r => r.act ? r.act.n : '—'}, {key: 'a', label: '실제 평균', num: 1, render: r => r.act ? S(r.act) : '—'}], posRows)}</div>
          <div class="panel"><div class="sect"><h3>등급별 가산 (%p)</h3><span class="hint">실제는 평가와 명시 연결된 변경만</span></div>
            ${App.table([{key: 'g', label: '등급', render: r => App.ds.grade(r.g)}, ...pcol('g', '가산'), ...pl.map((p, j) => ({key: '_s' + j, label: pl.length > 1 ? `시뮬레이션 · ${p.effective_date.slice(5)}` : '시뮬레이션 인상률', num: 1, render: r => r.sim[j] === null ? '—' : F(r.sim[j], 2) + '%'})),
              {key: 'n', label: '실제 n', num: 1, render: r => r.act ? r.act.n : '—'}, {key: 'a', label: '실제 평균', num: 1, render: r => r.act ? S(r.act) : '—'}], grRows)}</div></div>`;
      if (c) waterfall(c, y);
    }
    function waterfall(c, y) {
      const steps = [['연초', c.start_krw, 'total'], ['계속 재직자\n기본연봉', c.stay_base_krw], ['목표 PBB\n변화', c.stay_pbb_krw], [`입사 ${c.n_joined}명`, c.joined_krw], [`퇴사 ${c.n_left}명`, -c.left_krw], ['환율·기타', c.other_krw], [y.partial ? '기준일' : '연말', c.end_krw, 'total']];
      let run = 0; const base = [], val = [];
      steps.forEach(([, v, t]) => { if (t) { base.push(0); val.push({value: v, itemStyle: {color: '#22252A'}}); run = v; }
        else { const lo = v >= 0 ? run : run + v; base.push(lo); val.push({value: Math.abs(v), itemStyle: {color: v >= 0 ? '#245D99' : '#8C929B'}, raw: v}); run += v; } });
      App.chart(document.getElementById('wf'), {grid: {left: 76, right: 16, top: 20, bottom: 48}, tooltip: {trigger: 'axis', axisPointer: {type: 'shadow'},
          formatter: ps => { const i = ps[0].dataIndex, s = steps[i]; return `${s[0].replace('\n', ' ')}<br>${WS(s[1], !s[2])}`; }},
        xAxis: {type: 'category', data: steps.map(s => s[0]), axisLabel: {interval: 0, fontSize: 11.5}}, yAxis: {type: 'value', axisLabel: {formatter: v => WS(v)}, splitLine: {lineStyle: {color: '#EEF0F3'}}},
        series: [{type: 'bar', stack: 'w', data: base, itemStyle: {color: 'transparent'}, emphasis: {disabled: true}, tooltip: {show: false}},
          {type: 'bar', stack: 'w', data: val, barMaxWidth: 46, itemStyle: {borderRadius: [4, 4, 0, 0]}, label: {show: true, position: 'top', fontSize: 11, formatter: p => WS(p.data.raw ?? p.value, p.data.raw !== undefined)}}]});
    }
    // multi-year: both series are % changes of base pay, one axis
    App.chart(document.getElementById('trend'), {legend: {top: 0, icon: 'roundRect'}, grid: {left: 48, right: 16, top: 34, bottom: 28},
      xAxis: {type: 'category', data: yrs.map(y => String(y.year))}, yAxis: {type: 'value', axisLabel: {formatter: '{value}%'}, splitLine: {lineStyle: {color: '#EEF0F3'}}},
      series: [{name: '실제 평균 인상률', type: 'line', symbolSize: 8, data: yrs.map(y => y.actual && !y.actual.suppressed ? y.actual.avg_pct : null)},
        {name: '계속 재직자 기본연봉 변화율', type: 'line', symbolSize: 8, data: yrs.map(y => y.cost ? y.cost.stay_base_pct : null)},
        {name: '계획 기본 인상률', type: 'line', symbolSize: 8, lineStyle: {type: 'dashed'}, data: yrs.map(y => y.plans.length ? y.plans[y.plans.length - 1].base_increase_pct : null)}]});
    document.getElementById('ttab').innerHTML = App.table([{key: 'year', label: '연도', render: y => `${y.year}${y.partial ? ' <span class="muted">(진행 중)</span>' : y.future ? ' <span class="muted">(계획)</span>' : ''}`},
      {key: 's', label: '연초 인건비', num: 1, render: y => y.cost ? M(y.cost.start_krw) : '—'}, {key: 'e', label: '연말·기준일 인건비', num: 1, render: y => y.cost ? M(y.cost.end_krw) : '—'},
      {key: 'c', label: '인건비 변화율', num: 1, render: y => y.cost ? P(y.cost.change_pct) : '—'}, {key: 'sb', label: '계속 재직자 기본연봉', num: 1, render: y => y.cost ? P(y.cost.stay_base_pct) : '—'},
      {key: 'n', label: '인상 건수', num: 1, render: y => y.actual ? y.actual.n : '—'}, {key: 'a', label: '실제 평균', num: 1, render: y => y.actual ? S(y.actual) : '—'},
      {key: 'w', label: '실제 가중', num: 1, render: y => y.actual ? P(y.actual.weighted_pct, false) : '—'},
      {key: 'p', label: '계획 기본 인상', num: 1, render: y => y.plans.length ? y.plans.map(p => P(p.base_increase_pct, false)).join(' / ') : '<span class="muted">기록 없음</span>'},
      {key: 'b', label: '예산', num: 1, render: y => y.plans.some(p => p.budget_krw !== null) ? y.plans.map(p => M(p.budget_krw)).join(' / ') : '—'}], yrs);
    one();
  }});
