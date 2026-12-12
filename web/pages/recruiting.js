/* 채용 TO 관리 (경량 — ATS 아님). 진행 중 / 완료 탭, TO 요청(4-eyes 승인 후 오픈), 그룹(N명) 단위 목록 -> TO 상세. */
App.page({title: '채용 TO 관리', crumb: ['채용 관리'], desc: 'TO 1건 = 승인된 채용 요청 1건(여러 명 가능). 승인 인원이 모두 충원·취소되면 자동으로 완료 탭으로 이동합니다',
  actions: me => me.actions.includes('recruiting.edit') ? '<button class="primary" id="newTo">+ TO 요청</button>' : '',
  render: async (el, {me, today}) => {
    const E = App.esc, qs = App.qs;
    let view = qs.get('view') === 'completed' ? 'completed' : 'active', plan = qs.get('plan') || '', q = qs.get('q') || '';
    const base = await App.api('/api/recruiting/tos?view=all');
    el.innerHTML = `<div class="kpis">${['OPEN', 'IN_PROGRESS', 'OFFER', 'ACCEPTED', 'ON_HOLD'].map(k => `<div class="kpi"><b>${base.status_counts[k] || 0}</b><span>${E(base.status_ko[k])}</span></div>`).join('')}
        <div class="kpi"><b>${base.rows.filter(r => r.overdue).length}</b><span>목표 입사일 경과 (미충원)</span></div></div>
      ${base.pending_requests.length ? `<div class="note">승인 대기 TO 요청 ${base.pending_requests.length}건: ${base.pending_requests.map(p => E(p.summary)).join(' · ')} — <a href="corehr.html">결재함에서 승인</a> (요청자 본인은 승인 불가)</div>` : ''}
      <div class="panel"><div class="tabs" role="tablist"><button role="tab" data-v="active">진행 중</button><button role="tab" data-v="completed">완료 · 취소</button></div>
        <form class="filters" id="f"><label>채용 계획<select name="plan"><option value="">전체</option>${base.plans.map(p => `<option ${p === plan ? 'selected' : ''}>${E(p)}</option>`).join('')}</select></label>
          <label>검색<input name="q" value="${E(q)}" placeholder="TO·직무·조직"></label><button class="primary">조회</button></form>
        <div id="res"></div>
        <div class="hint">시드 TO는 1건 = 1명입니다(구분·요청 인원 기록 없음 → "미확인"). 상태: 오픈 → 진행 중(면접) → 오퍼 → 오퍼 수락 → 입사 승인 시 충원. 보류는 별도 표시.</div></div>`;
    const f = document.getElementById('f');
    const cls = {OPEN: '', IN_PROGRESS: 't-acc', OFFER: 't-acc', ACCEPTED: 't-ok', ON_HOLD: 't-warn', COMPLETED: 't-ok', CANCELLED: 't-mute'};
    function draw() {
      document.querySelectorAll('.tabs button').forEach(b => { b.setAttribute('aria-selected', b.dataset.v === view); b.classList.toggle('on', b.dataset.v === view); });
      const done = r => ['COMPLETED', 'CANCELLED'].includes(r.status);
      const rows = base.rows.filter(r => (view === 'completed') === done(r) && (!plan || r.plan_id === plan)
        && (!q || `${r.group_id} ${r.requisition_ids.join(' ')} ${r.job_title} ${r.org_name}`.toLowerCase().includes(q.toLowerCase())));
      document.getElementById('res').innerHTML = App.table([
        {key: 'group_id', label: 'TO', render: r => `<a href="to.html?id=${encodeURIComponent(r.group_id)}">${E(r.group_id)}</a>${r.source === 'APP' ? '' : ' <span class="muted">시드</span>'}`},
        {key: 'job_title', label: '직무'}, {key: 'org_name', label: '조직', render: r => `<a href="org.html?focus=${encodeURIComponent(r.org_id)}">${E(r.org_name)}</a>`},
        {key: 'work_country', label: '국가', render: r => E(App.L('country', r.work_country))}, {key: 'req_type', label: '구분', render: r => r.req_type ? (r.req_type === 'NEW' ? '신규' : '대체') : '<span class="blank">미확인</span>'},
        {key: 'approved', label: '승인', num: 1}, {key: 'filled', label: '충원', num: 1}, {key: 'open', label: '잔여', num: 1},
        {key: 'status', label: '상태', render: r => `<span class="tag ${cls[r.status]}">${E(r.status_ko)}</span>${r.overdue ? ' <span class="tag t-warn">목표일 경과</span>' : ''}`},
        {key: 'approved_date', label: '승인일'}, {key: 'target_start_date', label: '목표 입사일'}, {key: 'days_open', label: '경과(일)', num: 1},
        {key: 'hiring_manager', label: 'Hiring Manager', render: r => r.hiring_manager ? `<a href="employee.html?id=${encodeURIComponent(r.hiring_manager_id)}">${E(r.hiring_manager)}</a>` : ''},
        {key: 'candidates', label: '후보자', num: 1}, {key: 'plan_id', label: '계획'}], rows, {empty: view === 'active' ? '진행 중인 TO 없음' : '완료된 TO 없음'});
    }
    const sync = () => history.replaceState(null, '', '?' + new URLSearchParams({...(view === 'completed' ? {view} : {}), ...(plan ? {plan} : {}), ...(q ? {q} : {})}));
    document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => { view = b.dataset.v; sync(); draw(); });
    f.onsubmit = e => { e.preventDefault(); const v = App.form(f); plan = v.plan || ''; q = v.q || ''; sync(); draw(); };
    draw();
    const nb = document.getElementById('newTo');
    if (nb) nb.onclick = () => App.modal({title: 'TO 요청', wide: true, okLabel: '결재 요청', footNote: '승인(다른 사용자) 후 승인 인원만큼 TO가 오픈됩니다 · 감사 기록',
      body: `<div class="form">${App.fields([
        {name: 'job_title', label: '직무', required: true}, {name: 'org_id', label: '조직', type: 'org', required: true},
        {name: 'work_country', label: '근무국가', type: 'select', required: true, blank: false, options: [['KR', App.L('country', 'KR')], ['US', App.L('country', 'US')]]},
        {name: 'req_type', label: '구분', type: 'select', required: true, blank: false, options: [['NEW', '신규 (증원)'], ['REPLACEMENT', '대체 (결원 보충)']]},
        {name: 'replaces_employee_id', label: '대체 대상 직원', type: 'employee', hint: '대체 채용일 때만'},
        {name: 'requested_count', label: '요청 인원', type: 'number', min: 1, required: true, value: 1}, {name: 'approved_count', label: '승인 인원', type: 'number', min: 1, required: true, value: 1},
        {name: 'request_date', label: '요청일', type: 'date', required: true, value: today}, {name: 'open_date', label: '오픈 예정일', type: 'date', hint: '비우면 승인일'},
        {name: 'target_start_date', label: '목표 입사일', type: 'date', required: true}, {name: 'budget_base_krw', label: '1인 기본연봉 예산 (KRW)', type: 'number', min: 0, required: true},
        {name: 'priority', label: '우선순위', type: 'select', blank: false, options: [['Normal', '보통'], ['High', '높음']]},
        {name: 'hiring_manager_id', label: 'Hiring Manager', type: 'employee'}, {name: 'hr_owner', label: '담당 HR'},
        {name: 'jd_link', label: 'JD 링크', full: true}, {name: 'ats_link', label: '외부 ATS 링크', full: true}, {name: 'reason', label: '요청 사유', type: 'textarea', required: true, full: true}])}</div>`,
      onOk: async m => { const p = App.read(m.body);
        await App.api('/api/recruiting/to-requests/validate', {method: 'POST', body: p});
        await App.api('/api/corehr/requests', {method: 'POST', body: {type: 'TO_OPEN', payload: p}});
        App.toast('결재 요청했습니다 — 승인되면 TO가 오픈됩니다'); setTimeout(() => location.reload(), 400); }});
  }});
