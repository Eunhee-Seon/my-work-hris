/* 채용 채널 및 비용: 채널, 계약 조건(수수료 기준·보증기간), 비용 기록(직접/공통/환불). 회계·결제 아님 — 기록과 분석용. */
App.page({title: '채용 채널 및 비용', crumb: [['recruiting.html', '채용 관리'], '채널 및 비용'], desc: '비용은 수정하지 않고 취소 후 재입력합니다. 공통 비용은 채용 분석에서 입사자 수 비례로 배분해 보여줍니다(저장하지 않음)',
  render: async (el, {today}) => {
    const [v, rf] = await Promise.all([App.api('/api/recruiting/channels'), App.api('/api/recruiting/refunds')]), E = App.esc, F = App.fmt, T = App.table, ed = v.can_edit;
    const RCLS = {UNDER_REVIEW: 't-warn', REPLACEMENT_PENDING: 't-warn', REFUNDED: 't-ok', PARTIAL_REFUNDED: 't-ok', REPLACED: 't-ok', EXCLUDED_BY_CONTRACT: 't-mute', OUTSIDE_GUARANTEE: 't-mute', NO_REFUND: 't-mute'};
    const open = f => ['UNDER_REVIEW', 'REPLACEMENT_PENDING'].includes(f.status);
    const fee = k => k.fee_basis === 'PCT_OF_BASE' ? `기본연봉의 ${F(k.fee_value, 1)}%` : k.fee_value !== null ? `${E(k.currency || '')} ${F(k.fee_value)}` : '—';
    el.innerHTML = `<div class="panel"><div class="sect"><h3>채용 채널</h3>${ed ? '<div class="acts"><button class="sm" id="addCh">+ 채널</button><button class="sm" id="addK">+ 계약</button></div>' : ''}</div>
        ${T([{key: 'name', label: '채널'}, {key: 'type_ko', label: '유형'}, {key: 'applicants', label: '지원(누적)', num: 1}, {key: 'hires', label: '입사(누적)', num: 1},
          {key: 'contracts', label: '계약', render: c => c.contracts.map(k => `${k.active ? '<span class="tag t-ok">유효</span>' : '<span class="tag t-mute">종료</span>'} ${E(k.vendor)} · ${k.fee_basis === 'PCT_OF_BASE' ? fee(k) : `${E(k.fee_basis_ko)} ${fee(k)}`}${k.guarantee_months ? ` · 보증 ${k.guarantee_months}개월` : k.guarantee_days ? ` · 보증 ${k.guarantee_days}일` : ''}${k.remedy_ko ? ` · ${E(k.remedy_ko)}` : ''}${(k.bands || []).length ? ` <span class="muted">[${k.bands.map(b => `${b.from_month_inclusive}~${b.to_month_exclusive}개월 미만 ${F(b.refund_pct)}%`).join(', ')}]</span>` : ''}${k.notice_days ? ` <span class="muted">· 통보 ${k.notice_days}일 내</span>` : ''} <span class="muted">(${E(k.start_date)}~${E(k.end_date || '')})</span>${k.doc_link ? ` <a href="${E(k.doc_link)}" target="_blank" rel="noopener">계약서(가상)</a>` : ''}`).join('<br>') || '<span class="blank">계약 없음</span>'}], v.channels)}
        <div class="hint">지원·입사 수는 후보자 기록(과거 시드 포함) 기준입니다.</div></div>
      <div class="panel"><div class="sect"><h3>채용 비용</h3>${ed ? '<div class="acts"><button class="sm primary" id="addCost">+ 비용 기록</button></div>' : ''}</div>
        ${(() => { const ys = [...new Set(v.by_category.map(b => b.year))].sort().reverse().slice(0, 3), cats = [...new Set(v.by_category.map(b => b.category))];
          return ys.length ? `<h4 style="margin:4px 0 6px">분류별 합계 (KRW 환산, 취소 제외)</h4>` + T([{key: 'c', label: '분류'}, ...ys.map(y => ({key: y, label: y, num: 1, render: r => r[y] ? F(r[y].krw) + ` <span class="muted">(${r[y].n})</span>` : ''}))],
            cats.map(c => Object.assign({c}, ...ys.map(y => ({[y]: v.by_category.find(b => b.year === y && b.category === c)})))).filter(r => ys.some(y => r[y])))
            + '<div class="hint">분류가 없던 기존 기록은 채널 유형·계약으로 추정해 집계합니다(목록에 \'추정\' 표시, DB에는 쓰지 않음). 환급은 차감.</div>' : ''; })()}
        ${T([{key: 'cost_date', label: '발생일'}, {key: 'type_ko', label: '구분'}, {key: 'category_ko', label: '분류', render: c => `${E(c.category_ko)}${c.category_inferred ? ' <span class="tag t-mute">추정</span>' : ''}`}, {key: 'channel_name', label: '채널'},
          {key: 'requisition_id', label: '귀속 TO', render: c => c.requisition_id ? `<a href="to.html?id=${encodeURIComponent(c.requisition_id)}">${E(c.requisition_id)}</a>` : '<span class="muted">공통</span>'},
          {key: 'amount', label: '금액', num: 1, render: c => `${c.cost_type === 'REFUND' ? '−' : ''}${E(c.currency)} ${F(c.amount)}`}, {key: 'amount_krw', label: 'KRW 환산', num: 1, render: c => c.amount_krw === null ? '—' : (c.cost_type === 'REFUND' ? '−' : '') + F(c.amount_krw)},
          {key: 'description', label: '내용', render: c => `${E(c.description)}${c.event_name ? `<br><span class="muted">행사: ${E(c.event_name)}</span>` : ''}${c.referrer_name ? `<br><span class="muted">추천인 ${E(c.referrer_name)}${c.hire_name ? ` → 입사 ${E(c.hire_name)}` : ''}</span>` : ''}${c.period_start ? `<br><span class="muted">기간 ${E(c.period_start)} ~ ${E(c.period_end || '')}</span>` : ''}`},
          {key: 'created_by_name', label: '기록자'},
          {key: 'status', label: '상태', render: c => c.status === 'CANCELLED' ? `<span class="tag t-mute">취소</span> <span class="muted">${E(c.cancel_reason)}</span>` : (ed ? `<button class="ghost sm" data-cancel="${E(c.cost_id)}">기록 취소</button>` : '')}], v.costs, {empty: '기록된 비용 없음'})}
        <div class="hint">직접 비용·환불은 TO에 귀속, 공통 비용(구독료·채용 행사 등)은 귀속하지 않습니다. KRW 환산은 시드 고정 가정 환율. 회계 금액이 아닙니다.</div></div>
      <div class="panel" id="refunds"><div class="sect"><h3>헤드헌팅 조기퇴사 환급</h3><span class="hint">검토 대기 ${rf.rows.filter(open).length}건</span></div>
        ${T([{key: 'display_name', label: '직원', render: f => `<span class="nw"><a href="employee.html?id=${encodeURIComponent(f.employee_id)}&tab=hiring">${E(f.display_name)}</a> <span class="muted">${E(f.employee_id)}</span></span>`},
          {key: 'vendor', label: '업체 · 계약 버전', render: f => `<span class="nw">${E(f.vendor)}</span><br><span class="muted nw">${E(f.contract_id)} · ${E(f.remedy_ko)} · 보증 ${f.guarantee_months}개월</span>`},
          {key: 'exit_date', label: '입사 → 퇴사', render: f => `<span class="nw">${E(f.hire_date)} → ${E(f.exit_date)}</span><br><span class="muted nw">보증 종료 ${E(f.guarantee_end_exclusive)} (미포함)</span>`},
          {key: 'fee_krw', label: '수수료', num: 1, render: f => F(f.fee_krw)},
          {key: 'estimated_refund_krw', label: '예상 환급 (검토용)', num: 1, render: f => f.estimated_refund_krw === null ? '' : `${F(f.estimated_refund_krw)}${f.nominal_rate_pct !== null ? `<br><span class="muted">명목 ${F(f.nominal_rate_pct)}%</span>` : ''}`},
          {key: 'confirmed_refund_krw', label: '확정 환급', num: 1, render: f => f.confirmed_refund_krw !== null ? F(f.confirmed_refund_krw) : open(f) ? '<span class="blank">미확정</span>' : '<span class="muted">해당 없음</span>'},
          {key: 'net_cost_krw', label: '순비용', num: 1, render: f => `<b>${F(f.net_cost_krw)}</b>`},
          {key: 'status', label: '판정', render: f => `<span class="tag ${RCLS[f.status] || ''}">${E(f.status_ko)}</span>${f.notice_deadline && open(f) ? `<br><span class="muted">통보 기한 ${E(f.notice_deadline)}</span>` : ''}${rf.can_edit && open(f) ? `<div style="margin-top:6px"><button class="sm primary" data-confirm="${E(f.refund_case_id)}">HR 확정</button></div>` : ''}`}],
          [...rf.rows].sort((x, y) => open(y) - open(x)), {empty: '환급 검토 대상 없음'})}
        <div class="hint">${E(rf.note)} 업체 연락처·계약서 링크는 모두 가상이며 외부로 발송하지 않습니다.</div></div>`;
    const go = async (url, body, msg) => { await App.api(url, {method: 'POST', body}); App.toast(msg); setTimeout(() => location.reload(), 300); };
    const on = (id, fn) => { const b = document.getElementById(id); if (b) b.onclick = fn; };
    const chOpts = v.channels.filter(c => c.active).map(c => [c.channel_id, c.name]);
    on('addCh', () => App.modal({title: '채용 채널 추가', body: `<div class="form">${App.fields([{name: 'name', label: '채널 이름', required: true},
      {name: 'channel_type', label: '유형', type: 'select', required: true, options: Object.entries(v.channel_types)}, {name: 'note', label: '비고', full: true}])}</div>`,
      onOk: m => go('/api/recruiting/channels', App.read(m.body), '추가했습니다')}));
    on('addK', () => App.modal({title: '채널 계약 추가', wide: true, body: `<div class="form">${App.fields([{name: 'channel_id', label: '채널', type: 'select', required: true, options: chOpts},
      {name: 'vendor', label: '업체', required: true}, {name: 'fee_basis', label: '수수료 기준', type: 'select', required: true, options: Object.entries(v.fee_basis)},
      {name: 'fee_value', label: '수수료 값', type: 'number', min: 0, hint: '% 기준이면 0~100, 고정액·구독이면 금액'}, {name: 'currency', label: '통화 (고정액·구독)', type: 'select', options: ['KRW', 'USD']},
      {name: 'start_date', label: '계약 시작일', type: 'date', required: true}, {name: 'end_date', label: '계약 종료일', type: 'date'}, {name: 'guarantee_days', label: '보증 기간 (일)', type: 'number', min: 0},
      {name: 'doc_link', label: '계약서 링크', full: true}, {name: 'note', label: '비고', full: true}])}</div>`,
      onOk: m => go('/api/recruiting/contracts', App.read(m.body), '추가했습니다')}));
    on('addCost', () => App.modal({title: '채용 비용 기록', wide: true, footNote: '저장 후 수정 불가 (취소 후 재입력) · 감사 기록', body: `<div class="form">${App.fields([
      {name: 'cost_category', label: '분류', type: 'select', required: true, options: Object.entries(v.cost_categories), hint: '예: 헤드헌팅사 수수료, 채용 플랫폼·비즈니스 SNS 이용료, 공고 광고, 채용 행사, 사내추천 보상'},
      {name: 'cost_type', label: '구분', type: 'select', required: true, options: Object.entries(v.cost_types), hint: '특정 TO 채용에 든 비용 = 직접, 여러 채용 공통(구독·행사 등) = 공통'}, {name: 'cost_date', label: '발생일', type: 'date', required: true, value: today},
      {name: 'channel_id', label: '채널', type: 'select', options: chOpts, blank: '채널 없음'}, {name: 'requisition_id', label: '귀속 TO (직접·환불)', type: 'select', options: v.requisitions, blank: '귀속 없음 (공통)'},
      {name: 'amount', label: '금액', type: 'number', min: 1, required: true}, {name: 'currency', label: '통화', type: 'select', required: true, blank: false, options: ['KRW', 'USD']},
      {name: 'event_name', label: '행사·캠페인명 (행사일 때)'}, {name: 'referrer_employee_id', label: '추천인 (사내추천 보상)', type: 'employee'}, {name: 'employee_id', label: '입사자 (해당 시)', type: 'employee'},
      {name: 'period_start', label: '이용·행사 기간 시작', type: 'date'}, {name: 'period_end', label: '이용·행사 기간 종료', type: 'date'},
      {name: 'description', label: '내용', required: true, full: true}])}</div>`,
      onOk: m => { const b = App.read(m.body); if (b.cost_category === 'REFUND') delete b.cost_category; return go('/api/recruiting/costs', b, '기록했습니다'); }}));
    el.querySelectorAll('[data-confirm]').forEach(b => b.onclick = () => { const f = rf.rows.find(x => x.refund_case_id === b.dataset.confirm);
      App.modal({title: `환급 확정 — ${f.display_name} (${f.refund_case_id})`, okLabel: '확정', footNote: '확정 후 수정 불가 · 확정 환급액만 순비용에서 차감 · 감사 기록',
        body: `<div class="note">수수료 ${F(f.fee_krw)} · 예상 환급 ${f.estimated_refund_krw === null ? '—' : F(f.estimated_refund_krw)} (자동 계산, 검토용)${f.note ? `<br>${E(f.note)}` : ''}</div><div class="form">${App.fields([
          {name: 'status', label: '확정 결과', type: 'select', required: true, options: [['REFUNDED', '환급 (금액 입력)'], ['REPLACED', '대체 채용 완료'], ['EXCLUDED_BY_CONTRACT', '계약상 제외'], ['NO_REFUND', '환급 없음']]},
          {name: 'confirmed_refund_krw', label: '확정 환급액 (KRW, 환급 시)', type: 'number', min: 1, value: f.estimated_refund_krw || ''}, {name: 'confirmed_date', label: '확정일', type: 'date', required: true, value: today},
          {name: 'note', label: '확정 근거', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: m => go(`/api/recruiting/refunds/${encodeURIComponent(f.refund_case_id)}/confirm`, App.read(m.body), '확정했습니다')}); });
    if (location.hash === '#refunds') document.getElementById('refunds').scrollIntoView();
    el.querySelectorAll('[data-cancel]').forEach(b => b.onclick = () => App.modal({title: '비용 취소', okLabel: '취소 처리', body: `<div class="form">${App.fields([{name: 'reason', label: '취소 사유', type: 'textarea', required: true, full: true}])}</div>`,
      onOk: m => go(`/api/recruiting/costs/${b.dataset.cancel}/cancel`, App.read(m.body), '취소했습니다')}));
  }});
