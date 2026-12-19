App.page({title: 'People Analytics 요약', crumb: [['summary.html', 'People Analytics']], desc: '인력 구성은 DB 실시간 집계(조직 필터 적용) · 인원 추이와 전사 지표는 게시된 분석 스냅샷(검증 통과본) 기준',
  actions: me => `<a class="btn" href="analytics.html">상세 분석</a>`, render: async (el, {me, meta}) => {
  const ws = await App.api('/api/workspace');
  const canA = me.actions.includes('analytics');
  let a = null, note = '';
  if (canA) a = await App.api('/api/analytics/latest').catch(e => { note = `<div class="note">게시된 분석 스냅샷이 없습니다 (${App.esc(e.message)}). 인력 구성은 DB에서 바로 집계합니다.</div>`; return null; });
  let html = '';
  if (canA) {
    html += `${note}<form class="pa-filter" id="wff"><label>조직 (하위 포함)<select name="org_id"><option value="">전체</option></select></label>
      <label>기준일<input type="date" name="as_of" value="${App.esc(App.qs.get('as_of') || meta.business_date)}"></label><button class="primary">조회</button>
      <span class="pa-meta">${a ? `스냅샷 ${App.esc(a.run_id)} · 독립 검증 ${a.payload.verification.checked}건 · 불일치 ${a.payload.verification.mismatches}` : ''}</span></form>
      <div id="wfb" class="pa"><div class="empty">불러오는 중…</div></div>`;
  }
  const pend = ws.pending;
  html += `<div class="pa-sec"><h3>대응 과제 · 일정</h3></div><div class="grid2"><div class="panel pa-card"><h2>대응 과제 · 확인 필요</h2>
    ${pend.hr_change_requests !== undefined ? `<div>인사 변경 승인 대기 <b>${pend.hr_change_requests}</b>건 · <a href="corehr.html">처리</a></div>` : ''}
    ${pend.certificate_requests !== undefined ? `<div>증명서 검토 대기 <b>${pend.certificate_requests}</b>건 · <a href="certificates.html">처리</a></div>` : ''}
    ${pend.quality_open_items ? '<h2 style="margin-top:12px">검증 미해결 항목</h2>' + App.table([{key: 'rule_id', label: '규칙'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'error_count', label: '건수', num: 1}, {key: 'description', label: '설명'}], pend.quality_open_items) : ''}
    ${pend.visa_expiring_90d ? '<h2 style="margin-top:12px">비자 90일 내 만료 (제한 정보)</h2>' + App.table([{key: 'employee_id', label: '사번', render: r => `<a href="employee.html?id=${App.esc(r.employee_id)}">${App.esc(r.employee_id)}</a>`}, {key: 'visa_type', label: '비자'}, {key: 'visa_expiry', label: '만료일'}], pend.visa_expiring_90d) : ''}
    <h2 style="margin-top:12px">대응 과제</h2>${App.table([{key: 'title', label: '과제'}, {key: 'source_metric', label: '근거 지표'}, {key: 'owner_user_id', label: '담당'}, {key: 'due_date', label: '기한'}, {key: 'status', label: '상태'}], ws.actions, {empty: '등록된 과제 없음'})}
    ${canA ? `<form class="inline" id="act" style="margin-top:8px"><label>과제<input name="title" required size="28"></label><label>근거 지표<input name="source_metric" placeholder="예: TURNOVER"></label><label>기한<input type="date" name="due_date" required></label><button>등록</button></form>` : ''}
    </div><div class="panel pa-card"><h2>예정 입·퇴사</h2><div class="sub">확정 예정 입·퇴사. 입사·퇴사 처리되면 Completed로 바뀌어 전망에서 중복 집계되지 않음</div>
    ${App.table([{key: 'effective_date', label: '효력일'}, {key: 'event_type', label: '유형'}, {key: 'org_id', label: '조직'}, {key: 'requisition_id', label: 'TO'}, {key: 'employee_id', label: '사번'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], ws.upcoming_events)}</div></div>
    <div class="panel pa-card"><h2>적용 중인 정책 결정</h2>${App.table([{key: 'description', label: '내용'}, {key: 'value', label: '값'}], meta.decisions)}${App.dev(meta.decisions.map(d => d.key).join(', '), '설정 키')}</div>`;
  el.innerHTML = (canA ? '<div class="panel ins" id="ins"><div class="empty">인사이트 불러오는 중…</div></div>' : '') + html;
  if (canA) insights(document.getElementById('ins'));

  // 인력 구성: live DB aggregates (사번 distinct, 휴직 포함), filtered by org subtree; no fields inferred (없으면 미확인)
  const wff = document.getElementById('wff');
  if (wff) {
    const E = App.esc, F = App.fmt, sel = wff.querySelector('select');
    const Y = '#FFC928', K = '#22252A', G = '#B8BDC5', AX = {color: '#8C929B', fontSize: 11};
    const orgs = await App.orgList();
    sel.innerHTML += orgs.slice().sort((x, y) => x.org_name.localeCompare(y.org_name)).map(o => `<option value="${E(o.org_id)}" ${App.qs.get('org_id') === o.org_id ? 'selected' : ''}>${E(o.org_name)}</option>`).join('');
    const unk = '<span class="blank">미확인</span>';
    const num = (v, u, d = 1) => v === null || v === undefined ? unk : `${F(v, d)}<small>${u}</small>`;
    const pct = (n, t) => t ? n / t * 100 : 0;
    const card = (title, body, sub = '', cls = '') => `<div class="pa-card ${cls}"><h4>${title}</h4>${sub ? `<div class="sub">${sub}</div>` : ''}${body}</div>`;
    const sec = (t, s) => `<div class="pa-sec"><h3>${t}</h3>${s ? `<span>${s}</span>` : ''}</div>`;
    // horizontal bars (HTML): name · track · n명 (x%)
    const hbars = (rows, total, color, rank) => {
      rows = rows.filter(r => r.n || !rank);
      if (!rows.length) return `<div class="empty">미확인</div>`;
      const mx = Math.max(...rows.map(r => r.n), 1);
      return `<div class="pa-hbars">${rows.map((r, i) => { const nm = r.name ?? r.label;
        return `<div class="pa-hb" title="${E(nm)}: ${r.n}명 (${F(pct(r.n, total), 1)}%)">${rank ? `<i>${i + 1}</i>` : ''}<span class="nm">${E(nm)}</span>
          <span class="tr"><span style="width:${r.n ? Math.max(pct(r.n, mx), 2) : 0}%;background:${color}"></span></span><b>${r.n}<small>명 · ${F(pct(r.n, total), 1)}%</small></b></div>`; }).join('')}</div>`;
    };
    // 100% stacked bar (HTML) + legend with n and %
    const stack = (parts) => {
      const t = parts.reduce((s, p) => s + p.n, 0);
      if (!t) return `<div class="empty">미확인</div>`;
      return `<div class="pa-stack">${parts.filter(p => p.n).map(p => `<span style="flex:${p.n};background:${p.c}" title="${E(p.name)}: ${p.n}명 (${F(pct(p.n, t), 1)}%)"></span>`).join('')}</div>
        <div class="pa-leg">${parts.map(p => `<span><i style="background:${p.c}"></i>${E(p.name)} <b>${p.n}</b>명 · ${F(pct(p.n, t), 1)}%</span>`).join('')}</div>`;
    };
    const SEQ = [K, Y, G, '#626871', '#E5E7EB'];
    const vbar = (id, rows, color) => { const t = rows.reduce((s, r) => s + r.n, 0);
      App.chart(document.getElementById(id), {grid: {left: 8, right: 8, top: 22, bottom: 4, containLabel: true},
        tooltip: {trigger: 'item', formatter: p => `${E(p.name)}<br><b>${p.value}명</b> · ${F(pct(p.value, t), 1)}%`},
        xAxis: {type: 'category', data: rows.map(r => r.label), axisTick: {show: false}, axisLine: {lineStyle: {color: '#E5E7EB'}}, axisLabel: {...AX, color: '#626871', interval: 0}},
        yAxis: {type: 'value', show: false},
        series: [{type: 'bar', data: rows.map(r => r.n), barWidth: '46%', itemStyle: {color, borderRadius: [6, 6, 0, 0]}, label: {show: true, position: 'top', color: K, fontSize: 11.5, fontWeight: 600}}]}); };
    const loadWf = async () => {
      const v = App.form(wff), w = await App.api('/api/analytics/workforce?' + new URLSearchParams(v)), D = w.definitions, S = w.status, g = w.gender;
      const u = new URLSearchParams(location.search); Object.entries(v).forEach(([k, x]) => x ? u.set(k, x) : u.delete(k)); history.replaceState(null, '', '?' + u);
      const gOK = g.status === 'OK', degT = w.degrees.reduce((s, r) => s + r.n, 0);
      const kpi = (val, label, sub) => `<div class="kpi"><b>${val}</b><span>${label}</span>${sub ? `<em>${sub}</em>` : ''}</div>`;
      const p = a && a.payload, o = p && p.overview, f = p && p.forecast, r = p && p.recruiting;
      const stat = (val, label) => `<div><b>${val}</b><span>${label}</span></div>`;
      document.getElementById('wfb').innerHTML = `<div class="pa-kpis">
          ${kpi(F(w.headcount), '재직 인원', '휴직 포함 · 사번 distinct')}
          ${kpi(gOK ? num(g.female_pct, '%') : `<span class="blank">${E(g.status)}</span>`, '여성 비율', gOK ? `여성 ${g.female} · 남성 ${g.male}${g.unknown ? ` · 미확인 ${g.unknown}` : ''}` : E(g.note))}
          ${kpi(num(w.tech.pct, '%'), 'Tech 인력 비율', `Tech ${w.tech.tech} · Non-Tech ${w.tech.non_tech}`)}
          ${kpi(num(w.research_adv.pct, '%'), '연구직 석·박사', `${w.research_adv.adv} / ${w.research_adv.n}명 (Tech 기준)`)}
          ${kpi(w.age.suppressed ? '<span class="blank">비공개</span>' : num(w.age.avg, '세'), '평균 연령', `기록 ${w.age.known} · 미확인 ${w.age.unknown}`)}
          ${kpi(num(w.tenure.avg, '년'), '평균 근속기간', `평균 실무경력 ${w.experience.avg == null ? '미확인' : F(w.experience.avg, 1) + '년'}`)}</div>
        ${sec('인력 구성', '선택 조직 기준')}
        <div class="pa-g3">
          ${card('성별', gOK ? `<div class="pa-donut"><div id="wg"></div><div class="pa-leg col">
              <span><i style="background:${Y}"></i>여성 <b>${g.female}</b>명 · ${F(g.female_pct, 1)}%</span><span><i style="background:${K}"></i>남성 <b>${g.male}</b>명 · ${F(g.male_pct, 1)}%</span>
              ${g.unknown ? `<span><i style="background:${G}"></i>미확인 <b>${g.unknown}</b>명</span>` : ''}</div></div>` : `<div class="empty">${E(g.status)}</div>`, E(g.note))}
          ${card('근무 국가', stack(w.country.map((c, i) => ({name: c.name, n: c.n, c: SEQ[i] || G}))) + `<h4 class="mt">고용형태</h4>` + stack(w.employment_type.map((c, i) => ({name: c.name, n: c.n, c: SEQ[i] || G}))), '근무지 국가 · 계약 형태별 구성비')}
          ${card('직무 · 입사 유형', stack([{name: 'Tech', n: w.tech.tech, c: K}, {name: 'Non-Tech', n: w.tech.non_tech, c: Y}]) + `<h4 class="mt">신입 · 경력 입사</h4>` + stack([{name: '경력', n: w.entry.experienced, c: K}, {name: '신입', n: w.entry.new, c: Y}]), 'Tech = 주소속 조직 기능 기준')}
        </div>
        ${sec('경력 및 근속', '인원 수 기준 구간 분포')}
        <div class="pa-g3">
          ${card('연령대', w.age.bands.length ? '<div id="wa" class="pa-ch"></div>' : `<div class="empty">${w.age.suppressed ? '소집단 비공개' : '미확인 (생년월일 기록 없음)'}</div>`, `평균 ${w.age.suppressed ? '비공개' : w.age.avg == null ? '미확인' : F(w.age.avg, 1) + '세'}`)}
          ${card('실무경력', '<div id="we" class="pa-ch"></div>', `평균 ${w.experience.avg == null ? '미확인' : F(w.experience.avg, 1) + '년'} · 입사 전 경력 + 현 재직기간`)}
          ${card('근속기간', '<div id="wt" class="pa-ch"></div>', `평균 ${w.tenure.avg == null ? '미확인' : F(w.tenure.avg, 1) + '년'} · 현 회사 재직기간`)}
        </div>
        ${sec('인재 전문성', '최종학력 기준 · 상위 10개')}
        <div class="pa-g2">
          ${card('최종학력', hbars(w.degrees, degT, K) + `<div class="pa-foot">연구직(Tech) 석·박사 <b>${w.research_adv.adv}</b> / ${w.research_adv.n}명 · ${w.research_adv.pct == null ? '미확인' : F(w.research_adv.pct, 1) + '%'}</div>`, E(D.degree))}
          ${card('주요 출신 대학', hbars(w.schools, w.headcount, Y, 1), '재직 인원 대비 비율')}
          ${card('주요 전공', hbars(w.majors, w.headcount, Y, 1), '재직 인원 대비 비율')}
          ${card('주요 이전 근무 기업', hbars(w.employers, w.headcount, G, 1), '가상 이력 라벨 · 재직 인원 대비 비율')}
        </div>
        ${sec('조직 현황', '')}
        <div class="pa-g21">
          ${card('월말 재직 인원 추이', p ? '<div id="hc" class="pa-ch tall"></div>' : '<div class="empty">게시된 스냅샷 없음</div>', p ? `전사 · * 부분 월(${E(p.as_of)})은 완결 월과 직접 비교하지 않음` : '')}
          <div class="pa-card"><h4>선택 조직</h4><div class="pa-stats">${stat(F(S.leaders), '직책자')}${stat(F(S.concurrent), '겸직자')}${stat(F(S.on_leave), '휴직자 (재직 포함)')}${stat(F(S.research_service), '전문연구요원 (복무 중)')}</div>
            ${p ? `<h4 class="mt">전사 · 스냅샷 기준</h4><div class="pa-stats">${stat(F(o.terminated_total), '누적 퇴사')}${stat(F(o.stock_holders), '옵션 보유 재직자')}${stat(F(r.approved), `승인 TO (${E(r.plan_id)})`)}${stat(`${F(f.confirmed_headcount)} → ${F(f.expected_headcount, 1)}`, `${E(f.horizon)} 확정 → 기대값 (가정)`)}</div>` : ''}</div>
        </div>
        <div class="hint">${E(D.tech)} · ${E(D.experience)} · ${E(D.top)} · 학교·회사명은 가상 이력의 라벨입니다.</div>`;
      if (gOK) App.chart(document.getElementById('wg'), {tooltip: {trigger: 'item', formatter: q => `${q.name}<br><b>${q.value}명</b> · ${F(q.percent, 1)}%`},
        series: [{type: 'pie', radius: ['62%', '88%'], padAngle: 2, itemStyle: {borderRadius: 6}, label: {show: true, position: 'center', formatter: () => `{v|${F(g.female_pct, 1)}%}\n{l|여성}`,
          rich: {v: {fontSize: 20, fontWeight: 700, color: K}, l: {fontSize: 11.5, color: '#626871', padding: [4, 0, 0, 0]}}}, emphasis: {scale: false, label: {show: true}}, labelLine: {show: false},
          data: [{name: '여성', value: g.female, itemStyle: {color: Y}}, {name: '남성', value: g.male, itemStyle: {color: K}}, ...(g.unknown ? [{name: '미확인', value: g.unknown, itemStyle: {color: G}}] : [])]}]});
      if (w.age.bands.length) vbar('wa', w.age.bands, Y);
      vbar('we', w.experience.bands, K);
      vbar('wt', w.tenure.bands, Y);
      if (p) App.chart(document.getElementById('hc'), {grid: {left: 8, right: 16, top: 16, bottom: 4, containLabel: true},
        xAxis: {type: 'category', boundaryGap: false, data: p.trends.map(t => t.start.slice(0, 7) + (t.partial ? '*' : '')), axisTick: {show: false}, axisLine: {lineStyle: {color: '#E5E7EB'}}, axisLabel: AX},
        yAxis: {type: 'value', splitLine: {lineStyle: {color: '#EEF0F3'}}, axisLabel: AX},
        tooltip: {trigger: 'axis', formatter: q => `${q[0].axisValue}<br><b>${q[0].value}명</b>`},
        series: [{type: 'line', name: '재직 인원', data: p.trends.map(t => t.headcount), showSymbol: false, smooth: .2, lineStyle: {width: 2, color: K}, itemStyle: {color: K},
          areaStyle: {color: {type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{offset: 0, color: 'rgba(255,201,40,.45)'}, {offset: 1, color: 'rgba(255,201,40,.04)'}]}}}]});
    };
    wff.onsubmit = e => { e.preventDefault(); loadWf().catch(x => App.toast(x.message, true)); };
    await loadWf();
  }
  const act = document.getElementById('act');
  if (act) act.onsubmit = async e => { e.preventDefault(); try { await App.api('/api/actions', {method: 'POST', body: {...App.form(act), source_version: a && a.run_id}}); location.reload(); } catch (x) { alert(x.message); } };
}});

/* 인사이트: rule-based brief from the computed aggregates (always), and an optional AI brief when the server has an API key.
   Only aggregate numbers go to the AI (server-side); nothing is stored in the browser. */
async function insights(box) {
  const E = App.esc;
  let b;
  try { b = await App.api('/api/analytics/insights'); } catch (e) { box.innerHTML = `<div class="note">인사이트를 불러오지 못했습니다 (${E(e.message)})</div>`; return; }
  box.innerHTML = `<div class="sect"><h3>이번 기준일 인사이트</h3><span class="hint">기준일 ${E(b.as_of)} · ${E(b.note)}</span></div>
    <ul class="ins-list">${b.rules.map(r => `<li><b>${E(r.title)}</b> ${E(r.detail)} <span class="src-tag">${E(r.basis)}</span></li>`).join('')}</ul>
    <div class="ins-ai">${b.ai_available ? `<form id="aif" class="ins-ask"><input name="question" maxlength="500" placeholder="질문 (선택) — 예: 조기 퇴사 비중을 어떻게 봐야 할까?"><button class="primary">AI 해석 받기</button></form>
        <div class="hint">집계 수치만 서버에서 AI(Google Gemini)로 보냅니다. 이름·사번은 보내지 않으며 호출은 감사 로그에 남습니다.</div><div id="aio"></div>`
      : `<div class="hint">AI 해석은 서버에 API 키가 설정된 환경에서만 켜집니다. 지금은 규칙 기반 요약만 표시합니다.</div>`}</div>`;
  const f = document.getElementById('aif');
  if (!f) return;
  f.onsubmit = async ev => {
    ev.preventDefault();
    const out = document.getElementById('aio'), btn = f.querySelector('button');
    btn.disabled = true; out.innerHTML = '<div class="empty">AI가 수치를 해석하는 중… (수십 초 걸릴 수 있음)</div>';
    try {
      const r = await App.api('/api/analytics/insights/ai', {method: 'POST', body: App.read(f)});
      out.innerHTML = `<div class="ins-out"><div class="ins-badge">AI 생성 · 검토 필요 · ${E(r.model)} · ${E(r.generated_at.slice(0, 16).replace('T', ' '))}</div>
        <h4>${E(r.headline)}</h4><ul class="ins-list">${r.insights.map(x => `<li><b>${E(x.title)}</b> ${E(x.detail)}${x.numbers_used.length ? ` <span class="src-tag">${x.numbers_used.map(E).join(' · ')}</span>` : ''}${x.unverified_numbers.length ? ` <span class="tag t-warn" title="집계 수치에서 찾지 못한 숫자">수치 확인 필요: ${x.unverified_numbers.map(E).join(', ')}</span>` : ''}</li>`).join('')}</ul>
        ${r.check_next.length ? `<h4>확인해 볼 질문</h4><ul class="notes">${r.check_next.map(x => `<li>${E(x)}</li>`).join('')}</ul>` : ''}
        ${r.caveats.length ? `<h4>주의</h4><ul class="notes">${r.caveats.map(x => `<li>${E(x)}</li>`).join('')}</ul>` : ''}
        <div class="hint">AI 해석은 참고용입니다. 인과·유의성 판단이 아니며 숫자는 위 집계에서만 인용하도록 지시했습니다. 100% 합성 데이터.</div></div>`;
    } catch (e) { out.innerHTML = `<div class="note">${E(e.message)}</div>`; }
    btn.disabled = false;
  };
}
