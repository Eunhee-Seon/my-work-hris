/* 채용 TO 상세: 요청·승인 정보, 채용 건(1건=1명)별 상태·보류·오퍼·충원, 후보자(채널·단계만), 오퍼, 퍼널(기록/집계), 면접관(기본 vs 실제), 비용, 상태 이력.
   입사 처리는 기존 입사 등록(4-eyes)으로 연결 — 이 화면에서 직원을 만들지 않는다. */
(() => {
  const gid = App.qs.get('id');
  App.page({title: '채용 TO', crumb: [['recruiting.html', '채용 관리'], '채용 TO'], render: async (el, {me, today}) => {
    const t = await App.api(`/api/recruiting/tos/${encodeURIComponent(gid)}`);
    const E = App.esc, F = App.fmt, T = App.table, g = t.group, ed = t.can_edit, can = a => me.actions.includes(a);
    document.querySelector('.phead h1').textContent = `${t.group_id} · ${t.job_title}`;
    document.title = `${t.group_id} ${t.job_title} · NEXORA HRIS`;
    const STAGE = {Applied: '지원', Screen: '서류', Interview: '면접', Offer: '오퍼', Accepted: '오퍼 수락', Joined: '입사', Rejected: '불합격·철회', Withdrawn: '지원 철회·거절'};
    const OST = {OFFERED: '응답 대기', ACCEPTED: '수락', DECLINED: '거절', WITHDRAWN: '회사 철회'};
    const ost = o => o.status === 'ACCEPTED' && o.post_accept_status === 'NO_SHOW' ? '수락 후 입사 포기' : OST[o.status];
    const PUR = {GROWTH: '증원', REPLACEMENT: '대체'};
    const EV = {OPEN: '오픈', STATUS: '상태 변경', HOLD: '보류', RESUME: '재개', CANCEL: '취소'};
    const cls = {OPEN: '', IN_PROGRESS: 't-acc', OFFER: 't-acc', ACCEPTED: 't-ok', ON_HOLD: 't-warn', COMPLETED: 't-ok', CANCELLED: 't-mute'};
    const live = r => ['Sourcing', 'Interview', 'Offer', 'Accepted'].includes(r.status);
    const emp = (id, n) => id ? (can('directory') ? `<a href="employee.html?id=${encodeURIComponent(id)}">${E(n || id)}</a>` : E(n || id)) : '';
    const money = (c, v) => v === null || v === undefined ? '' : `${E(c)} ${F(v)}`;
    const reqOf = id => t.requisitions.find(r => r.requisition_id === id);
    el.innerHTML = `<a href="#" class="backlink" id="back">← 채용 TO 목록</a>
      <div class="panel"><div class="grid2"><dl class="kv">
        <dt>상태</dt><dd><span class="tag ${cls[t.status]}">${E(t.status_ko)}</span>${t.overdue ? ' <span class="tag t-warn">목표 입사일 경과</span>' : ''}</dd>
        <dt>조직 · 직무</dt><dd><a href="org.html?focus=${encodeURIComponent(t.org_id)}">${E(t.org_name)}</a> · ${E(t.job_title)} · ${E(App.L('country', t.work_country))}</dd>
        <dt>구분</dt><dd>${g ? (g.req_type === 'NEW' ? '신규 (증원)' : `대체 — ${emp(g.replaces_employee_id, g.replaces_name)}`) : t.req_type ? (t.req_type === 'NEW' ? '신규 (증원)' : '대체') + ' <span class="muted">(채용 건 상세 기준)</span>' : '<span class="blank">미확인 (시드 TO)</span>'}</dd>
        <dt>인원</dt><dd>요청 ${g ? g.requested_count : '<span class="blank">미확인</span>'} · 승인 ${t.approved} · 충원 ${t.filled}${t.started < t.filled ? ` (입사 예정 ${t.filled - t.started})` : ''} · 취소 ${t.cancelled} · <b>잔여 ${t.open}</b></dd>
        <dt>1인 기본연봉 예산</dt><dd>${App.won(t.budget_base_krw)} <span class="muted">(참고 · 오퍼 금액을 제안하지 않음)</span></dd>
        <dt>채용 계획</dt><dd>${E(t.plan_id)} · 우선순위 ${E(t.priority === 'High' ? '높음' : '보통')}</dd></dl>
      <dl class="kv"><dt>요청일 · 승인일</dt><dd>${g ? E(g.request_date) : '<span class="blank">미확인</span>'} · ${E(t.approved_date)}${g && g.open_date ? ` · 오픈 ${E(g.open_date)}` : ''}</dd>
        <dt>목표 입사일</dt><dd>${E(t.target_start_date)}${t.days_open !== null ? ` <span class="muted">(승인 후 ${t.days_open}일 경과 · 보류 ${t.hold_days}일)</span>` : ''}</dd>
        <dt>Hiring Manager</dt><dd>${t.hiring_manager_id ? emp(t.hiring_manager_id, t.hiring_manager) : '<span class="blank">미지정</span>'}</dd>
        <dt>담당 HR · 승인자</dt><dd>${E((g && g.hr_owner) || '—')} · ${E((g && g.approver) || '—')}</dd>
        <dt>링크</dt><dd>${g && g.jd_link ? `<a href="${E(g.jd_link)}" target="_blank" rel="noopener">JD</a>` : '<span class="blank">JD 없음</span>'}${g && g.ats_link ? ` · <a href="${E(g.ats_link)}" target="_blank" rel="noopener">외부 ATS</a>` : ''}</dd>
        ${g ? `<dt>요청 사유</dt><dd>${E(g.reason)} <span class="muted">(결재 ${E(g.request_id)})</span></dd>` : ''}</dl></div></div>

      <div class="panel"><div class="sect"><h3>채용 건 (1건 = 1명)</h3></div>
        ${T([{key: 'requisition_id', label: '채용 건'}, {key: 'status', label: '상태', render: r => `<span class="tag ${r.status === 'Filled' ? 't-ok' : r.status === 'Cancelled' ? 't-mute' : ''}">${E(r.status_ko)}</span>${r.on_hold ? ` <span class="tag t-warn">보류 ${E(r.hold_since)}~</span>` : ''}`},
          {key: 'hold_days', label: '보류(일)', num: 1}, {key: 'n_candidates', label: '후보자', num: 1},
          {key: 'offer', label: '진행 오퍼', render: r => r.offer ? `${E(r.offer.offer_id)} · ${money(r.offer.currency, r.offer.annual_base)} · ${E(ost(r.offer))}` : ''},
          {key: 'expected_start_date', label: '예정 입사일'}, {key: 'filled', label: '충원 직원', render: r => r.filled_employee_id ? emp(r.filled_employee_id, r.filled_name) : ''},
          {key: '_a', label: '', render: r => !ed || !live(r) ? '' : `<div class="acts">${r.status === 'Accepted'
            ? (can('corehr.request') ? `<a class="btn sm primary" href="hire.html?to=${encodeURIComponent(r.requisition_id)}">입사 등록</a>` : '<span class="hint">입사 등록은 인사 담당</span>')
            : `<button class="sm" data-cand="${E(r.requisition_id)}">+ 후보자</button><button class="sm" data-offer="${E(r.requisition_id)}" ${r.offer ? 'disabled' : ''}>+ 오퍼</button><button class="sm ghost" data-st="${E(r.requisition_id)}">상태</button>`}
            <button class="sm ghost" data-hold="${E(r.requisition_id)}">${r.on_hold ? '재개' : '보류'}</button><button class="sm ghost" data-cancel="${E(r.requisition_id)}">취소</button></div>`}], t.requisitions)}</div>

      ${t.details.length || t.bottlenecks.length ? `<div class="grid2"><div class="panel"><div class="sect"><h3>채용 건 상세</h3></div>
        ${T([{key: 'requisition_id', label: '채용 건'}, {key: 'purpose', label: '목적', render: x => `<span class="nw">${E(PUR[x.purpose] || x.purpose || '')}</span>`},
          {key: 'replaced_employee_id', label: '대체 대상', render: x => x.replaced_employee_id ? emp(x.replaced_employee_id, x.replaced_name) : ''},
          {key: 'hiring_manager_id', label: 'Hiring Manager', render: x => x.hiring_manager_id ? emp(x.hiring_manager_id, x.hiring_manager_name) : ''},
          {key: 'requested_date', label: '요청일', render: x => `<span class="nw">${E(x.requested_date || '')}</span>`}, {key: 'recruiting_started_date', label: '채용 시작', render: x => `<span class="nw">${E(x.recruiting_started_date || '')}</span>`}, {key: 'actual_start_date', label: '실제 입사일', render: x => `<span class="nw">${E(x.actual_start_date || '')}</span>`}], t.details, {empty: '상세 기록 없음'})}</div>
        <div class="panel"><div class="sect"><h3>병목 기록</h3></div><div class="hint">기록된 지연 구간입니다 (추정·자동 판정 아님).</div>
        ${T([{key: 'requisition_id', label: '채용 건'}, {key: 'category_ko', label: '구분'}, {key: 'start_date', label: '시작'}, {key: 'end_date', label: '종료', render: x => x.end_date ? E(x.end_date) : '<span class="tag t-warn">진행 중</span>'},
          {key: 'days', label: '일수', num: 1}, {key: 'owner_name', label: '담당', render: x => emp(x.owner_employee_id, x.owner_name)}, {key: 'note', label: '메모'}], t.bottlenecks, {empty: '병목 기록 없음'})}</div></div>` : ''}

      <div class="grid2"><div class="panel"><div class="sect"><h3>채용 퍼널</h3>${ed ? '<div class="acts"><button class="sm" id="agg">집계 입력</button></div>' : ''}</div>
          <div class="hint">후보자 기록 기준(해당 단계에 도달한 인원). 후보자를 개별 기록하지 않을 때는 집계로 입력합니다 — 두 값은 따로 표시합니다.</div>
          ${T([{key: 's', label: '단계', render: r => E(STAGE[r.s])}, {key: 'n', label: '후보자 기록', num: 1}, {key: 'a', label: '집계 입력', num: 1, render: r => t.funnel_agg[r.s] ? `${F(t.funnel_agg[r.s].n)} <span class="muted">(${E(t.funnel_agg[r.s].as_of_date)})</span>` : ''}],
            ['Applied', 'Screen', 'Interview', 'Offer', 'Accepted', 'Joined'].map(s => ({s, n: t.funnel[s]})))}</div>
        <div class="panel"><div class="sect"><h3>면접관</h3>${ed ? '<div class="acts"><button class="sm" id="addPart">+ 면접관</button></div>' : ''}</div>
          <div class="hint">기본 면접관(지정)과 실제 참여자를 구분해 기록합니다. 면접 평가표·일정은 관리하지 않습니다.</div>
          ${T([{key: 'role', label: '구분', render: p => p.role === 'DEFAULT' ? '기본 면접관' : '실제 참여'}, {key: 'stage', label: '단계', render: p => E(({INTERVIEW_1: '1차 면접', INTERVIEW_2: '2차 면접', INTERVIEW_3: '3차 면접', FINAL: '최종 면접'})[p.stage] || p.stage || '')}, {key: 'display_name', label: '이름', render: p => emp(p.employee_id, p.display_name)},
            {key: '_x', label: '', render: p => ed ? `<button class="ghost sm" data-rmpart="${E(p.employee_id)}|${E(p.role)}">제거</button>` : ''}], t.participants, {empty: '지정 없음'})}</div></div>

      <div class="panel"><div class="sect"><h3>후보자</h3><span class="hint">이름·연락처·이력서는 저장하지 않습니다 (채널·일자·단계만)</span></div>
        ${T([{key: 'candidate_id', label: '후보자'}, {key: 'requisition_id', label: '채용 건'}, {key: 'channel', label: '채널'}, {key: 'application_date', label: '지원일'},
          {key: 'current_stage', label: '단계', render: c => E(STAGE[c.current_stage] || c.current_stage)}, {key: 'last_event', label: '최근 기록일'},
          {key: '_a', label: '', render: c => ed && ['Applied', 'Screen', 'Interview', 'Offer'].includes(c.current_stage) && live(reqOf(c.requisition_id)) ? `<button class="ghost sm" data-stage="${E(c.candidate_id)}">단계 변경</button>` : ''}], t.candidates, {empty: '후보자 기록 없음'})}</div>

      <div class="panel"><div class="sect"><h3>오퍼</h3><span class="hint">제시한 조건을 그대로 기록 · 결과 기록 후 수정 불가 (버전 관리 없음)</span></div>
        ${T([{key: 'offer_id', label: '오퍼'}, {key: 'requisition_id', label: '채용 건'}, {key: 'candidate_id', label: '후보자'}, {key: 'offered_date', label: '제시일'},
          {key: 'annual_base', label: '기본연봉', num: 1, render: o => money(o.currency, o.annual_base)}, {key: 'annual_pbb_target', label: '목표 PBB', num: 1, render: o => money(o.currency, o.annual_pbb_target)},
          {key: 'stock_shares', label: 'Stock(주)', num: 1}, {key: 'monthly_allowance', label: '월 수당', num: 1, render: o => money(o.currency, o.monthly_allowance)}, {key: 'signing_bonus', label: '사이닝', num: 1, render: o => money(o.currency, o.signing_bonus)},
          {key: 'vs', label: '예산 대비', num: 1, render: o => o.currency === 'KRW' && t.budget_base_krw ? F(o.annual_base / t.budget_base_krw * 100, 1) + '%' : '—'},
          {key: 'status', label: '결과', render: o => `${o.post_accept_status === 'NO_SHOW' ? '<span class="tag t-warn">수락 후 입사 포기</span>' : E(ost(o))}${o.response_date ? ` <span class="muted">${E(o.response_date)}</span>` : ''}${o.decline_reason_ko ? `<br><span class="muted">${E(o.decline_reason_ko)}${o.decline_detail ? ' — ' + E(o.decline_detail) : ''}</span>` : ''}${o.post_accept_status === 'NO_SHOW' ? `<br><span class="muted">${E(o.post_accept_date || '')} · ${E(o.no_show_reason_ko || '사유 미기록')}</span>` : ''}`},
          {key: '_a', label: '', render: o => ed && o.status === 'OFFERED' ? `<button class="sm" data-resp="${E(o.offer_id)}">결과 기록</button>` : ''}], t.offers, {empty: '오퍼 없음'})}</div>

      <div class="grid2"><div class="panel"><div class="sect"><h3>채용 비용</h3><div class="acts"><a class="btn sm" href="recruit_channels.html">채널 및 비용 관리</a></div></div>
          ${T([{key: 'cost_date', label: '일자'}, {key: 'cost_type', label: '구분', render: c => ({DIRECT: '직접', REFUND: '환불', SHARED: '공통'})[c.cost_type]}, {key: 'channel_name', label: '채널'},
            {key: 'amount', label: '금액', num: 1, render: c => `${c.cost_type === 'REFUND' ? '−' : ''}${money(c.currency, c.amount)}`}, {key: 'description', label: '내용'}, {key: 'status', label: '', render: c => c.status === 'CANCELLED' ? '<span class="tag t-mute">취소</span>' : ''}], t.costs, {empty: '이 TO에 귀속된 비용 없음'})}</div>
        <div class="panel"><div class="sect"><h3>상태 이력</h3></div>
          ${T([{key: 'event_date', label: '일자'}, {key: 'requisition_id', label: '채용 건'}, {key: 'event', label: '구분', render: e => E(EV[e.event])},
            {key: 'chg', label: '변경', render: e => e.event === 'STATUS' || e.event === 'CANCEL' ? `${E(t.status_ko_map[e.from_status] || '')} → ${E(t.status_ko_map[e.to_status] || '')}` : ''},
            {key: 'reason', label: '사유'}, {key: 'changed_by_name', label: '처리자'}], t.events, {empty: '기록 없음 (시드 TO는 상태 이력이 없음)'})}</div></div>`;

    document.getElementById('back').onclick = e => { e.preventDefault(); App.back('recruiting.html'); };
    const post = async (url, body, msg) => { await App.api(url, {method: url.includes('/funnel') ? 'PUT' : 'POST', body}); App.toast(msg); setTimeout(() => location.reload(), 300); };
    const on = (sel, fn) => el.querySelectorAll(sel).forEach(b => b.onclick = () => fn(b));
    const chOpts = t.channels.map(c => [c.name, c.name]);
    on('[data-cand]', b => App.modal({title: `후보자 추가 — ${b.dataset.cand}`, body: `<div class="form">${App.fields([{name: 'channel', label: '채용 채널', type: 'select', required: true, options: chOpts},
      {name: 'application_date', label: '지원일', type: 'date', required: true, value: today}])}</div>`, onOk: m => post(`/api/recruiting/requisitions/${b.dataset.cand}/candidates`, App.read(m.body), '추가했습니다')}));
    on('[data-stage]', b => App.modal({title: `단계 변경 — ${b.dataset.stage}`, footNote: '앞 단계로 되돌릴 수 없음 · 오퍼는 오퍼 등록으로',
      body: `<div class="form">${App.fields([{name: 'stage', label: '단계', type: 'select', required: true, options: [['Screen', '서류 통과'], ['Interview', '면접'], ['Rejected', '불합격'], ['Withdrawn', '지원 철회']]},
        {name: 'date', label: '일자', type: 'date', required: true, value: today}])}</div>`, onOk: m => post(`/api/recruiting/candidates/${b.dataset.stage}/stage`, App.read(m.body), '변경했습니다')}));
    on('[data-offer]', b => { const cands = t.candidates.filter(c => c.requisition_id === b.dataset.offer && ['Applied', 'Screen', 'Interview', 'Offer'].includes(c.current_stage)), r = reqOf(b.dataset.offer), cur = r.work_country === 'KR' ? 'KRW' : 'USD';
      App.modal({title: `오퍼 등록 — ${b.dataset.offer}`, wide: true, footNote: `통화 ${cur} (근무국가 기준) · 예산·평가로 금액을 제안하지 않음`,
        body: cands.length ? `<div class="form">${App.fields([{name: 'candidate_id', label: '후보자', type: 'select', required: true, options: cands.map(c => [c.candidate_id, `${c.candidate_id} · ${c.channel} · ${STAGE[c.current_stage]}`])},
          {name: 'offered_date', label: '제시일', type: 'date', required: true, value: today}, {name: 'annual_base', label: `기본연봉 (${cur})`, type: 'number', min: 1, required: true},
          {name: 'annual_pbb_target', label: '목표 PBB', type: 'number', min: 0}, {name: 'stock_shares', label: 'Stock Option (주)', type: 'number', min: 0}, {name: 'monthly_allowance', label: '월 수당', type: 'number', min: 0},
          {name: 'signing_bonus', label: '사이닝 보너스', type: 'number', min: 0}, {name: 'note', label: '비고', full: true}])}<input type="hidden" name="currency" value="${cur}"></div>` : '<div class="warnbox">오퍼 가능한 후보자가 없습니다. 먼저 후보자를 추가하세요.</div>',
        onOk: cands.length ? m => post(`/api/recruiting/requisitions/${b.dataset.offer}/offers`, App.read(m.body), '오퍼를 등록했습니다') : null}); });
    on('[data-resp]', b => { const o = t.offers.find(x => x.offer_id === b.dataset.resp);
      const m = App.modal({title: `오퍼 결과 — ${o.offer_id}`, footNote: '기록 후 수정 불가 · 수락 시 채용 건이 "오퍼 수락"이 되고 입사 등록이 가능해집니다',
        body: `<div class="form">${App.fields([{name: 'status', label: '결과', type: 'select', required: true, options: [['ACCEPTED', '수락'], ['DECLINED', '후보자 거절'], ['WITHDRAWN', '회사 철회']]},
          {name: 'response_date', label: '응답일', type: 'date', required: true, value: today}, {name: 'expected_start_date', label: '예정 입사일 (수락 시)', type: 'date', value: reqOf(o.requisition_id).target_start_date},
          {name: 'decline_reason', label: '거절 사유 (거절 시 필수)', type: 'select', options: t.decline_reasons.map(r => [r.code, r.name_ko])}, {name: 'decline_detail', label: '상세', full: true}])}</div>`,
        onOk: m => post(`/api/recruiting/offers/${o.offer_id}/response`, App.read(m.body), '기록했습니다')}); return m; });
    on('[data-st]', b => App.modal({title: `상태 변경 — ${b.dataset.st}`, footNote: '오퍼 수락·충원은 오퍼 결과·입사 승인으로만 바뀝니다',
      body: `<div class="form">${App.fields([{name: 'to', label: '상태', type: 'select', required: true, options: [['Sourcing', '오픈'], ['Interview', '진행 중 (면접)'], ['Offer', '오퍼']]},
        {name: 'date', label: '일자', type: 'date', required: true, value: today}, {name: 'reason', label: '사유', full: true}])}</div>`,
      onOk: m => post(`/api/recruiting/requisitions/${b.dataset.st}/status`, {action: 'STATUS', ...App.read(m.body)}, '변경했습니다')}));
    on('[data-hold]', b => { const r = reqOf(b.dataset.hold), resume = r.on_hold;
      App.modal({title: `${resume ? '재개' : '보류'} — ${r.requisition_id}`, footNote: '보류 기간은 병목 분석에 쓰입니다', body: `<div class="form">${App.fields([{name: 'date', label: resume ? '재개일' : '보류일', type: 'date', required: true, value: today},
        {name: 'reason', label: '사유', type: 'textarea', required: !resume, full: true}])}</div>`, onOk: m => post(`/api/recruiting/requisitions/${r.requisition_id}/status`, {action: resume ? 'RESUME' : 'HOLD', ...App.read(m.body)}, resume ? '재개했습니다' : '보류했습니다')}); });
    on('[data-cancel]', b => App.modal({title: `채용 건 취소 — ${b.dataset.cancel}`, okLabel: '취소 처리', footNote: '되돌릴 수 없음 · 필요하면 새 TO 요청',
      body: `<div class="warnbox">이 채용 건(1명)을 취소합니다. 같은 TO의 다른 건은 유지됩니다.</div><div class="form">${App.fields([{name: 'date', label: '취소일', type: 'date', required: true, value: today}, {name: 'reason', label: '취소 사유', type: 'textarea', required: true, full: true}])}</div>`,
      onOk: m => post(`/api/recruiting/requisitions/${b.dataset.cancel}/status`, {action: 'CANCEL', ...App.read(m.body)}, '취소했습니다')}));
    on('#agg', () => App.modal({title: '퍼널 집계 입력', footNote: '후보자를 개별 기록하지 않을 때 사용 · 비우면 삭제', body: `<div class="form">${App.fields([
      ...['Applied', 'Screen', 'Interview', 'Offer'].map(s => ({name: s, label: STAGE[s], type: 'number', min: 0, value: t.funnel_agg[s] ? t.funnel_agg[s].n : ''})), {name: 'as_of_date', label: '기준일', type: 'date', required: true, value: today}])}</div>`,
      onOk: m => post(`/api/recruiting/tos/${encodeURIComponent(gid)}/funnel`, App.read(m.body), '저장했습니다')}));
    on('#addPart', () => App.modal({title: '면접관 추가', body: `<div class="form">${App.fields([{name: 'employee_id', label: '직원', type: 'employee', required: true},
      {name: 'role', label: '구분', type: 'select', required: true, blank: false, options: [['DEFAULT', '기본 면접관 (지정)'], ['ACTUAL', '실제 참여']]}])}</div>`,
      onOk: m => post(`/api/recruiting/tos/${encodeURIComponent(gid)}/participants`, App.read(m.body), '추가했습니다')}));
    on('[data-rmpart]', b => { const [e, role] = b.dataset.rmpart.split('|'); post(`/api/recruiting/tos/${encodeURIComponent(gid)}/participants`, {employee_id: e, role, remove: true}, '제거했습니다').catch(x => App.toast(x.message, true)); });
  }});
})();
