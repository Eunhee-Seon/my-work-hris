/* 채용 TO 관리 (경량 — ATS 아님). 진행 중 / 완료 탭, TO 요청(4-eyes 승인 후 오픈), 그룹(N명) 단위 목록 -> TO 상세. */
App.page({title: '채용 TO 관리', crumb: ['채용 관리'], desc: 'TO 1건 = 승인된 채용 요청 1건(여러 명 가능). 승인 인원이 모두 충원·취소되면 자동으로 완료 탭으로 이동합니다',
  actions: me => me.actions.includes('recruiting.edit') ? '<button class="primary" id="newTo">+ TO 요청</button>' : '',
  render: async (el, {me, today}) => {
    const E = App.esc, qs = App.qs;
    const ds = App.ds, P = Object.fromEntries(qs);
    let view = P.view === 'completed' ? 'completed' : 'active';
    const base = await App.api('/api/recruiting/tos?view=all');
    const sc = base.status_counts, overdue = base.rows.filter(r => r.overdue).length;
    const opt = (name, list, v) => `<select name="${name}"><option value="">전체</option>${list.map(([k, l]) => `<option value="${E(k)}" ${k === v ? 'selected' : ''}>${E(l)}</option>`).join('')}</select>`;
    const countries = [...new Set(base.rows.map(r => r.work_country).filter(Boolean))].sort();
    el.innerHTML = ds.stats([...['OPEN', 'IN_PROGRESS', 'OFFER', 'ACCEPTED', 'ON_HOLD'].map(k => ({label: base.status_ko[k], value: App.fmt(sc[k] || 0), unit: '건'})),
        {label: '목표 입사일 경과 (미충원)', value: App.fmt(overdue), unit: '건'}])
      + (base.pending_requests.length ? ds.callout(`승인 대기 TO 요청 ${base.pending_requests.length}건: ${base.pending_requests.map(p => E(p.summary)).join(' · ')} — <a href="corehr.html">결재함에서 승인</a> (요청자 본인은 승인 불가)`, 'warn') : '')
      + `<form class="ds-filterbar" role="search" id="f">
          <label class="grow">검색<input name="q" value="${E(P.q || '')}" placeholder="TO · 직무 · 조직"></label>
          <label>채용 계획${opt('plan', base.plans.map(p => [p, p]), P.plan || '')}</label>
          <label>국가${opt('country', countries.map(c => [c, App.L('country', c)]), P.country || '')}</label>
          <label>구분${opt('type', [['NEW', '신규'], ['REPLACEMENT', '대체'], ['NONE', '미확인']], P.type || '')}</label>
          <button class="primary">조회</button><button type="button" id="reset">초기화</button></form>
      <div class="panel"><div class="tabs" role="tablist"><button role="tab" data-v="active">진행 중</button><button role="tab" data-v="completed">완료 · 취소</button></div>
        <div id="res"></div>
        <ul class="ds-hints"><li>시드 TO는 1건 = 1명입니다 (구분·요청 인원 기록 없음 → "미확인").</li><li>상태: 오픈 → 진행 중(면접) → 오퍼 → 오퍼 수락 → 입사 승인 시 충원. 보류는 별도 표시.</li><li>열 선택은 이 브라우저에만 저장됩니다 (열 이름만, 인사정보 없음).</li></ul></div>`;
    const f = document.getElementById('f');
    const cls = {OPEN: '', IN_PROGRESS: 't-acc', OFFER: 't-acc', ACCEPTED: 't-ok', ON_HOLD: 't-warn', COMPLETED: 't-ok', CANCELLED: 't-mute'};
    const COLS_KEY = 'nx_cols_recruiting', DEF_HIDDEN = ['work_country', 'approved', 'filled', 'approved_date', 'plan_id'];
    let hidden; try { hidden = JSON.parse(localStorage.getItem(COLS_KEY)); } catch (e) { hidden = null; }
    if (!Array.isArray(hidden)) hidden = DEF_HIDDEN;
    const status = r => `<span class="tag ${cls[r.status]}">${E(r.status_ko)}</span>${r.overdue ? ' <span class="tag t-warn">목표일 경과</span>' : ''}`;
    const typ = r => r.req_type ? (r.req_type === 'NEW' ? '신규' : '대체') : '<span class="blank">미확인</span>';
    const columns = [
      {key: 'group_id', label: 'TO', fixed: true, render: r => `<a href="to.html?id=${encodeURIComponent(r.group_id)}">${E(r.group_id)}</a>${r.source === 'APP' ? '' : ' <span class="muted">시드</span>'}`},
      {key: 'job_title', label: '직무'}, {key: 'org_name', label: '조직', render: r => `<a href="org.html?focus=${encodeURIComponent(r.org_id)}">${E(r.org_name)}</a>`},
      {key: 'status', label: '상태', render: status}, {key: 'req_type', label: '구분', render: typ},
      {key: 'open', label: '잔여', num: 1}, {key: 'target_start_date', label: '목표 입사일'}, {key: 'days_open', label: '경과(일)', num: 1},
      {key: 'hiring_manager', label: 'Hiring Manager', render: r => r.hiring_manager ? `<a href="employee.html?id=${encodeURIComponent(r.hiring_manager_id)}">${E(r.hiring_manager)}</a>` : ''},
      {key: 'candidates', label: '후보자', num: 1},
      {key: 'work_country', label: '국가', render: r => E(App.L('country', r.work_country))},
      {key: 'approved', label: '승인', num: 1}, {key: 'filled', label: '충원', num: 1},
      {key: 'approved_date', label: '승인일'}, {key: 'plan_id', label: '계획'}].map(c => ({...c, hidden: hidden.includes(c.key)}));
    function draw() {
      document.querySelectorAll('.tabs button').forEach(b => { b.setAttribute('aria-selected', b.dataset.v === view); b.classList.toggle('on', b.dataset.v === view); });
      const v = App.form(f), q = (v.q || '').toLowerCase(), done = r => ['COMPLETED', 'CANCELLED'].includes(r.status);
      const rows = base.rows.filter(r => (view === 'completed') === done(r) && (!v.plan || r.plan_id === v.plan) && (!v.country || r.work_country === v.country)
        && (!v.type || (v.type === 'NONE' ? !r.req_type : r.req_type === v.type))
        && (!q || `${r.group_id} ${r.requisition_ids.join(' ')} ${r.job_title} ${r.org_name}`.toLowerCase().includes(q)));
      App.grid(document.getElementById('res'), {key: 'group_id', rows, columns, pageSize: 100, sticky: 1, empty: view === 'active' ? '진행 중인 TO 없음' : '완료된 TO 없음',
        state: {hidden}, onState: s => { hidden = s.hidden; columns.forEach(c => c.hidden = hidden.includes(c.key)); try { localStorage.setItem(COLS_KEY, JSON.stringify(hidden)); } catch (e) { /* preference only */ } },
        cards: r => `<a class="ds-card" href="to.html?id=${encodeURIComponent(r.group_id)}"><b>${E(r.job_title)}</b> <span class="muted">${E(r.group_id)}</span> ${status(r)}<div class="muted">${E(r.org_name || '')} · ${typ(r)} · 잔여 ${App.fmt(r.open)} · 목표 ${E(r.target_start_date || '—')}</div></a>`});
    }
    const sync = () => { const v = App.form(f); history.replaceState(null, '', '?' + new URLSearchParams({...(view === 'completed' ? {view} : {}), ...Object.fromEntries(Object.entries(v).filter(([, x]) => x))})); };
    document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => { view = b.dataset.v; sync(); draw(); });
    f.onsubmit = e => { e.preventDefault(); sync(); draw(); };
    f.querySelectorAll('select').forEach(s => s.onchange = () => { sync(); draw(); });
    document.getElementById('reset').onclick = () => { f.reset(); f.querySelectorAll('input,select').forEach(x => x.value = ''); sync(); draw(); };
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
