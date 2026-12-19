/* 인사기록카드 (Employee 360) — 9 tabs. Record data = save directly (audited). HR events & pay changes = request -> approval.
   Every link opens the exact record (review.html?id=, compchange.html?id=, org.html?focus=, employee.html?id=). */
(() => {
  const id = App.qs.get('id');
  App.page({title: '인사기록카드', crumb: [['employees.html', '임직원 관리'], '인사기록카드'], render: async (el, {me, today}) => {
    const asOf = App.qs.get('as_of') || today;
    const [d, lk, fx] = await Promise.all([App.api(`/api/employees/${encodeURIComponent(id)}?as_of=${encodeURIComponent(asOf)}`), App.api('/api/lookups'), App.api('/api/fx/reference').catch(() => null)]);
    const b = d.basic, E = App.esc, T = App.table, F = App.fmt, has = a => me.actions.includes(a), sm = d.summary || {};
    const active = b.status === 'ACTIVE' || b.status === 'ON_LEAVE';
    const self = me.employee_id === id;
    document.querySelector('.phead').style.display = 'none';
    document.title = `${b.display_name} · 인사기록카드`;
    const empLink = (eid, name) => eid ? `<a href="employee.html?id=${encodeURIComponent(eid)}">${E(name || eid)}</a>` : '—';
    const orgLink = (oid, name) => oid ? `<a href="org.html?focus=${encodeURIComponent(oid)}${asOf !== today ? '&as_of=' + asOf : ''}">${E(name || oid)}</a>` : '—';
    const revLink = (rid, label) => rid ? `<a href="review.html?id=${encodeURIComponent(rid)}">${E(label)}</a>` : E(label);
    const compLink = (cid, label) => cid ? `<a href="compchange.html?id=${encodeURIComponent(cid)}">${label}</a>` : label;
    // "≈ ₩" = display-only reference rate (live ECB, else system rate); pay/budget math never uses it.
    const usdK = fx && fx.rates && fx.rates.USD, won = v => App.wonText(v * usdK);
    const krw = (ccy, v) => usdK && ccy === 'USD' && v ? `<small class="krw">≈ ${won(v)}</small>` : '';
    const fxNote = () => usdK ? `<div class="hint">≈ ₩ 원화 환산 (과거 금액도 현재 환율 적용): USD 1 = ${F(usdK, 2)}원 · ${E(fx.source)}${fx.as_of ? ' ' + E(fx.as_of) : ''}${fx.note ? ' · ' + E(fx.note) : ''} · 참고용 (지급·예산 계산에는 쓰지 않음)</div>` : '';
    const money = (ccy, v) => v === null || v === undefined || v === false ? '<span class="blank">—</span>' : ccy === 'KRW' ? App.won(v) : `${E(ccy || '')} ${F(v)}${krw(ccy, v)}`;
    const pctS = p => p === null || p === undefined ? '<span class="blank">산출 불가</span>' : `${p > 0 ? '+' : ''}${F(p, 1)}%`;
    const pos = b.positions.length ? b.positions.map(p => E(p.role)).join(', ') : '';
    const rl = b.reporting_line;
    const rlt = rl.status === 'KNOWN' ? empLink(rl.manager_id, rl.manager_name) : rl.status === 'UNKNOWN' ? '<span class="blank">조직장 미확인 기간</span>' : rl.status === 'TOP' ? '최상위 조직장' : '<span class="blank">—</span>';
    const ld = b.org_leader;
    const tenure = b.tenure_months !== undefined && b.tenure_months !== null ? `${Math.floor(b.tenure_months / 12)}년 ${b.tenure_months % 12}개월` : '';
    const acts = [
      has('corehr.request') && active && '<button data-act="transfer">인사발령</button>',
      has('comp.request') && active && d.compensation && '<button data-act="comp">보상 변경</button>',
      has('corehr.request') && active && '<button data-act="leave">휴직 등록</button>',
      (has('cert.issue') || (self && has('cert.request'))) && '<button data-act="cert">증명서 발급</button>',
      has('corehr.request') && active && '<button class="danger" data-act="exit">퇴사 처리</button>',
    ].filter(Boolean).join('');
    // pay (base, raise, PBB, stock) is shown only inside the 보상 tab — not in the header everyone with the card open sees first
    const key = [
      'last_grade' in sm && `<span>최근 확정 평가 <b>${sm.last_grade ? revLink(sm.last_grade.review_id, `${sm.last_grade.year} ${sm.last_grade.final_grade}`) : '<span class="blank">없음</span>'}</b></span>`,
    ].filter(Boolean).join('');

    const TABS = [['basic', '기본정보', true], ['edu', '학력·경력', 'education' in d], ['history', '인사이력', 'assignments' in d || 'leave' in d],
      ['perf', '평가·성과', 'performance' in d || 'evidence' in d], ['comp', '보상', 'compensation' in d || 'bonus' in d || 'stock' in d],
      ['learn', '교육·자격', 'training' in d], ['other', '기타 인사기록', 'awards' in d || 'discipline' in d], ['hiring', '채용 이력', 'recruiting' in d],
      ['restricted', '제한정보', 'restricted' in d]].filter(t => t[2]);
    el.innerHTML = `${asOf !== today ? `<div class="pastbanner">기준일 ${E(asOf)} 시점의 인사기록입니다. <a href="employee.html?id=${E(id)}">오늘 기준으로 보기</a></div>` : ''}
      <div class="card-head"><div class="avatar" aria-hidden="true">${E(App.initials(b.display_name))}</div><div class="grow">
        <h1>${E(b.display_name)}<span class="en">${E(b.name_en || '')}</span> ${App.statusTag(b.status)}</h1>
        <div class="facts"><span>사번 <b>${E(b.employee_id)}</b></span><span>소속 <b>${orgLink(b.org_id, b.org_name)}</b></span><span>직무 <b>${E(b.job_title || '—')}</b></span>${pos ? `<span>직책 <b>${pos}</b></span>` : ''}
          <span>입사 <b>${E(b.hire_date || '—')}</b>${tenure ? ` <small class="muted">(${tenure})</small>` : ''}</span><span>근무지 <b>${E(b.office || '—')}</b></span>
          <span>조직장 <b>${ld ? (ld.employee_id === id ? '본인' : empLink(ld.employee_id, ld.display_name)) : '<span class="blank">미확인</span>'}</b></span><span>보고 대상 <b>${rlt}</b></span></div>
        ${key ? `<div class="facts keyfacts">${key}</div>` : ''}</div>
        <div class="acts">${acts}</div></div>
      <div class="panel"><div class="tabs" role="tablist">${TABS.map(t => `<button role="tab" data-t="${t[0]}">${t[1]}</button>`).join('')}</div><div id="tab"></div></div>`;

    // ------------------------------------------------------------ helpers
    const reload = tab => { const u = new URLSearchParams(location.search); u.set('tab', tab); u.delete('act'); location.search = u; };
    const sect = (title, btn = '') => `<div class="sect"><h3>${title}</h3><div class="acts">${btn}</div></div>`;
    const fold = (title, body, open = false, n = null) => `<details class="fold" ${open ? 'open' : ''}><summary>${title}${n !== null ? ` <span class="muted">(${n})</span>` : ''}</summary>${body}</details>`;
    const editCol = (kind, k) => ({key: '_e', label: '', render: r => `<button class="ghost sm" data-edit="${kind}" data-id="${E(r[k])}">수정</button><button class="ghost sm" data-del="${kind}" data-id="${E(r[k])}">삭제</button>`});
    const canEdit = has('employee.edit') && !self;
    const SPEC = {
      education: [{name: 'degree', label: '학위', type: 'select', options: lk.degrees.map(x => [x, App.L('degree', x)]), required: true},
        {name: 'school_code', label: '학교 (가상 코드)', required: true, placeholder: 'SYN-UNI-A'}, {name: 'major', label: '전공', required: true},
        {name: 'lab_name', label: '연구실', placeholder: '없으면 비움'}, {name: 'start_date', label: '입학일', type: 'date', required: true}, {name: 'end_date', label: '졸업일', type: 'date', required: true}],
      career: [{name: 'company_code', label: '회사 (가상 코드)', required: true, placeholder: 'SYN-EMP-A'}, {name: 'job_family', label: '직군', required: true},
        {name: 'start_date', label: '시작일', type: 'date', required: true}, {name: 'end_date', label: '종료일', type: 'date', required: true}],
      training: [{name: 'course', label: '과정명', required: true, full: true}, {name: 'completed_date', label: '이수(예정)일', type: 'date', required: true},
        {name: 'hours', label: '시간', type: 'number', min: 0, required: true}, {name: 'status', label: '상태', type: 'select', required: true, options: [['COMPLETED', '이수'], ['ENROLLED', '수강 중'], ['DROPPED', '중도 포기']]}],
      certification: [{name: 'name', label: '자격명', required: true, full: true}, {name: 'issued_date', label: '취득일', type: 'date', required: true}, {name: 'expiry_date', label: '만료일', type: 'date', hint: '없으면 비움'}],
    };
    const LIST = {education: ['education', 'education_id'], career: ['career', 'career_id'], training: ['training', 'training_id'], certification: ['certifications', 'certification_id']};
    const KNAME = {education: '학력', career: '이전 경력', training: '교육', certification: '자격'};
    function recordModal(kind, rec, tab) {
      App.modal({title: `${KNAME[kind]} ${rec ? '수정' : '추가'}`, body: `<div class="form">${App.fields(SPEC[kind], rec || {})}</div>`, footNote: '저장 즉시 반영 · 변경 전/후는 감사 로그에 기록',
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/records/${kind}${rec ? '/' + encodeURIComponent(rec[LIST[kind][1]]) : ''}`, {method: rec ? 'PUT' : 'POST', body: App.read(m.body)});
          App.toast('저장했습니다'); setTimeout(() => reload(tab), 300); }});
    }
    function wireRecords(tab) {
      document.querySelectorAll('[data-add]').forEach(x => x.onclick = () => recordModal(x.dataset.add, null, tab));
      document.querySelectorAll('[data-edit]').forEach(x => x.onclick = () => { const [l, k] = LIST[x.dataset.edit]; recordModal(x.dataset.edit, d[l].find(r => r[k] === x.dataset.id), tab); });
      document.querySelectorAll('[data-del]').forEach(x => x.onclick = () => App.modal({title: `${KNAME[x.dataset.del]} 삭제`, okLabel: '삭제',
        body: `<div class="warnbox">잘못 입력한 기록을 지웁니다. 삭제 전 내용은 감사 로그에 남습니다.</div><div class="form">${App.fields([{name: 'reason', label: '삭제 사유', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/records/${x.dataset.del}/${encodeURIComponent(x.dataset.id)}/delete`, {method: 'POST', body: App.read(m.body)}); App.toast('삭제했습니다'); setTimeout(() => reload(tab), 300); }}));
    }
    const addBtn = kind => canEdit ? `<button class="sm" data-add="${kind}">+ 추가</button>` : '';
    const withEdit = (cols, kind, k) => canEdit ? [...cols, editCol(kind, k)] : cols;
    const cur = v => v ? E(v) : '<span class="tag t-ok">현재</span>';

    // ------------------------------------------------------------ exit section (inside 인사이력)
    const CATS = d.exits ? await App.api('/api/exit-reasons') : [];
    const IVS = {PLANNED: '예정', CONDUCTED: '실시', NOT_CONDUCTED: '미실시', DECLINED: '직원 거부'};
    const RR = {RETAINED: '잔류', DECLINED: '거절', WITHDRAWN: '회사 철회', NA: '해당 없음'};
    const rc = c => (CATS.find(k => k.code === c) || {}).name_ko || c;
    const exitsHtml = () => (d.exits || []).map(x => { const iv = x.interview, full = x.interview_access === 'FULL';
      return `${sect(`퇴사 ${E(x.exit_date)} · ${E(App.L('exit', x.exit_type))}`)}
      <div class="grid2"><dl class="kv"><dt>퇴사 의사 전달일</dt><dd>${E(x.notice_date) || '<span class="blank">미기록</span>'}</dd><dt>최종 근무일</dt><dd>${E(x.last_working_day) || '<span class="blank">미기록</span>'}</dd>
        <dt>퇴사 효력일</dt><dd>${E(x.exit_date)}</dd><dt>공식 퇴사 사유</dt><dd>${E(App.L('exitReason', x.exit_reason))}</dd><dt>재직기간</dt><dd>${E(x.hire_date)} ~ ${E(x.last_working_day || x.exit_date)} · ${Math.floor(x.tenure_months / 12)}년 ${x.tenure_months % 12}개월</dd></dl>
      <dl class="kv"><dt>입사 당시 조직</dt><dd>${x.org_at_hire ? E(x.org_at_hire.org_name) + ' · ' + E(x.org_at_hire.job_title) : '—'}</dd><dt>퇴사 시 조직</dt><dd>${x.org_at_exit ? E(x.org_at_exit.org_name) + ' · ' + E(x.org_at_exit.job_title) : '—'}</dd>
        <dt>인사발령</dt><dd>${x.transfers}회</dd>
        ${x.hiring ? `<dt>채용경로</dt><dd>${x.hiring.requisition_id ? `<a href="to.html?id=${encodeURIComponent(x.hiring.requisition_id)}">TO ${E(x.hiring.requisition_id)}</a> · ${E((x.hiring.cost && x.hiring.cost.vendor) || x.hiring.channel || '경로 미기록')}` : '<span class="blank">TO 연계 없음</span>'}</dd>` : ''}
        ${x.comp_at_hire ? `<dt>입사 시 처우</dt><dd>${compLink(x.comp_at_hire.comp_id, money(x.comp_at_hire.currency, x.comp_at_hire.annual_base))}</dd><dt>퇴사 시 처우</dt><dd>${compLink(x.comp_at_exit.comp_id, money(x.comp_at_exit.currency, x.comp_at_exit.annual_base))}</dd>` : ''}</dl></div>
      ${x.hiring && x.hiring.cost && x.hiring.cost.contract ? sect('채용 수수료 · 조기퇴사 환급') + costHtml(x.hiring.cost) : ''}
      ${x.stock ? `<div class="warnbox">${E(x.settlement_note)}</div>${x.stock.length ? T([{key: 'grant_date', label: '부여일'}, {key: 'shares_granted', label: '부여', num: 1}, {key: 'vested_at_exit', label: '퇴사일 베스팅', num: 1}, {key: 'unvested_at_exit', label: '미베스팅', num: 1}, {key: 'exercised', label: '행사', num: 1}], x.stock) : ''}` : ''}
      ${x.reviews && x.reviews.length ? `<div class="hint" style="margin-top:6px">평가: ${x.reviews.map(r => revLink(r.review_id, `${r.year} ${r.final_grade || App.L('status', r.status)}`)).join(' · ')}</div>` : ''}
      ${sect('퇴사면담', full ? `<button class="sm" data-iv="${E(x.spell_id)}">${iv ? '면담 기록 수정' : '+ 면담 기록'}</button>` : '')}
      ${!iv ? '<div class="empty">면담 기록 없음 — 사유는 "미확인"으로 집계됩니다</div>' : !full ? `<dl class="kv"><dt>면담 상태</dt><dd>${E(IVS[iv.status])}</dd><dt>면담일</dt><dd>${E(iv.interview_date || '')}</dd><dt>주요 사유 분류</dt><dd>${E(rc(iv.primary_reason) || '미확인')}</dd></dl><div class="hint">면담 원문은 HR 관리자만 열람할 수 있습니다.</div>`
        : `<div class="grid2"><dl class="kv"><dt>면담 상태</dt><dd>${E(IVS[iv.status])}</dd><dt>면담일</dt><dd>${E(iv.interview_date || '—')}</dd><dt>면담 담당</dt><dd>${E(iv.interviewer_id || '—')}</dd>
          <dt>주요 사유</dt><dd>${E(rc(iv.primary_reason) || '미확인')}</dd><dt>보조 사유</dt><dd>${iv.secondary_reasons.map(c => E(rc(c))).join(', ') || '—'}</dd>
          <dt>리텐션</dt><dd>${iv.retention_attempted === 1 ? `시도 · ${E(iv.retention_offer || '')} → ${E(RR[iv.retention_result] || '결과 미기록')}` : iv.retention_attempted === 0 ? '시도 안 함' : '미기록'}</dd>
          <dt>유지 희망 인재</dt><dd>${iv.regrettable === 1 ? '예' : iv.regrettable === 0 ? '아니오' : '미판단'}${iv.regrettable_basis ? ` — ${E(iv.regrettable_basis)}` : ''}</dd>
          <dt>재채용 검토</dt><dd>${E({YES: '가능', NO: '불가', REVIEW: '검토 필요'}[iv.rehire_eligible] || '미판단')}${iv.rehire_basis ? ` — ${E(iv.rehire_basis)}` : ''}</dd></dl>
          <dl class="kv"><dt>직원이 밝힌 사유</dt><dd>${E(iv.stated_reason) || '<span class="blank">—</span>'}</dd><dt>면담 상세</dt><dd style="white-space:pre-wrap">${E(iv.detail_notes) || '<span class="blank">—</span>'}</dd>
          <dt>개선 의견</dt><dd style="white-space:pre-wrap">${E(iv.improvement_feedback) || '<span class="blank">—</span>'}</dd><dt>HR 검토 의견</dt><dd style="white-space:pre-wrap">${E(iv.hr_review_note) || '<span class="blank">—</span>'}</dd></dl></div>
          <div class="hint" style="margin-top:12px">면담 원문은 HR 관리자만 열람 · 열람과 수정이 감사 로그에 기록됩니다. 최종 수정 ${E((iv.updated_at || '').slice(0, 16).replace('T', ' '))}</div>`}`; }).join('<hr class="sep">')
      + (has('settings.edit') && d.exits ? '<div style="margin-top:12px"><button class="sm ghost" id="addReason">퇴사 세부 사유 관리</button></div>' : '');
    function interviewModal(x) {
      const iv = x.interview || {status: 'CONDUCTED', secondary_reasons: []};
      const catOpts = CATS.filter(c => c.active).map(c => [c.code, c.parent_code ? `  └ ${(CATS.find(p => p.code === c.parent_code) || {}).name_ko} · ${c.name_ko}` : c.name_ko]);
      const yn = v => v === 1 ? '1' : v === 0 ? '0' : '';
      App.modal({title: `퇴사면담 기록 — ${b.display_name} (${x.exit_date} 퇴사)`, wide: true, footNote: 'HR 관리자 전용 · 저장 즉시 반영 · 감사 기록',
        body: `<div class="note">공식 퇴사 사유(${E(App.L('exitReason', x.exit_reason))})와 직원이 밝힌 사유, HR 해석을 구분해서 기록합니다. 확인하지 못한 사유는 '미확인'으로 두고 추정하지 않습니다. 민감한 개인 사정(건강·가족 상세 등)은 적지 않습니다.</div>
          <div class="form">${App.fields([{name: 'status', label: '면담 상태', type: 'select', required: true, blank: false, options: Object.entries(IVS)}, {name: 'interview_date', label: '면담일', type: 'date', hint: '실시한 경우 필수'},
            {name: 'interviewer_id', label: '면담 담당자', type: 'employee', display: iv.interviewer_id || ''}, {name: 'primary_reason', label: '주요 퇴사 사유 (1개)', type: 'select', options: catOpts, blank: '미확인'},
            {name: 'stated_reason', label: '직원이 직접 밝힌 사유', type: 'textarea', full: true, hint: '면담을 실시한 경우만'}, {name: 'detail_notes', label: '면담 상세 내용', type: 'textarea', full: true},
            {name: 'improvement_feedback', label: '회사 개선 의견', type: 'textarea', full: true}, {name: 'hr_review_note', label: 'HR 검토 의견 (해석)', type: 'textarea', full: true},
            {name: 'retention_attempted', label: '리텐션 시도', type: 'select', options: [['1', '예'], ['0', '아니오']], blank: '미기록'}, {name: 'retention_result', label: '리텐션 결과', type: 'select', options: Object.entries(RR), blank: '미기록'},
            {name: 'retention_offer', label: '리텐션 제안 내용', full: true}, {name: 'regrettable', label: '유지하고 싶었던 인재', type: 'select', options: [['1', '예'], ['0', '아니오']], blank: '미판단'},
            {name: 'regrettable_basis', label: '판단 근거'}, {name: 'rehire_eligible', label: '재채용 검토', type: 'select', options: [['YES', '가능'], ['NO', '불가'], ['REVIEW', '검토 필요']], blank: '미판단'}, {name: 'rehire_basis', label: '재채용 판단 근거'}],
            {...iv, retention_attempted: yn(iv.retention_attempted), regrettable: yn(iv.regrettable)})}
          <div class="field full">보조 퇴사 사유 (복수 선택)<div class="chips">${CATS.filter(c => c.active && !c.parent_code && c.code !== 'UNKNOWN').map(c => `<label class="chip" style="padding-right:10px"><input type="checkbox" data-sec="${E(c.code)}" ${iv.secondary_reasons.includes(c.code) ? 'checked' : ''}> ${E(c.name_ko)}</label>`).join('')}</div></div></div>`,
        onOk: async m => { const v = App.read(m.body); v.secondary_reasons = [...m.body.querySelectorAll('[data-sec]:checked')].map(c => c.dataset.sec);
          await App.api(`/api/employees/${encodeURIComponent(id)}/exit-interview/${encodeURIComponent(x.spell_id)}`, {method: 'PUT', body: v}); App.toast('면담 기록을 저장했습니다'); setTimeout(() => reload('history'), 300); }});
    }

    // ------------------------------------------------------------ hire cost / refund block (vendor contract version valid at hire)
    function costHtml(hc) {
      const c = hc.contract, f = hc.refund, won = v => App.won(v);
      const fee = c.fee_basis === 'PCT_OF_BASE' ? `입사자 기본연봉의 ${F(c.fee_value, 1)}%` : `${E(c.fee_basis_ko)} ${F(c.fee_value)}`;
      const bands = (c.bands || []).map(b => `${b.from_month_inclusive}~${b.to_month_exclusive}개월 미만 ${F(b.refund_pct)}%`).join(' · ');
      return `<div class="grid2"><dl class="kv"><dt>업체</dt><dd>${E(c.vendor)}</dd><dt>계약 버전</dt><dd>${E(c.contract_id)} <span class="muted">(${E(c.valid)})</span></dd>
          <dt>수수료 기준</dt><dd>${fee}</dd><dt>실제 수수료</dt><dd>${won(hc.fee_krw)} <span class="muted">${E(hc.fee_date || '')}</span></dd>
          <dt>보증 기간</dt><dd>${c.guarantee_months ? `입사 후 ${c.guarantee_months}개월` : '없음'}</dd><dt>환급·대체 조건</dt><dd>${E(c.remedy_ko || '—')}${bands ? `<br><span class="sub">${E(bands)}</span>` : ''}${c.notice_days ? `<br><span class="sub">퇴사 후 ${c.notice_days}일 내 통지</span>` : ''}</dd>
          <dt>계약서</dt><dd>${E(c.doc_link || '—')} <span class="muted">(가상 문서번호)</span></dd></dl>
        <dl class="kv">${f ? `<dt>퇴사일 · 유형</dt><dd>${E(f.exit_date)}${b.exit_date === f.exit_date && d.exits ? ` · ${E(App.L('exit', (d.exits.find(x => x.exit_date === f.exit_date) || {}).exit_type))}` : ''}</dd>
          <dt>보증 종료(미포함)</dt><dd>${E(f.guarantee_end_exclusive)}</dd><dt>환급 판정</dt><dd><span class="tag ${['REFUNDED', 'PARTIAL_REFUNDED', 'REPLACED'].includes(f.status) ? 't-ok' : f.status === 'OUTSIDE_GUARANTEE' || f.status === 'NO_REFUND' ? 't-mute' : 't-warn'}">${E(f.status_ko)}</span></dd>
          <dt>예상 환급 (검토용)</dt><dd>${won(f.estimated_refund_krw)} <span class="muted">(명목 ${F(f.nominal_rate_pct)}%)</span></dd><dt>확정 환급</dt><dd>${f.confirmed_refund_krw !== null && f.confirmed_refund_krw !== undefined ? won(f.confirmed_refund_krw) : '<span class="blank">미확정</span>'}</dd>` : '<dt>환급</dt><dd><span class="blank">해당 없음 (퇴사 없음)</span></dd>'}
          <dt>순비용</dt><dd><b>${won(hc.net_cost_krw)}</b></dd></dl></div>
        <div class="hint">${E(hc.note)} ${f && ['UNDER_REVIEW', 'REPLACEMENT_PENDING'].includes(f.status) && has('recruiting.edit') ? '<a href="recruit_channels.html#refunds">환급 확정 처리 →</a>' : ''}</div>`;
    }

    // ------------------------------------------------------------ tabs
    const KIND_CLS = {'입사': 't-ok', '퇴사': 't-bad', '인사발령': 't-info', '평가': 't-acc', '보상': 't-acc', 'PBB': 't-acc', 'Stock Option': 't-acc', '포상': 't-ok', '징계': 't-bad'};
    const ev = (r) => { const tgt = r.kind === '평가' ? `review.html?id=${encodeURIComponent(r.ref)}` : r.kind === '보상' ? `compchange.html?id=${encodeURIComponent(r.ref)}` : null;
      return tgt ? `<a href="${tgt}">${E(r.title)}</a>` : r.tab && r.tab !== 'history' ? `<a href="#" data-goto="${E(r.tab)}">${E(r.title)}</a>` : E(r.title); };
    // 통합 인사 연대기: tenure strip + filter chips + year-grouped vertical timeline. Pay amounts are masked until "금액 보기" (this view only, not stored).
    const CG = {'입사': 'hr', '퇴사': 'out', '인사발령': 'hr', '직무 변경': 'hr', '직책': 'hr', '겸직': 'hr', '휴직': 'leave', '복직': 'leave',
      '평가': 'perf', '보상': 'pay', 'PBB': 'pay', 'Stock Option': 'pay', '포상': 'rew', '징계': 'out'};
    const CGN = {hr: '인사·조직', leave: '휴직·복직', perf: '평가', pay: '보상', rew: '포상', out: '퇴사·징계'};
    const cg = r => CG[r.kind] || 'hr';
    const chs = {f: 'all', amt: false};
    const mask = t => t.replace(/\(\s*[+-]?\d+(\.\d+)?%\)/g, '(•••%)').replace(/\d{1,3}(,\d{3})+|\d{4,}(?!년)/g, '•••').replace(/USD [\d.]+/g, 'USD •••').replace(/\d+주/g, '•••주');
    function chron() {
      const tl = d.timeline || [];
      if (!tl.length) return '<div class="empty">기록 없음</div>';
      const cnt = {}; tl.forEach(r => cnt[cg(r)] = (cnt[cg(r)] || 0) + 1);
      const hasPay = !!cnt.pay, rows = tl.filter(r => chs.f === 'all' || cg(r) === chs.f);
      // tenure strip: first hire -> exit or today, one tick per event
      const t0 = new Date(b.hire_date || tl[tl.length - 1].date), t1 = new Date(b.exit_date || new Date().toISOString().slice(0, 10));
      const span = Math.max(1, t1 - t0), pos = x => Math.min(100, Math.max(0, (new Date(x) - t0) / span * 100));
      const years = []; for (let y = t0.getFullYear() + 1; y <= t1.getFullYear(); y++) years.push(y);
      const strip = `<div class="ch-strip" aria-hidden="true"><div class="ch-bar"></div>
        ${years.map(y => `<span class="ch-yr" style="left:${pos(y + '-01-01')}%">${y}</span>`).join('')}
        ${tl.filter(r => chs.f === 'all' || cg(r) === chs.f).map(r => `<i class="ch-tick g-${cg(r)}" style="left:${pos(r.date)}%" title="${E(r.date)} ${E(r.kind)}"></i>`).join('')}
        <span class="ch-end l">${E(b.hire_date || '')} 입사</span><span class="ch-end r">${b.exit_date ? E(b.exit_date) + ' 퇴사' : '오늘'}</span></div>`;
      const chips = `<div class="ch-chips"><button class="ch-chip ${chs.f === 'all' ? 'on' : ''}" data-cf="all">전체 <b>${tl.length}</b></button>
        ${Object.keys(CGN).filter(k => cnt[k]).map(k => `<button class="ch-chip ${chs.f === k ? 'on' : ''}" data-cf="${k}"><i class="g-${k}"></i>${CGN[k]} <b>${cnt[k]}</b></button>`).join('')}
        ${hasPay ? `<label class="ch-amt"><input type="checkbox" id="chAmt" ${chs.amt ? 'checked' : ''}> 금액 보기</label>` : ''}</div>`;
      const byY = {}; rows.forEach(r => (byY[r.date.slice(0, 4)] = byY[r.date.slice(0, 4)] || []).push(r));
      const body = Object.keys(byY).sort().reverse().map(y => `<section class="ch-year"><h4>${y}<span class="muted">${byY[y].length}건</span></h4><ol class="ch-list">
        ${byY[y].map(r => { const t = cg(r) === 'pay' && !chs.amt ? {...r, title: mask(r.title)} : r;
          return `<li class="g-${cg(r)}${r.status === 'CANCELLED' ? ' cx' : ''}"><time>${E(r.date.slice(5).replace('-', '.'))}</time>
            <span class="ch-kind">${E(r.kind)}</span><span class="ch-t">${chs.amt && usdK && cg(r) === 'pay' && /USD/.test(r.title) ? ev(t).replace(/\d{1,3}(?:,\d{3})+(?![\d주])/g, m => `${m}<small class="krw">≈ ${won(+m.replace(/,/g, ''))}</small>`) : ev(t)}</span>${r.recorded_at ? `<span class="ch-rec">등록 ${E(r.recorded_at)}</span>` : ''}</li>`; }).join('')}</ol></section>`).join('');
      return strip + chips + (chs.amt && hasPay ? fxNote() : '') + (body || '<div class="empty">해당 구분 기록 없음</div>');
    }
    function wireChron() {
      const box = document.getElementById('chron'); if (!box) return;
      box.querySelectorAll('[data-cf]').forEach(x => x.onclick = () => { chs.f = x.dataset.cf; box.innerHTML = chron(); wireChron(); });
      const a = document.getElementById('chAmt'); if (a) a.onchange = () => { chs.amt = a.checked; box.innerHTML = chron(); wireChron(); };
      box.querySelectorAll('[data-goto]').forEach(x => x.onclick = e => { e.preventDefault(); show(x.dataset.goto); });
    }
    const R = {
      basic: () => `${sect('인적 사항', canEdit ? '<button class="sm" id="editBasic">수정</button>' : '')}
        <div class="grid2"><dl class="kv"><dt>이름</dt><dd>${E(b.display_name)}</dd><dt>영문명</dt><dd>${E(b.name_en) || '<span class="blank">미입력</span>'}</dd>
          ${b.work_email ? `<dt>업무 이메일</dt><dd>${E(b.work_email)} <span class="muted">(가상 · 발송 안 함)</span></dd>` : ''}<dt>국적</dt><dd>${E(b.nationality)}</dd><dt>고용형태</dt><dd>${E(App.L('emp', b.employment_type))}</dd><dt>재직상태</dt><dd>${App.statusTag(b.status)}</dd></dl>
        <dl class="kv"><dt>입사일</dt><dd>${E(b.hire_date)}${tenure ? ` <span class="hint">(${tenure})</span>` : ''}</dd><dt>퇴사일</dt><dd>${b.exit_date ? `${E(b.exit_date)} <span class="hint">(마지막 근무일 ${E(b.last_working_day)})</span>` : '<span class="blank">—</span>'}</dd>
          <dt>소속</dt><dd>${orgLink(b.org_id, b.org_name)}</dd><dt>직책</dt><dd>${pos || '<span class="blank">없음</span>'}</dd><dt>직무</dt><dd>${E(b.job_title || '—')}</dd>
          <dt>보고 대상</dt><dd>${rlt}</dd><dt>근무지</dt><dd>${E(App.L('country', b.work_country))} · ${E(b.office || '')}</dd></dl></div>
        ${d.certificates ? fold('증명서 발급 이력', `${(has('cert.issue') || (self && has('cert.request'))) ? '<div class="acts" style="margin:6px 0"><button class="sm" data-act="cert">+ 증명서 발급</button></div>' : ''}` + T([{key: 'type', label: '종류', render: r => r.type === 'EMPLOYMENT' ? '재직증명서' : '경력증명서'}, {key: 'language', label: '언어'},
          {key: 'requested_at', label: '신청', render: r => E((r.requested_at || '').slice(0, 10))}, {key: 'status', label: '신청 상태', render: r => App.statusTag(r.status)}, {key: 'certificate_no', label: '발급번호'}, {key: 'issue_status', label: '발급 상태', render: r => App.statusTag(r.issue_status)},
          {key: 'issue_id', label: 'PDF', render: r => r.issue_id && r.issue_status === 'ISSUED' ? `<a href="/api/certificates/issues/${E(r.issue_id)}/pdf" target="_blank" rel="noopener">열기</a>` : ''}], d.certificates, {empty: '발급 이력 없음'}), App.qs.get('sub') === 'cert' || App.qs.get('tab') === 'cert', d.certificates.length) : ''}
        ${d.hidden_sections.length ? `<div class="note">권한상 표시하지 않는 항목: ${d.hidden_sections.length}개 영역</div>` : ''}
        ${App.dev({spell: b.spell_source, assignment: b.assignment_source, location: b.location_source, reporting: rl})}`,
      edu: () => { const es = d.edu_summary || {}, det = d.education.some(r => r.school_name) || d.career.some(r => r.company_name);
        const ym = m => m >= 12 ? `${Math.floor(m / 12)}년${m % 12 ? ` ${m % 12}개월` : ''}` : `${m}개월`;
        const dur = r => { const a = new Date(r.start_date), z = new Date(r.end_date); return ym((z.getFullYear() - a.getFullYear()) * 12 + z.getMonth() - a.getMonth() - (z.getDate() < a.getDate() ? 1 : 0)); };
        return `<div class="kpirow"><div>최종 학력<b>${E(App.L('degree', es.highest_degree) || '—')}</b></div><div>입사 전 경력<b>${es.prior_experience_months ? ym(es.prior_experience_months) : '없음'}</b></div>
          <div>경력 유형<b>${E(es.profile || '—')}</b></div></div>`
        + sect('학력 · 연구실', addBtn('education')) + T(withEdit([{key: 'degree', label: '학위', render: r => E(App.L('degree', r.degree))},
          {key: 'school_name', label: '학교', render: r => r.school_name ? `${E(r.school_name)}${r.school_country && r.school_country !== 'KR' ? ` <span class="muted">${E(r.school_country)}</span>` : ''}` : E(r.school_code)},
          {key: 'department', label: '학과 · 전공', render: r => r.department ? `${E(r.department)}<br><span class="sub">${E(r.major_detail || r.major)}</span>` : E(r.major)},
          {key: 'specialization', label: '세부 전공'}, {key: 'lab_name', label: '연구실', render: r => E(r.lab_detail || r.lab_name)}, {key: 'advisor_name', label: '지도교수'},
          {key: 'start_date', label: '입학'}, {key: 'end_date', label: '졸업'}], 'education', 'education_id'), d.education, {empty: '등록된 학력 없음'})
        + sect('이전 경력', addBtn('career')) + T(withEdit([{key: 'company_name', label: '회사', render: r => r.company_name ? E(r.company_name) : E(r.company_code)},
          {key: 'org_name', label: '부서'}, {key: 'job_title', label: '직무', render: r => E(r.job_title || r.job_family)}, {key: 'rank_title', label: '직급'},
          {key: 'responsibility', label: '담당 업무'}, {key: 'start_date', label: '기간', render: r => `${E(r.start_date)} ~ ${E(r.end_date)}<br><span class="sub">${dur(r)}</span>`}], 'career', 'career_id'), d.career, {empty: '등록된 경력 없음 (신입)'})
        + `<div class="hint">${det ? '학교·회사명은 실존 기관명을 라벨로만 사용한 <b>가상 이력</b>입니다. 지도교수·연구실은 가상이며 실제 인물·조직과 무관합니다. 경력 유형은 기록에서 계산한 설명 라벨입니다 (평가 아님).'
          : '학교·회사는 공개 저장소 원칙에 따라 가상 코드로 관리합니다.'}</div>`; },
      history: () => `${sect('통합 인사 연대기', '<span class="hint">원천 기록(발령·평가·보상·포상 등)에서 자동 구성 · 권한 없는 항목은 표시하지 않음</span>')}
        <div id="chron">${chron()}</div>
        ${d.assignments ? fold('인사발령 이력', `${has('corehr.request') && active ? '<div class="acts" style="margin:6px 0"><button class="sm" data-act="transfer">+ 인사발령</button></div>' : ''}
          ${T([{key: 'valid_from', label: '시작일'}, {key: 'valid_to', label: '종료일', render: r => cur(r.valid_to)},
          {key: 'assignment_type', label: '구분', render: r => r.assignment_type === 'PRIMARY' ? '주소속' : '겸직'}, {key: 'org_name', label: '조직', render: r => orgLink(r.org_id, r.org_name)}, {key: 'job_title', label: '직무'},
          {key: 'change_reason', label: '사유', render: r => E({Hire: '입사', 'Hire (direct)': '입사(직접 등록)', 'Organization transfer': '조직 이동'}[r.change_reason] || r.change_reason)}], [...d.assignments].reverse())}`, true, d.assignments.length)
          + fold('직책 · 조직장 이력', T([{key: 'role', label: '직책'}, {key: 'org_id', label: '조직', render: r => orgLink(r.org_id, r.org_id)}, {key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료', render: r => cur(r.valid_to)}], d.leadership, {empty: '조직장 이력 없음 (직책 공란)'}) + `<div class="hint">${E(d.position_note)}</div>`, false, d.leadership.length)
          + fold('고용 구간', T([{key: 'hire_date', label: '입사일'}, {key: 'exit_date', label: '퇴사일(효력)'}, {key: 'exit_type', label: '퇴사 유형', render: r => E(App.L('exit', r.exit_type))}], d.spells), false, d.spells.length) : ''}
        ${d.leave ? fold('휴직 · 복직', `${has('corehr.request') && active ? '<div class="acts" style="margin:6px 0"><button class="sm" data-act="leave">+ 휴직 등록</button></div>' : ''}
          ${T([{key: 'leave_type', label: '유형', render: r => E({PARENTAL: '육아휴직', MEDICAL: '질병휴직', PERSONAL: '개인휴직', RESTRICTED: '제한(열람 권한 필요)'}[r.leave_type] || r.leave_type)}, {key: 'start_date', label: '시작일'}, {key: 'planned_return_date', label: '복직 예정일'},
          {key: 'actual_return_date', label: '실제 복직일'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)},
          {key: '_r', label: '', render: r => r.status === 'APPROVED' && has('corehr.request') ? `<button class="sm" data-return="${E(r.leave_id)}">복직 처리</button>` : ''}], d.leave, {empty: '휴직 이력 없음'})}`, false, d.leave.length)
          + (d.attendance ? fold('근태 (최근 12개월, 조회 전용)', `<div class="hint">${E(d.attendance_note)}</div>` + T([{key: 'month', label: '월', render: r => E(r.month) + (r.is_partial_month ? ' (부분)' : '')}, {key: 'scheduled_weekdays', label: '소정 근무일', num: 1}, {key: 'worked_days', label: '근무일', num: 1}, {key: 'leave_days', label: '휴가·휴직일', num: 1}, {key: 'overtime_hours', label: 'OT 시간', num: 1, d: 1}], d.attendance, {empty: '근태 기록 없음'})) : '')
          + (d.military ? fold('전문연구요원 (가상, 법정 기간 계산 아님)', T([{key: 'start_date', label: '편입일'}, {key: 'planned_end_date', label: '만료 예정일'}, {key: 'service_status', label: '상태'}, {key: 'note', label: '비고'}], d.military, {empty: '해당 없음'})) : '') : ''}
        ${d.exits ? fold('퇴사 처리 · 퇴사면담', exitsHtml(), App.qs.get('sub') === 'exit' || b.status === 'TERMINATED', d.exits.length) : ''}
        ${App.dev({assignments: (d.assignments || []).map(a => a.assignment_id), leadership: (d.leadership || []).map(l => l.leadership_id)})}`,
      perf: () => {
        const L = d.perf_comp_linkage || [];
        const evid = d.evidence || [];
        const ETYPE = {PATENT: '특허', PUBLICATION: '논문', PROJECT: '연구과제', ACHIEVEMENT: '업무성과', AWARD: '포상'};
        return (d.performance ? `${sect('평가 이력')}
          ${T([{key: 'year', label: '평가연도'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'final_grade', label: '최종 등급', render: r => revLink(r.review_id, r.final_grade || (r.status === 'FINAL' ? '—' : '진행 중'))},
            {key: 'performance_score', label: '성과평가', num: 1}, {key: 'competency_score', label: '역량평가', num: 1}, {key: 'finalized_date', label: '확정일'}, {key: 'revision_no', label: '정정', num: 1},
            {key: '_d', label: '', render: r => `<a href="review.html?id=${encodeURIComponent(r.review_id)}">상세</a>`}], [...d.performance].reverse(), {empty: '평가 이력 없음'})}` : '')
          + (L.length ? `${sect('평가 · 보상 연계 이력', '<span class="hint">명시적으로 연결된 기록만 표시 · 연도가 인접해도 자동 연결하지 않음</span>')}
          ${T([{key: 'year', label: '평가연도'}, {key: 'final_grade', label: '등급', render: r => revLink(r.review_id, r.final_grade || '진행 중')},
            {key: 'ry', label: '반영연도', render: r => r.comp_changes.length ? r.comp_changes.map(c => c.reflect_year).join(', ') : '—'},
            {key: 'pb', label: '변경 전 연봉', num: 1, render: r => r.comp_changes.length ? r.comp_changes.map(c => F(c.prev_base)).join('<br>') : ''},
            {key: 'nb', label: '변경 후 연봉', num: 1, render: r => r.comp_changes.length ? r.comp_changes.map(c => compLink(c.comp_id, F(c.annual_base))).join('<br>') : r.comp_status === 'PENDING' ? '<span class="blank">미확정</span>' : '<span class="blank">미연계</span>'},
            {key: 'pc', label: '인상률', num: 1, render: r => r.comp_changes.length ? r.comp_changes.map(c => compLink(c.comp_id, pctS(c.pct))).join('<br>') : '—'},
            {key: 'bn', label: 'PBB 실지급', num: 1, render: r => r.bonus ? `${money(r.bonus.currency, r.bonus.amount)} <span class="muted">${E(App.L('status', r.bonus.status))}</span>` : '<span class="blank">—</span>'}], [...L].reverse())}` : '')
          + `${sect('성과 증빙자료', [has('research.edit') && active ? '<button class="sm" id="addPatent">+ 특허</button><button class="sm" id="addPub">+ 논문</button>' : '', (has('evidence.edit')) && active ? '<button class="sm" id="addAch">+ 업무성과</button>' : ''].join(''))}
          <div class="hint">특허·논문·과제·업무성과·포상은 평가자의 판단을 돕는 참고자료입니다. 건수로 등급을 계산하지 않습니다. 공동 성과는 한 기록에 여러 직원이 연결됩니다.</div>
          ${T([{key: 'type', label: '유형', render: r => `<span class="tag t-mute">${E(r.subtype || ETYPE[r.type])}</span>`}, {key: 'title', label: '제목', render: r => r.link ? `<a href="${E(r.link)}" target="_blank" rel="noopener">${E(r.title)}</a>` : E(r.title)},
            {key: 'dates', label: '일자', render: r => r.dates.map(x => `${E(x[0])} ${E(x[1])}`).join('<br>')}, {key: 'status', label: '상태'}, {key: 'role', label: '참여 역할'}], evid, {empty: '등록된 성과자료 없음'})}`
          + (d.performance && d.performance.some(r => r.goals && r.goals.length) ? fold('성과 목표 (연도별)', T([{key: 'year', label: '연도'}, {key: 'goals', label: '목표 (실적 / 목표 · 가중치)', render: r => r.goals.map(g => `${E(g.goal_name)}: ${F(g.actual)} / ${F(g.target)} ${E(g.unit)} · ${F(g.weight_pct)}%`).join('<br>')}], d.performance.filter(r => r.goals.length).reverse())) : '')
          + (d.skills && d.skills.length ? fold('보유 기술 (자기 보고, 미검증)', T([{key: 'skill', label: '기술'}, {key: 'level', label: '수준(1–5)', num: 1}], d.skills)) : '');
      },
      comp: () => {
        const C = [...(d.compensation || [])].reverse();
        const TYPES = Object.fromEntries((lk.comp_change_types || []).map(t => [t.code, t.name_ko]));
        return (d.compensation ? `<div class="note">${E(d.compensation_note || '')}</div>${d.compensation.some(c => c.currency === 'USD') ? fxNote() : ''}${sect('연봉 변경 이력 (원통화)', has('comp.request') && active ? '<button class="sm" data-act="comp">+ 보상 변경</button>' : '')}
          ${T([{key: 'valid_from', label: '효력일'}, {key: 'valid_to', label: '종료일', render: r => cur(r.valid_to)}, {key: 'currency', label: '통화'},
            {key: 'prev_base', label: '변경 전', num: 1, render: r => r.prev_base === null ? '<span class="blank">입사 처우</span>' : F(r.prev_base)},
            {key: 'annual_base', label: '기본연봉', num: 1, render: r => compLink(r.comp_id, F(r.annual_base)) + krw(r.currency, r.annual_base)}, {key: 'pct', label: '인상률', num: 1, render: r => r.kind === 'HIRE' ? '' : compLink(r.comp_id, pctS(r.pct))},
            {key: 'annual_pbb_target', label: '목표 PBB', num: 1, render: r => F(r.annual_pbb_target) + krw(r.currency, r.annual_pbb_target)},
            {key: 'types', label: '변경 유형', render: r => r.kind === 'HIRE' ? '입사' : r.detail ? r.detail.type_names.map(E).join(', ') : '<span class="blank">미확인</span>'},
            {key: 'rv', label: '연계 평가', render: r => r.review ? revLink(r.review.review_id, `${r.review.year} ${r.review.final_grade}`) : r.kind === 'HIRE' ? '' : `<span class="blank">${r.detail ? '미연계' : '미확인'}</span>`}], C)}` : '')
          + (d.bonus ? `${sect('PBB 지급 이력 (목표 vs 확정)', has('comp.request') ? '<button class="sm" id="addBonus">+ PBB 지급 등록</button>' : '')}
          ${T([{key: 'year', label: '성과연도'}, {key: 'final_grade', label: '평가', render: r => revLink(r.review_id, r.final_grade)}, {key: 'target_amount', label: '목표 PBB', num: 1, render: r => r.target_amount ? F(r.target_amount) + krw(r.currency, r.target_amount) : '<span class="blank">미확인</span>'},
            {key: 'amount', label: '확정 지급액', num: 1, render: r => F(r.amount) + krw(r.currency, r.amount)}, {key: 'rate_pct', label: '지급률', num: 1, render: r => r.rate_pct === null ? '—' : F(r.rate_pct, 1) + '%'}, {key: 'currency', label: '통화'},
            {key: 'planned_date', label: '지급 예정일'}, {key: 'paid_date', label: '실제 지급일'}, {key: 'payment_status', label: '상태', render: r => App.statusTag(r.payment_status)}], [...d.bonus].reverse(), {empty: '지급 이력 없음'})}
          <div class="hint">지급 요건: 성과연도 다음 해 1월 1일 재직(결정 D3). 등급별 지급률은 정책 미설정 — 시스템이 계산하지 않습니다.</div>` : '')
          + (d.allowances ? sect('수당 (직책수당 등)', has('comp.request') && active ? '<button class="sm" id="addAllow">+ 수당 등록</button>' : '') + T([{key: 'allowance_type', label: '수당'}, {key: 'monthly_amount', label: '월 금액', num: 1}, {key: 'currency', label: '통화'}, {key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료', render: r => cur(r.valid_to)}, {key: 'note', label: '비고'},
            {key: '_x', label: '', render: r => !r.valid_to && has('comp.request') ? `<button class="ghost sm" data-endallow="${E(r.allowance_id)}">종료</button>` : ''}], d.allowances, {empty: '등록된 수당 없음'}) : '')
          + (d.stock ? `${sect('Stock Option')}<div class="note">주식 수만 표시합니다 (비상장 — 평가액 산정 없음). 베스팅은 기준일 ${E(asOf)} 계산값.</div>` + T([{key: 'grant_date', label: '부여일'}, {key: 'shares_granted', label: '부여', num: 1}, {key: 'vested_shares', label: '베스팅', num: 1},
            {key: 'exercised_shares', label: '행사', num: 1}, {key: 'cancelled_shares', label: '취소', num: 1}, {key: 'outstanding_shares', label: '잔여', num: 1}, {key: 'exercise_price_usd', label: '행사가(USD)', num: 1, d: 2}, {key: 'cliff_months', label: '클리프(월)', num: 1}, {key: 'vesting_months', label: '베스팅(월)', num: 1},
            {key: 'grant_status', label: '상태', render: r => r.grant_status === 'ACTIVE' ? '유효' : '종료'}], d.stock, {empty: '부여 내역 없음'}) : '');
      },
      learn: () => sect('교육 이력', addBtn('training')) + T(withEdit([{key: 'course', label: '과정'}, {key: 'completed_date', label: '이수일'}, {key: 'hours', label: '시간', num: 1}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], 'training', 'training_id'), d.training, {empty: '교육 이력 없음'})
        + sect('자격', addBtn('certification')) + T(withEdit([{key: 'name', label: '자격'}, {key: 'issued_date', label: '취득일'}, {key: 'expiry_date', label: '만료일'}], 'certification', 'certification_id'), d.certifications, {empty: '자격 없음'})
        + (d.skills ? sect('보유 기술 · 역량 (자기 보고)') + T([{key: 'skill', label: '기술'}, {key: 'level', label: '수준(1–5)', num: 1}], d.skills, {empty: '없음'}) : ''),
      other: () => (d.awards ? `${sect('포상', has('award.edit') && active ? '<button class="sm" id="addAward">+ 포상 등록</button>' : '')}
          ${T([{key: 'award_date', label: '포상일'}, {key: 'award_type', label: '유형'}, {key: 'reason', label: '사유'}, {key: 'related', label: '관련 성과'},
            {key: 'amount', label: '포상금', num: 1, render: r => r.amount !== null ? money(r.currency, r.amount) : E(r.benefit || '—')}, {key: 'approved_by', label: '승인자'},
            {key: 'status', label: '상태', render: r => r.status === 'ACTIVE' ? '유효' : '<span class="tag t-mute">취소</span>'},
            {key: '_c', label: '', render: r => r.status === 'ACTIVE' && has('award.edit') ? `<button class="ghost sm" data-cancelaward="${E(r.award_id)}">취소</button>` : ''}], d.awards, {empty: '포상 이력 없음'})}` : '')
        + (d.discipline ? `${sect('징계 · 인사상 조치 (제한)', has('discipline.edit') ? '<button class="sm" id="addDisc">+ 사안 등록</button>' : '')}
          <div class="warnbox">HR 관리자 전용 · 열람과 변경이 감사 로그에 기록됩니다. 상담·고충·조사 중 사안은 징계 이력이 아닙니다. 평가·보상에 자동 반영하지 않습니다.</div>
          ${T([{key: 'stage', label: '단계', render: r => `<span class="tag ${r.stage === 'CONFIRMED' ? 't-bad' : 't-mute'}">${E(lk.discipline_stages[r.stage] || r.stage)}</span>`}, {key: 'action_type', label: '조치 유형'}, {key: 'opened_date', label: '접수일'},
            {key: 'decision_date', label: '의결일'}, {key: 'effective_date', label: '효력일', render: r => r.effective_date ? `${E(r.effective_date)}${r.end_date ? ' ~ ' + E(r.end_date) : ''}` : '—'}, {key: 'reason', label: '사유'},
            {key: 'appeal_status', label: '이의제기', render: r => E({NONE: '없음', FILED: '제기', UPHELD: '기각(유지)', MODIFIED: '변경', OVERTURNED: '취소(인용)'}[r.appeal_status])},
            {key: 'revision_no', label: '변경', num: 1, render: r => r.revision_no ? `<a href="#" data-discrev="${E(r.case_id)}">${r.revision_no}회</a>` : '0'},
            {key: '_e', label: '', render: r => has('discipline.edit') ? `<button class="ghost sm" data-editdisc="${E(r.case_id)}">변경·정정</button>` : ''}], d.discipline, {empty: '기록 없음'})}` : ''),
      hiring: () => { const h = d.recruiting || [], c0 = (d.compensation || [])[0];
        return `${sect('채용 이력')}${T([{key: 'requisition_id', label: '채용 TO', render: r => `<a href="to.html?id=${encodeURIComponent(r.group_id)}">${E(r.requisition_id)}</a>`}, {key: 'job_title', label: '채용 직무'}, {key: 'org_id', label: '채용 조직', render: r => orgLink(r.org_id, r.org_id)},
          {key: 'approved_date', label: 'TO 승인일'}, {key: 'channel', label: '채용경로'}, {key: 'application_date', label: '지원일'}, {key: 'accepted_date', label: '오퍼 수락일'}, {key: 'candidate_id', label: '후보자 기록'}], h, {empty: 'TO 연계 없음 (직접 등록 또는 시드 기록 없음)'})}
          <dl class="kv" style="margin-top:12px">${c0 ? `<dt>입사 당시 처우</dt><dd>${compLink(c0.comp_id, money(c0.currency, c0.annual_base))} · 목표 PBB ${money(c0.currency, c0.annual_pbb_target)} (${E(c0.valid_from)})</dd>` : ''}
          ${d.offer ? `<dt>수락한 오퍼</dt><dd>${money(d.offer.currency, d.offer.annual_base)}${d.offer.annual_pbb_target ? ` · 목표 PBB ${money(d.offer.currency, d.offer.annual_pbb_target)}` : ''}${d.offer.stock_shares ? ` · Stock ${F(d.offer.stock_shares)}주` : ''}${d.offer.signing_bonus ? ` · 사이닝 ${money(d.offer.currency, d.offer.signing_bonus)}` : ''} <span class="muted">(${E(d.offer.offered_date)} 제시 · ${E(d.offer.response_date)} 수락)</span></dd>` : ''}
          <dt>면접 평가</dt><dd><span class="blank">기록하지 않음 (HRIS는 ATS가 아님)</span></dd>
          ${d.hire_cost === undefined ? '' : `<dt>채용 업체·채널</dt><dd>${d.hire_cost ? E(d.hire_cost.vendor || d.hire_cost.channel || '—') : '<span class="blank">기록 없음</span>'}</dd>`}</dl>
          ${d.hire_cost && d.hire_cost.contract ? sect('채용 수수료 · 계약 · 환급') + costHtml(d.hire_cost) : d.hire_cost && d.hire_cost.channel ? '<div class="hint" style="margin-top:8px">직접 채용 비용 기록 없음 (수수료가 없는 채널이거나 비용 미입력)</div>' : ''}`; },
      restricted: () => { const r = d.restricted || {};
        const FL = [['gender', '성별 (가상)'], ['birth_date', '생년월일'], ['personal_email', '개인 이메일 (가상)'], ['mobile', '휴대전화 (테스트 토큰)'], ['visa_type', 'VISA 종류'], ['visa_expiry', 'VISA 만료일'], ['family_status', '가족 상황'], ['dependent_children', '부양 자녀 수'], ['emergency_contact_name', '비상연락처 이름'],
          ['emergency_contact_number', '비상연락처 번호'], ['emergency_relationship', '관계'], ['veteran_status', '보훈 대상'], ['disability_status', '장애 여부']];
        return `<div class="warnbox">제한 개인정보입니다. 조회 사실이 감사 로그에 기록됩니다.</div>${sect('가족 · 비상연락 · 보훈 · 장애 · VISA', has('restricted.edit') ? '<button class="sm" id="editRestricted">수정</button>' : '')}
          <dl class="kv">${FL.map(([k, l]) => `<dt>${l}</dt><dd>${r[k] !== null && r[k] !== undefined && r[k] !== '' ? E(k === 'gender' ? ({F: '여성', M: '남성'})[r[k]] || r[k] : r[k]) : '<span class="blank">없음</span>'}</dd>`).join('')}</dl>`; },
    };
    const show = t => {
      document.querySelectorAll('.tabs button').forEach(x => { x.classList.toggle('on', x.dataset.t === t); x.setAttribute('aria-selected', x.dataset.t === t); });
      document.getElementById('tab').innerHTML = R[t]();
      const u = new URLSearchParams(location.search); u.set('tab', t); history.replaceState(null, '', '?' + u);
      wireRecords(t); wireActs(); wireTab(t);
    };

    // ------------------------------------------------------------ HR event modals (preview -> request)
    function eventModal({title, type, specs, payload, intro = '', extra = ''}) {
      const m = App.modal({title, wide: true, okLabel: '결재 요청', footNote: '승인 후 반영 · 본인 요청은 다른 승인자가 승인',
        body: `${intro}<div class="form">${App.fields(specs)}</div>${extra}<div style="margin-top:12px"><button type="button" class="sm" data-pv>영향 미리보기</button></div><div data-impact></div>`,
        onOk: async m => {
          const p = payload(App.read(m.body), m.body);
          const pv = await App.api('/api/corehr/preview', {method: 'POST', body: {type, payload: p}});
          m.body.querySelector('[data-impact]').innerHTML = App.impactHtml(pv);
          if (!pv.ok) return false;
          await App.api('/api/corehr/requests', {method: 'POST', body: {type, payload: p}});
          App.toast('결재 요청했습니다. 승인되면 반영됩니다.');
        }});
      m.body.querySelector('[data-pv]').onclick = async () => {
        const box = m.body.querySelector('[data-impact]'); box.innerHTML = '<div class="hint">확인 중…</div>';
        try { box.innerHTML = App.impactHtml(await App.api('/api/corehr/preview', {method: 'POST', body: {type, payload: payload(App.read(m.body), m.body)}})); }
        catch (e) { box.innerHTML = `<div class="errbox">${E(e.message)}</div>`; }
      };
      return m;
    }
    const curComp = (d.compensation || []).find(c => !c.valid_to) || null;
    const finals = (d.performance || []).filter(r => r.status === 'FINAL');
    const ACT = {
      transfer: () => eventModal({title: `인사발령 — ${b.display_name}`, type: 'TRANSFER', intro: `<div class="note">현재 소속 <b>${E(b.org_name || '')}</b> · 직무 <b>${E(b.job_title || '')}</b>. 기존 발령은 효력일 전날까지로 종료되고 새 발령이 생성됩니다.</div>`,
        specs: [{name: 'effective_date', label: '발령 효력일', type: 'date', required: true}, {name: 'to_org_id', label: '발령 조직', type: 'org', required: true, hint: '신설·개편 조직은 개편 효력일 이후 날짜로만 발령할 수 있습니다'},
          {name: 'job_title', label: '직무 (변경 시)', type: 'select', options: lk.job_titles, blank: '현재 직무 유지'}], payload: v => ({employee_id: id, ...v})}),
      comp: () => eventModal({title: `보상 변경 — ${b.display_name}`, type: 'COMP_CHANGE',
        intro: curComp ? `<div class="note">현재 ${E(curComp.currency)} 기본연봉 <b>${F(curComp.annual_base)}</b> · 목표 PBB <b>${F(curComp.annual_pbb_target)}</b> (${E(curComp.valid_from)}~). 기본연봉에는 주 12시간 한도 고정 OT가 포함됩니다. 빈 칸은 변경 없음. 인상률은 자동 계산됩니다.</div>` : '<div class="warnbox">보상 정보 열람 권한이 없거나 현재 보상이 없습니다.</div>',
        specs: [{name: 'effective_date', label: '효력일', type: 'date', required: true}, {name: 'annual_base', label: `새 기본연봉 (${curComp ? curComp.currency : ''})`, type: 'number', min: 0},
          {name: 'annual_pbb_target', label: '새 목표 PBB', type: 'number', min: 0}, {name: 'review_id', label: '근거 평가 (직접 근거일 때만)', type: 'select', options: finals.map(r => [r.review_id, `${r.year}년 ${r.final_grade}`]), blank: '평가 연계 없음'},
          {name: 'reason', label: '변경 사유', type: 'textarea', full: true}, {name: 'doc_link', label: '관련 문서 링크', full: true}],
        extra: `<div class="field full" style="margin-top:8px"><span class="flabel">변경 유형 (복수 선택) <span class="req">*</span></span><div class="chips">${(lk.comp_change_types || []).map(t => `<label class="chip" style="padding-right:10px"><input type="checkbox" data-ctype="${E(t.code)}"> ${E(t.name_ko)}</label>`).join('')}</div>
          <span class="hint">사유별 인상 금액은 실제로 확인되는 경우에만 결재 의견에 적어 주세요. 평가등급으로 인상률을 자동 결정하지 않습니다.</span></div>`,
        payload: (v, body) => ({employee_id: id, ...v, change_types: [...body.querySelectorAll('[data-ctype]:checked')].map(c => c.dataset.ctype), ...(curComp ? {expected_comp_id: curComp.comp_id} : {})})}),
      exit: () => eventModal({title: `퇴사 처리 — ${b.display_name}`, type: 'TERMINATE',
        intro: '<div class="warnbox">직원 데이터는 삭제되지 않습니다. 소속·조직장·보상·근무지 구간이 효력일에 종료되고 스톡옵션은 종료 처리됩니다.</div>',
        specs: [{name: 'notice_date', label: '퇴사 의사 전달일', type: 'date'}, {name: 'last_working_day', label: '최종 근무일', type: 'date', hint: '비우면 효력일 전날'},
          {name: 'exit_date', label: '퇴사 효력일 (첫 비재직일)', type: 'date', required: true}, {name: 'exit_type', label: '퇴사 유형', type: 'select', required: true, options: ['Voluntary', 'Involuntary', 'Contractual', 'Other'].map(x => [x, App.L('exit', x)])},
          {name: 'exit_reason', label: '공식 퇴사 사유', type: 'select', required: true, options: [...lk.exit_reasons.map(x => [x, App.L('exitReason', x)]), ['Other', '기타']], hint: '직원이 밝힌 사유·HR 해석은 퇴사 후 면담 기록에 따로 남깁니다'}], payload: v => ({employee_id: id, ...v})}),
      leave: () => eventModal({title: `휴직 등록 — ${b.display_name}`, type: 'LEAVE_START', intro: '<div class="note">시작일에 유효한 휴직 정책 버전이 적용됩니다. 정책의 최대 일수·분할 횟수는 HR이 입력한 경우에만 검사합니다(법정값 임의 입력 없음).</div>',
        specs: [{name: 'leave_type', label: '휴직 유형', type: 'select', required: true, options: lk.leave_types.map(t => [t.leave_type, t.name_ko])}, {name: 'start_date', label: '시작일', type: 'date', required: true},
          {name: 'planned_return_date', label: '복직 예정일', type: 'date', required: true}], payload: v => ({employee_id: id, ...v})}),
      cert: () => App.modal({title: `증명서 발급 신청 — ${b.display_name}`, okLabel: '신청', footNote: 'DEMO 견본 · 법적 효력 없음',
        body: `<div class="note">재직증명서는 발급일 기준 재직자(휴직자 포함)만, 과거 기준일 발급 불가. 경력증명서는 퇴직자 포함.</div><div class="form">${App.fields([
          {name: 'type', label: '종류', type: 'select', required: true, blank: false, options: [['EMPLOYMENT', '재직증명서'], ['CAREER', '경력증명서']]}, {name: 'language', label: '언어', type: 'select', blank: false, options: [['KO', '한국어'], ['EN', '영어']]},
          {name: 'purpose', label: '용도', required: true, full: true}, {name: 'include_concurrent', label: '겸직 표기', type: 'select', blank: false, options: [['', '아니오'], ['1', '예']]}, {name: 'show_leave_status', label: '휴직 표기', type: 'select', blank: false, options: [['', '아니오'], ['1', '예']]}])}</div>`,
        onOk: async m => { const v = App.read(m.body); await App.api('/api/certificates/requests', {method: 'POST', body: {...v, employee_id: id, include_concurrent: !!v.include_concurrent, show_leave_status: !!v.show_leave_status}});
          App.toast('신청했습니다. 담당자 검토 후 발급됩니다.'); setTimeout(() => { const u = new URLSearchParams(location.search); u.set('tab', 'basic'); u.set('sub', 'cert'); u.delete('act'); location.search = u; }, 300); }}),
    };
    function wireActs() { document.querySelectorAll('[data-act]').forEach(x => x.onclick = () => ACT[x.dataset.act]()); }

    // people-picker list (ordered chips) used by patent / publication / achievement forms
    function peopleChips(m, first, roleInput = false) {
      const list = [[id, b.display_name, first]];
      const draw = () => { m.body.querySelector('[data-inv]').innerHTML = list.map((x, i) => `<span class="chip">${i + 1}. ${E(x[1])}${roleInput ? ` <input data-role="${i}" value="${E(x[2] || '')}" placeholder="역할" style="width:70px;padding:2px 4px">` : ''} <button type="button" data-rm="${i}" aria-label="제거">✕</button></span>`).join('');
        m.body.querySelectorAll('[data-rm]').forEach(bn => bn.onclick = () => { list.splice(+bn.dataset.rm, 1); draw(); });
        m.body.querySelectorAll('[data-role]').forEach(inp => inp.oninput = () => { list[+inp.dataset.role][2] = inp.value; }); };
      draw();
      const hid = m.body.querySelector('input[name=inv]');
      hid.addEventListener('change', () => { const lab = hid.parentElement.querySelector('[data-label]'); if (hid.value && !list.some(x => x[0] === hid.value)) list.push([hid.value, lab.value, '참여']); hid.value = ''; lab.value = ''; draw(); });
      return list;
    }
    function patentModal() {
      let inv;
      const m = App.modal({title: '특허 등록', wide: true, footNote: '저장 즉시 반영 · 발명자 순서 = 선택 순서 · 공동발명자는 한 기록에 연결',
        body: `<div class="form">${App.fields([{name: 'title', label: '발명의 명칭', required: true, full: true}, {name: 'jurisdiction', label: '출원국', type: 'select', required: true, options: lk.jurisdictions.length ? lk.jurisdictions : ['KR', 'US']},
          {name: 'filed_date', label: '출원일', type: 'date', required: true}, {name: 'status', label: '상태', type: 'select', required: true, blank: false, options: [['PENDING', '출원'], ['REGISTERED', '등록'], ['ABANDONED', '포기']]},
          {name: 'registered_date', label: '등록일', type: 'date', hint: '등록 상태일 때만'}, {name: 'inv', label: '공동발명자 추가', type: 'employee'}])}</div>
          <div class="field full" style="margin-top:8px">발명자 (순서대로)<div class="chips" data-inv></div></div>`,
        onOk: async m => { const v = App.read(m.body); delete v.inv;
          const r = await App.api('/api/research/patents', {method: 'POST', body: {...v, inventors: inv.map(x => x[0])}});
          App.toast(`특허 등록 완료 (${r.inventors.length}명 발명자)`); setTimeout(() => reload('perf'), 300); }});
      inv = peopleChips(m, '발명자');
    }
    function pubModal() {
      let au;
      const m = App.modal({title: '논문 · 학회 발표 등록', wide: true, footNote: '저장 즉시 반영 · 같은 제목·게재일 중복 등록 불가 (공동저자는 한 기록에 연결)',
        body: `<div class="form">${App.fields([{name: 'title', label: '제목', required: true, full: true}, {name: 'venue', label: '게재지·학회', required: true},
          {name: 'published_date', label: '게재·발표일', type: 'date', required: true}, {name: 'type', label: '구분', type: 'select', required: true, options: lk.publication_types.length ? lk.publication_types : ['Conference', 'Journal']},
          {name: 'inv', label: '공동저자 추가', type: 'employee'}])}</div><div class="field full" style="margin-top:8px">저자 (순서대로)<div class="chips" data-inv></div></div>`,
        onOk: async m => { const v = App.read(m.body); delete v.inv; await App.api('/api/research/publications', {method: 'POST', body: {...v, authors: au.map(x => x[0])}}); App.toast('등록했습니다'); setTimeout(() => reload('perf'), 300); }});
      au = peopleChips(m, '저자');
    }
    function achModal() {
      let mem;
      const m = App.modal({title: '업무성과 등록', wide: true, footNote: '저장 즉시 반영 · 평가 참고자료 (등급 자동 산정 없음)',
        body: `<div class="note">프로젝트·제품·사업/매출 기여·업무 개선·조직 기여 등 직무에 맞는 성과를 기록합니다 (개발·비개발 직군 공통). 공동 성과는 참여자를 함께 연결합니다.</div>
          <div class="form">${App.fields([{name: 'type', label: '성과 유형', type: 'select', required: true, options: Object.entries(lk.achievement_types)}, {name: 'title', label: '제목', required: true},
          {name: 'occurred_date', label: '발생(완료)일', type: 'date', required: true}, {name: 'status', label: '상태', type: 'select', required: true, blank: false, options: [['COMPLETED', '완료'], ['IN_PROGRESS', '진행'], ['CANCELLED', '취소']]},
          {name: 'description', label: '내용', type: 'textarea', full: true}, {name: 'link', label: '관련 자료 링크', full: true}, {name: 'inv', label: '참여 직원 추가', type: 'employee'}])}</div>
          <div class="field full" style="margin-top:8px">참여 직원 · 역할<div class="chips" data-inv></div></div>`,
        onOk: async m => { const v = App.read(m.body); delete v.inv; await App.api('/api/evidence/achievements', {method: 'POST', body: {...v, members: mem.map(x => ({employee_id: x[0], role: x[2] || '참여'}))}}); App.toast('등록했습니다'); setTimeout(() => reload('perf'), 300); }});
      mem = peopleChips(m, '리드', true);
    }
    const discSpecs = [{name: 'stage', label: '단계', type: 'select', required: true, options: Object.entries(lk.discipline_stages)}, {name: 'opened_date', label: '접수일', type: 'date', required: true},
      {name: 'action_type', label: '조치 유형', hint: '확정 시 필수 · 회사 규정 명칭'}, {name: 'decision_date', label: '의결일', type: 'date'}, {name: 'effective_date', label: '효력일', type: 'date'}, {name: 'end_date', label: '적용 종료일', type: 'date'},
      {name: 'reason', label: '사유', type: 'textarea', required: true, full: true}, {name: 'rule_basis', label: '근거 규정'}, {name: 'decided_by', label: '결정권자'},
      {name: 'appeal_status', label: '이의제기', type: 'select', blank: false, options: [['NONE', '없음'], ['FILED', '제기'], ['UPHELD', '기각(유지)'], ['MODIFIED', '변경'], ['OVERTURNED', '취소(인용)']]},
      {name: 'appeal_result', label: '이의제기 결과'}, {name: 'doc_link', label: '관련 문서 링크', full: true}, {name: 'retention_until', label: '보존 기한', type: 'date', hint: '회사 규정 입력 전에는 비움 (자동 파기 없음)'}];
    function wireTab(t) {
      const on = (sel, fn) => { const x = document.getElementById(sel); if (x) x.onclick = fn; };
      on('editBasic', () => App.modal({title: '인적 사항 수정', footNote: '저장 즉시 반영 · 감사 로그 기록', body: `<div class="form">${App.fields([{name: 'display_name', label: '이름', required: true}, {name: 'name_en', label: '영문명'},
        {name: 'nationality', label: '국적', type: 'select', required: true, options: [...new Set([...lk.nationalities, b.nationality])]}, {name: 'employment_type', label: '고용형태', type: 'select', required: true, options: lk.employment_types.map(x => [x, App.L('emp', x)])}], b)}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/basic`, {method: 'PUT', body: App.read(m.body)}); App.toast('저장했습니다'); setTimeout(() => reload('basic'), 300); }}));
      on('editRestricted', () => App.modal({title: '제한정보 수정', footNote: '제한정보 · 변경 전/후 감사 기록', body: `<div class="form">${App.fields([
        {name: 'visa_type', label: 'VISA 종류', hint: '없으면 비움 (N/A 입력 금지)'}, {name: 'visa_expiry', label: 'VISA 만료일', type: 'date'}, {name: 'family_status', label: '가족 상황'},
        {name: 'dependent_children', label: '부양 자녀 수', type: 'number', min: 0}, {name: 'emergency_contact_name', label: '비상연락처 이름'}, {name: 'emergency_contact_number', label: '비상연락처 번호'},
        {name: 'emergency_relationship', label: '관계'}, {name: 'veteran_status', label: '보훈 대상'}, {name: 'disability_status', label: '장애 여부'}], d.restricted || {})}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/restricted`, {method: 'PUT', body: App.read(m.body)}); App.toast('저장했습니다'); setTimeout(() => reload('restricted'), 300); }}));
      document.querySelectorAll('[data-goto]').forEach(a => a.onclick = e => { e.preventDefault(); show(a.dataset.goto); });
      wireChron();
      document.querySelectorAll('[data-iv]').forEach(x => x.onclick = () => interviewModal(d.exits.find(s => s.spell_id === x.dataset.iv)));
      on('addReason', () => App.modal({title: '퇴사 세부 사유 추가', okLabel: '추가', body: `<div class="note">기본 11개 분류 아래에 세부 사유를 추가합니다. 현재: ${CATS.filter(c => c.parent_code).map(c => E(c.name_ko)).join(', ') || '없음'}</div><div class="form">${App.fields([
        {name: 'parent_code', label: '상위 분류', type: 'select', required: true, options: CATS.filter(c => !c.parent_code).map(c => [c.code, c.name_ko])}, {name: 'name', label: '세부 사유', required: true}])}</div>`,
        onOk: async m => { await App.api('/api/exit-reasons', {method: 'POST', body: App.read(m.body)}); App.toast('추가했습니다'); setTimeout(() => reload('history'), 300); }}));
      on('addPatent', patentModal); on('addPub', pubModal); on('addAch', achModal);
      document.querySelectorAll('[data-return]').forEach(x => x.onclick = () => eventModal({title: '복직 처리', type: 'LEAVE_RETURN',
        specs: [{name: 'actual_return_date', label: '실제 복직일 (첫 근무일)', type: 'date', required: true, value: today}], payload: v => ({leave_id: x.dataset.return, ...v})}));
      on('addBonus', () => { const done = new Set((d.bonus || []).map(x => x.review_id));
        App.modal({title: `PBB 지급 등록 — ${b.display_name}`, footNote: '저장 즉시 반영 · 감사 기록', body: `<div class="note">확정(FINAL) 평가 1건당 1건. 목표 PBB(보상 이력)와 확정 지급액을 구분합니다. 지급률은 정책이 아니라 실적 표시용입니다 (확정 지급액 ÷ 목표).</div><div class="form">${App.fields([
          {name: 'review_id', label: '연계 평가', type: 'select', required: true, options: finals.filter(r => !done.has(r.review_id)).map(r => [r.review_id, `${r.year}년 ${r.final_grade}`])},
          {name: 'amount', label: `확정 지급액 (${curComp ? curComp.currency : ''})`, type: 'number', min: 0, required: true}, {name: 'payment_status', label: '지급 상태', type: 'select', required: true, blank: false, options: [['SCHEDULED', '지급 예정'], ['PAID', '지급 완료'], ['CANCELLED', '취소']]},
          {name: 'planned_date', label: '지급 예정일', type: 'date'}, {name: 'paid_date', label: '실제 지급일', type: 'date', hint: '지급 완료일 때만'}, {name: 'approved_by', label: '승인자'}, {name: 'note', label: '비고', full: true}])}</div>`,
          onOk: async m => { await App.api('/api/comp/bonus', {method: 'POST', body: App.read(m.body)}); App.toast('등록했습니다'); setTimeout(() => reload('comp'), 300); }}); });
      on('addAllow', () => App.modal({title: '수당 등록', footNote: '저장 즉시 반영 · 감사 기록', body: `<div class="form">${App.fields([{name: 'allowance_type', label: '수당 종류', required: true, placeholder: '예: 직책수당'},
        {name: 'monthly_amount', label: `월 금액 (${curComp ? curComp.currency : ''})`, type: 'number', min: 0, required: true}, {name: 'valid_from', label: '시작일', type: 'date', required: true}, {name: 'valid_to', label: '종료일', type: 'date'}, {name: 'note', label: '비고', full: true}])}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/allowances`, {method: 'POST', body: App.read(m.body)}); App.toast('등록했습니다'); setTimeout(() => reload('comp'), 300); }}));
      document.querySelectorAll('[data-endallow]').forEach(x => x.onclick = () => App.modal({title: '수당 종료', body: `<div class="form">${App.fields([{name: 'valid_to', label: '종료일 (첫 미지급일)', type: 'date', required: true}])}</div>`,
        onOk: async m => { await App.api(`/api/allowances/${encodeURIComponent(x.dataset.endallow)}/end`, {method: 'POST', body: App.read(m.body)}); App.toast('종료했습니다'); setTimeout(() => reload('comp'), 300); }}));
      on('addAward', () => App.modal({title: `포상 등록 — ${b.display_name}`, footNote: '저장 즉시 반영 · 평가 시 성과 증빙자료로 참고', body: `<div class="form">${App.fields([{name: 'award_date', label: '포상일', type: 'date', required: true},
        {name: 'award_type', label: '포상 유형', required: true}, {name: 'reason', label: '포상 사유', required: true, full: true}, {name: 'related', label: '관련 성과', full: true}, {name: 'amount', label: '포상금', type: 'number', min: 0},
        {name: 'benefit', label: '기타 혜택'}, {name: 'approved_by', label: '승인자'}, {name: 'doc_link', label: '관련 문서', full: true}])}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/awards`, {method: 'POST', body: App.read(m.body)}); App.toast('등록했습니다'); setTimeout(() => reload('other'), 300); }}));
      document.querySelectorAll('[data-cancelaward]').forEach(x => x.onclick = () => App.modal({title: '포상 취소', okLabel: '취소 처리', body: `<div class="form">${App.fields([{name: 'reason', label: '취소 사유', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: async m => { await App.api(`/api/awards/${encodeURIComponent(x.dataset.cancelaward)}/cancel`, {method: 'POST', body: App.read(m.body)}); App.toast('취소했습니다'); setTimeout(() => reload('other'), 300); }}));
      on('addDisc', () => App.modal({title: `징계 · 인사상 조치 사안 등록 — ${b.display_name}`, wide: true, footNote: 'HR 관리자 전용 · 감사 기록', body: `<div class="note">단순 상담·고충·조사 중 사안은 징계 이력이 아닙니다. '확정 징계'는 조치 유형·의결일·효력일·결정권자가 있어야 합니다.</div><div class="form">${App.fields(discSpecs, {appeal_status: 'NONE', opened_date: today})}</div>`,
        onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/discipline`, {method: 'POST', body: App.read(m.body)}); App.toast('등록했습니다'); setTimeout(() => reload('other'), 300); }}));
      document.querySelectorAll('[data-editdisc]').forEach(x => x.onclick = () => { const c = d.discipline.find(r => r.case_id === x.dataset.editdisc);
        App.modal({title: '사안 변경 · 정정 · 취소', wide: true, footNote: '변경 전/후가 변경 이력으로 보존됩니다', body: `<div class="form">${App.fields([...discSpecs, {name: 'change_reason', label: '변경 사유', type: 'textarea', required: true, full: true}], c)}</div>`,
          onOk: async m => { await App.api(`/api/employees/${encodeURIComponent(id)}/discipline/${encodeURIComponent(c.case_id)}`, {method: 'PUT', body: App.read(m.body)}); App.toast('변경했습니다'); setTimeout(() => reload('other'), 300); }}); });
      document.querySelectorAll('[data-discrev]').forEach(x => x.onclick = e => { e.preventDefault(); const c = d.discipline.find(r => r.case_id === x.dataset.discrev);
        App.modal({title: '변경 이력', wide: true, okLabel: '닫기', body: T([{key: 'revision_no', label: '차수', num: 1}, {key: 'changed_at', label: '일시', render: r => E(r.changed_at.slice(0, 16).replace('T', ' '))}, {key: 'changed_by_name', label: '변경자'}, {key: 'reason', label: '사유'},
          {key: 'diff', label: '변경 내용', render: r => { const a = JSON.parse(r.before_json), z = JSON.parse(r.after_json); const lab = Object.fromEntries(discSpecs.map(f => [f.name, f.label])), opt = Object.fromEntries(discSpecs.filter(f => f.options).map(f => [f.name, Object.fromEntries(f.options)]));
            const val = (k, v) => v === null || v === undefined || v === '' ? '—' : (opt[k] && opt[k][v]) || v;
            return Object.keys(z).filter(k => a[k] !== z[k] && k in lab).map(k => `${E(lab[k])}: ${E(val(k, a[k]))} → ${E(val(k, z[k]))}`).join('<br>'); }}], c.revisions), onOk: () => {}}); });
    }
    document.querySelectorAll('.tabs button').forEach(x => x.onclick = () => show(x.dataset.t));
    wireActs();
    const ALIAS = {exits: 'history', leave: 'history', career: 'edu', rnd: 'perf', stock: 'comp', cert: 'basic'};
    let want = App.qs.get('tab'); want = ALIAS[want] || want;
    show(TABS.some(t => t[0] === want) ? want : TABS[0][0]);
    const act = App.qs.get('act');
    if (act === 'patent' && has('research.edit')) patentModal();
    else if (act && ACT[act]) ACT[act]();
  }});
})();
