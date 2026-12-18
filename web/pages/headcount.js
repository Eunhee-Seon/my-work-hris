/* People Analytics > 인원 목표: 연말 목표 인원에 지금 속도로 닿는가 · 어디서 모자라나 · TO가 몇 개 더 필요한가.
   결론 → 숫자 카드 → 주 그래프 → 브리지 → 비교 → 본부 → 과거 오차 → 정의 (위에서 아래로). 목표는 인사팀장 입력, 기본값 없음. */
App.page({title: '인원 목표', crumb: [['summary.html', 'People Analytics'], '인원 목표'], desc: '연말 목표 인원에 지금 속도로 닿는지, 모자라면 어디서인지, TO가 몇 개 더 필요한지 봅니다',
  render: async el => {
    const E = App.esc, F = App.fmt;
    const N = (v, d = 1) => v === null || v === undefined ? '—' : F(v, d);
    const tag = t => `<span class="src-tag">${t}</span>`;
    const VERD = {REACH: ['t-ok', '도달 전망'], IN_RANGE: ['t-warn', '과거 오차 범위 안'], SHORT: ['t-bad', '부족 전망']};
    const verdict = r => r.verdict ? `<span class="tag ${VERD[r.verdict][0]}">${VERD[r.verdict][1]}</span>` : '<span class="muted">—</span>';
    let year = +(App.qs.get('year') || 0) || null;
    async function load() {
      const d = await App.api('/api/analytics/headcount-pace' + (year ? '?year=' + year : ''));
      year = d.year; history.replaceState(null, '', '?year=' + year);
      const t = d.total, M = d.methods, basis = d.basis, bm = k => t.methods[k] || {};
      const shown = basis || Object.keys(M).find(k => bm(k).lowest_mae) || 'RECENT12';
      const hasT = t.target !== null && t.target !== undefined;
      const c = d.compare;
      const lines = [];
      if (hasT) {
        const b = bm(shown);
        lines.push(`<b>${year}년 말 목표 ${F(t.target)}명</b>: ${basis ? '회의 기준' : '과거 오차가 작은 방법'}(${E(M[shown])})으로 ${N(b.proj)}명 전망 (± ${N(b.mae, 1)}) ${verdict(t)} ${tag('사람이 정함 · 자동 계산')}`);
        lines.push(`필요 속도: 남은 ${t.months_left}개월 매월 순증 <b>${N(t.need_monthly, 2)}명</b> (확정 일정 ${F(t.confirmed_change)}명 제외) · 과거 같은 길이 구간의 최고 ${N(t.best_run.max_monthly, 2)}명/월${t.need_seen_before === false ? ' — <b>과거에 없던 속도</b>' : ''} ${tag('자동 계산')}`);
        lines.push(t.scenario_gap > 0 ? `지금 열린 TO만으로는(확정 일정 + TO × 충원율 − 예상 퇴사) ${N(t.bridge.scenario_hc)}명, 목표까지 ${N(t.scenario_gap)}명 부족 → TO 약 <b>${N(Math.ceil(t.to_needed), 0)}개</b> 추가 (충원율 ${N(d.fill_pct.value)}% 가정) 또는 퇴사 ${N(t.exit_equiv, 0)}명 감소에 해당 ${tag('자동 계산 · 가정')}`
          : `지금 열린 TO만으로도(확정 일정 + TO × 충원율 − 예상 퇴사) ${N(t.bridge.scenario_hc)}명 — 목표 이상 ${tag('자동 계산 · 가정')}`);
      } else lines.push(`${year}년 목표 인원이 아직 입력되지 않았습니다. 아래 전망은 목표 없이 계산한 값입니다 ${tag('목표 미입력')}`);
      lines.push(`비교: 입사 ${c.current.hires}명 · 퇴사 ${c.current.exits}명 · TO 승인 ${c.current.to_opened}건 (이전 기간 ${c.previous.hires} · ${c.previous.exits} · ${c.previous.to_opened}) — ${E(c.label)} ${tag('자동 계산')}`);
      el.innerHTML = `<div class="filters"><label>목표 연도<select id="yr">${d.years.map(y => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select></label>
          <span class="hint" style="padding-bottom:7px">기준일 ${E(d.as_of)} · 목표 시점 ${E(d.target_date)} · 남은 ${t.months_left}개월</span><span style="flex:1"></span>
          ${d.can_edit ? '<button class="primary" id="edT">목표 입력·수정</button><button id="edB">회의 기준 지정</button>' : ''}<button id="hist">목표 변경 이력</button><button id="csv">CSV</button><button id="prt">인쇄</button></div>
        <div class="panel"><h2 style="margin-top:0">${hasT ? `이 속도면 ${year}년 말 목표에 ${t.verdict === 'REACH' ? '닿는 전망' : t.verdict === 'IN_RANGE' ? '닿을 수도 있음 (과거 오차 범위 안)' : '못 미치는 전망'}` : `${year}년 인원 전망 (목표 미입력)`}</h2>
          <ul class="ct-lines">${lines.map(l => `<li>${l}</li>`).join('')}</ul>
          <div class="hc-cards">
            <div class="or-card now"><h4>현재<small>${E(d.as_of)}</small></h4><div class="or-big">${F(t.headcount)}<small>명</small></div></div>
            <div class="or-card"><h4>목표<small>${E(d.target_date)}</small></h4><div class="or-big">${hasT ? F(t.target) : '—'}<small>${hasT ? '명' : ''}</small></div><div class="hint">${hasT ? `현재 대비 ${t.target - t.headcount >= 0 ? '+' : ''}${F(t.target - t.headcount)}명` : '인사팀장 입력'}</div></div>
            ${Object.keys(M).map(k => `<div class="or-card ${k === shown ? 'basis' : ''}"><h4>① 평소대로<small>${E(M[k])}</small></h4><div class="or-big">${N(bm(k).proj)}<small>명</small></div>
              <div class="hint">± ${N(bm(k).mae, 1)} (과거 오차, n=${bm(k).n_origins || 0})${k === basis ? ' · <b>회의 기준</b>' : bm(k).lowest_mae ? ' · 오차 최소' : ''}</div></div>`).join('')}
            <div class="or-card"><h4>② 지금 속도<small>${t.ytd ? `${year}년 ${t.ytd.months}개월` : '목표 연도 전'}</small></h4><div class="or-big">${N(t.pace_hc)}<small>${t.pace_hc === null ? '' : '명'}</small></div><div class="hint">${t.ytd ? `월 ${N(t.ytd.monthly, 2)}명` : '목표 연도의 완결 월이 없어 계산 안 함'}</div></div>
            <div class="or-card"><h4>③ 필요 월 순증<small>남은 ${t.months_left}개월</small></h4><div class="or-big">${hasT ? N(t.need_monthly, 2) : '—'}<small>${hasT ? '명/월' : ''}</small></div><div class="hint">${hasT ? `과거 최고 ${N(t.best_run.max_monthly, 2)}명/월` : '목표 입력 후 계산'}</div></div>
          </div>
          ${d.cost ? `<div class="hint" style="margin-top:8px">인건비 참고: ${hasT && d.cost.at_target_krw ? `목표 인원 기준 약 ${F(Math.round(d.cost.at_target_krw / 1e6))}백만원 / 현재 ${F(Math.round(d.cost.now_krw / 1e6))}백만원` : `현재 ${F(Math.round(d.cost.now_krw / 1e6))}백만원`} — ${E(d.cost.basis)} ${tag('자동 계산 · 보상 권한자만')}</div>` : ''}</div>
        <div class="panel"><div class="sect"><h3>월말 인원과 연말 전망</h3><span class="hint">실적 = 월말 재직 인원 · 점선 = 현재에서 연말 전망값까지 직선 연결(월별 경로 아님)</span></div><div id="ch" style="height:300px"></div></div>
        <div class="grid2">
          <div class="panel"><div class="sect"><h3>연말까지의 브리지</h3><span class="hint">산술 합 · 충원율 ${N(d.fill_pct.value)}% · 월 퇴사율 ${N(d.exit_pct.value, 2)}% (전사 최근 데이터)</span></div><div id="wf" style="height:280px"></div></div>
          <div class="panel"><div class="sect"><h3>왜 모자라나 — 입사 · 퇴사 · TO</h3></div><div class="hint" style="margin-bottom:6px">${E(c.label)}</div>
            ${App.table([{key: 'k', label: '지표'}, {key: 'a', label: '이번 기간', num: 1}, {key: 'b', label: '이전 기간', num: 1}, {key: 'x', label: '차이', num: 1, render: r => r.x === null ? '—' : `${r.x > 0 ? '+' : ''}${F(r.x, r.dp || 0)}`}],
              [['입사', 'hires'], ['퇴사', 'exits'], ['TO 승인', 'to_opened'], ['목표 입사일 도래 TO', 'to_due'], ['그중 충원', 'to_filled'], ['충원율 %', 'fill_pct', 1], ['평균 인원', 'avg_hc', 1]]
                .map(([k, f, dp]) => ({k, a: N(c.current[f], dp || 0), b: N(c.previous[f], dp || 0), x: c.current[f] === null || c.previous[f] === null ? null : c.current[f] - c.previous[f], dp})))}
            <div class="hint" style="margin-top:6px">인원 변화 = 입사 − 퇴사, 입사 ≈ TO × 충원율, 퇴사 ≈ 인원 × 퇴사율로 나눠 봅니다. 원인 판정이 아닙니다.</div></div></div>
        <div class="panel"><div class="sect"><h3>본부별</h3>${d.unit_target_sum !== null && hasT && d.unit_target_sum !== t.target ? `<span class="tag t-warn">본부 목표 합 ${F(d.unit_target_sum)}명 ≠ 전사 목표 ${F(t.target)}명</span>` : ''}
            <span class="hint">본부(그룹) 단위 · 경영진 바로 아래는 'OO 직속' · 월말 변화에 본부 간 발령 포함 · 10명 미만은 오차 큼</span></div><div id="ut"></div></div>
        <div class="panel"><div class="sect"><h3>방법별 과거 오차</h3><span class="hint">과거 각 시점에서 같은 남은 개월 수(${t.months_left}개월)로 예측해 실제와 비교</span></div>
          ${App.table([{key: 'label', label: '방법'}, {key: 'proj', label: '이번 전망', num: 1, render: m => N(m.proj)}, {key: 'mae', label: '평균 오차(명)', num: 1, render: m => N(m.mae, 2)}, {key: 'n_origins', label: '시점 수', num: 1},
            {key: 'x', label: '', render: m => (m.method === basis ? '<span class="tag t-acc">회의 기준</span> ' : '') + (m.lowest_mae ? '<span class="tag t-mute">오차 최소</span>' : '')}], Object.values(t.methods))}
          <div class="hint" style="margin-top:6px">${basis ? `회의 기준: ${E(M[basis])} (${E(d.basis_set_by.updated_at.slice(0, 10))} 지정)` : '회의 기준 미지정 — 인사팀장이 지정합니다. 지정 전에는 오차가 작은 방법을 보여 줍니다.'}</div></div>
        <div class="panel"><div class="sect"><h3>계산 기준과 한계</h3></div><ul class="notes">${d.notes.map(n => `<li>${E(n)}</li>`).join('')}</ul></div>`;

      const uk = basis || shown;
      const rows = d.units.map(u => ({...u, proj: (u.methods[uk] || {}).proj, mae: (u.methods[uk] || {}).mae}));
      const bar = u => { const mx = Math.max(u.headcount, u.target || 0, u.proj || 0, 1);
        return `<div class="hc-bullet" title="현재 ${u.headcount} · 목표 ${u.target ?? '—'}"><i style="width:${u.headcount / mx * 100}%"></i>${u.target !== null && u.target !== undefined ? `<b style="left:${u.target / mx * 100}%"></b>` : ''}</div>`; };
      document.getElementById('ut').innerHTML = App.table([
        {key: 'name', label: '단위', render: u => `<span class="nw">${E(u.name)}</span>${u.small ? ' <span class="tag t-mute">소규모</span>' : ''}${u.org_closed ? ' <span class="tag t-warn">조직 변경 — 목표 재지정 필요</span>' : ''}`},
        {key: 'headcount', label: '현재', num: 1}, {key: 'target', label: '목표', num: 1, render: u => u.target === null || u.target === undefined ? '<span class="muted">—</span>' : F(u.target)},
        {key: 'b', label: '현재 · 목표', render: bar},
        {key: 'proj', label: `평소대로 (${M[uk]})`, num: 1, render: u => u.proj === null || u.proj === undefined ? '—' : `${N(u.proj)} <span class="muted">± ${N(u.mae, 1)}</span>`},
        {key: 'pace_hc', label: '지금 속도', num: 1, render: u => N(u.pace_hc)},
        {key: 'need', label: '필요 월 순증', num: 1, render: u => u.need_monthly === undefined ? '—' : N(u.need_monthly, 2)},
        {key: 'open_to', label: '열린 TO', num: 1}, {key: 'v', label: '판정', render: verdict}], rows, {empty: '단위 없음'});

      // main chart: history + projections to target month
      const fut = []; { let [y, m] = d.as_of.slice(0, 7).split('-').map(Number); const end = d.target_date.slice(0, 7);
        while (true) { const k = `${y}-${String(m).padStart(2, '0')}`; if (!d.history.some(h => h.month === k)) fut.push(k); if (k >= end) break; m === 12 ? (y++, m = 1) : m++; } }
      const xs = d.history.map(h => h.month).concat(fut), last = d.history.length - 1;
      const proj = (v, name, dash) => ({name, type: 'line', symbol: 'none', lineStyle: {type: dash}, data: xs.map((x, i) => i === last ? d.history[last].hc : i === xs.length - 1 ? v : null), connectNulls: true});
      const series = [{name: '월말 인원', type: 'line', symbolSize: 6, data: d.history.map(h => h.hc).concat(fut.map(() => null))},
        ...Object.keys(M).filter(k => bm(k).proj !== null).map(k => proj(bm(k).proj, `① ${M[k]}`, k === shown ? 'dashed' : 'dotted'))];
      if (t.pace_hc !== null) series.push(proj(t.pace_hc, '② 지금 속도', 'dotted'));
      if (hasT) series.push({name: '목표', type: 'scatter', symbol: 'diamond', symbolSize: 14, data: xs.map((x, i) => i === xs.length - 1 ? t.target : null),
        label: {show: true, position: 'left', formatter: `목표 ${F(t.target)}`}});
      App.chart(document.getElementById('ch'), {legend: {top: 0, icon: 'roundRect'}, grid: {left: 48, right: 24, top: 36, bottom: 28}, xAxis: {type: 'category', data: xs},
        yAxis: {type: 'value', scale: true, splitLine: {lineStyle: {color: '#EEF0F3'}}}, series});
      // bridge
      const br = t.bridge, steps = [['현재', t.headcount, 1], ['확정 일정', br.confirmed], ['열린 TO × 충원율', br.to_fill], ['예상 추가 퇴사', -br.extra_exits], ['연말 시나리오', br.scenario_hc, 1]];
      let run = 0; const base = [], val = [];
      steps.forEach(([, v, tot]) => { if (tot) { base.push(0); val.push({value: v, itemStyle: {color: '#22252A'}}); run = v; }
        else { base.push(v >= 0 ? run : run + v); val.push({value: Math.abs(v), itemStyle: {color: v >= 0 ? '#245D99' : '#8C929B'}}); run += v; } });
      App.chart(document.getElementById('wf'), {grid: {left: 48, right: 16, top: 24, bottom: 40}, tooltip: {trigger: 'axis', axisPointer: {type: 'shadow'},
          formatter: ps => { const s = steps[ps[0].dataIndex]; return `${s[0]}: ${s[2] ? '' : s[1] >= 0 ? '+' : '−'}${F(Math.abs(s[1]), 1)}명`; }},
        xAxis: {type: 'category', data: steps.map(s => s[0]), axisLabel: {interval: 0, fontSize: 11.5}}, yAxis: {type: 'value', scale: false, splitLine: {lineStyle: {color: '#EEF0F3'}}},
        series: [{type: 'bar', stack: 'w', data: base, itemStyle: {color: 'transparent'}, emphasis: {disabled: true}},
          {type: 'bar', stack: 'w', data: val, barMaxWidth: 46, itemStyle: {borderRadius: [4, 4, 0, 0]}, label: {show: true, position: 'top', formatter: p => F(p.value, 1)},
            markLine: hasT ? {symbol: 'none', lineStyle: {color: '#B42318', type: 'dashed'}, label: {formatter: `목표 ${F(t.target)}`, position: 'insideEndTop'}, data: [{yAxis: t.target}]} : undefined}]});

      document.getElementById('yr').onchange = e => { year = +e.target.value; load(); };
      document.getElementById('prt').onclick = () => window.print();
      document.getElementById('csv').onclick = () => {
        const head = ['단위', '현재', '목표', `평소대로(${M[uk]})`, 'MAE', '지금 속도', '필요 월 순증', '열린 TO', '판정'];
        const body = [['전사', t.headcount, t.target ?? '', bm(uk).proj ?? '', bm(uk).mae ?? '', t.pace_hc ?? '', t.need_monthly ?? '', t.open_to, t.verdict || ''],
          ...rows.map(u => [u.name, u.headcount, u.target ?? '', u.proj ?? '', u.mae ?? '', u.pace_hc ?? '', u.need_monthly ?? '', u.open_to, u.verdict || ''])];
        const csv = '\ufeff' + [head, ...body].map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
        const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], {type: 'text/csv'})); a.download = `headcount_pace_${year}_${d.as_of}.csv`; a.click();
      };
      document.getElementById('hist').onclick = async () => {
        const h = await App.api('/api/analytics/headcount-targets/history?year=' + year);
        const nm = Object.fromEntries(d.units.map(u => [u.unit, u.name]));
        App.modal({title: `${year}년 목표 변경 이력`, wide: true, cancelLabel: '닫기', body: App.table([{key: 'set_at', label: '일시', render: r => E(r.set_at.slice(0, 16).replace('T', ' '))},
          {key: 'org_id', label: '단위', render: r => E(r.org_id ? nm[r.org_id] || r.org_id : '전사')}, {key: 'target_hc', label: '목표', num: 1}, {key: 'change_reason', label: '변경 사유'}, {key: 'note', label: '메모'},
          {key: 'set_by_name', label: '입력자'}, {key: 's', label: '상태', render: r => r.superseded_at ? `<span class="muted">대체됨 ${E(r.superseded_at.slice(0, 10))}</span>` : '<span class="tag t-ok">현재</span>'}], h, {empty: '이력 없음'})});
      };
      const edT = document.getElementById('edT');
      if (edT) edT.onclick = () => {
        const live = [{org_id: '', name: '전사', hc: t.headcount, cur: d.total.target_row}].concat(d.units.filter(u => u.targetable || u.target_row).map(u => ({org_id: u.unit, name: u.name, hc: u.headcount, cur: u.target_row})));
        App.modal({title: `${year}년 말 목표 인원`, wide: true, okLabel: '저장', footNote: '이미 입력된 목표를 바꾸거나 지우면 사유 필수 · 이전 값은 이력으로 남음',
          body: `<div class="tablewrap"><table><thead><tr><th>단위</th><th class="num">현재</th><th class="num">목표 인원</th><th>메모</th></tr></thead><tbody>${live.map(r => `<tr>
              <td>${E(r.name)}</td><td class="num">${F(r.hc)}</td><td class="num"><input type="number" min="0" step="1" data-o="${E(r.org_id)}" value="${r.cur ? r.cur.target_hc : ''}" style="width:100px;text-align:right"></td>
              <td><input data-n="${E(r.org_id)}" value="${E(r.cur && r.cur.note || '')}" style="width:100%"></td></tr>`).join('')}</tbody></table></div>
            <div class="form" style="margin-top:12px">${App.fields([{name: 'reason', label: '변경 사유 (기존 목표를 바꿀 때)', type: 'textarea', full: true}])}</div>`,
          onOk: async m => {
            const targets = [...m.body.querySelectorAll('[data-o]')].map(i => ({org_id: i.dataset.o || null, target_hc: i.value.trim(), note: m.body.querySelector(`[data-n="${i.dataset.o}"]`).value.trim()}));
            const r = await App.api('/api/analytics/headcount-targets', {method: 'PUT', body: {year, targets, reason: App.read(m.body).reason}});
            App.toast(r.changed ? `${r.changed}건 저장했습니다` : '바뀐 값이 없습니다'); load();
          }});
      };
      const edB = document.getElementById('edB');
      if (edB) edB.onclick = () => App.modal({title: '회의 기준 방법', okLabel: '지정', body: `<div class="note">회의에서 예상치로 쓸 방법을 고릅니다. 과거 오차는 참고이며, 이번 해가 과거와 다르게 흘러가면 더 빗나갈 수 있습니다.</div>
          <div class="choices" style="grid-template-columns:1fr">${Object.keys(M).map(k => `<label class="choice"><input type="radio" name="bm" value="${k}" ${k === (basis || shown) ? 'checked' : ''}>
            <span><b>${E(M[k])}</b><small>이번 전망 ${N(bm(k).proj)}명 · 과거 오차 ± ${N(bm(k).mae, 2)}명 (n=${bm(k).n_origins})</small></span></label>`).join('')}</div>`,
        onOk: async m => { await App.api('/api/analytics/headcount-pace/settings', {method: 'PUT', body: {year, basis_method: m.body.querySelector('input[name=bm]:checked').value}}); App.toast('회의 기준을 지정했습니다'); load(); }});
    }
    await load();
  }});
