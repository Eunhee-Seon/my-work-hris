/* 신규 입사 등록 마법사: 경로(TO / 직접) -> 기본정보 -> 소속·직무 -> 학력·경력(선택) -> 보상·제한정보 -> 확인(영향 미리보기) -> 결재 요청. 사번은 승인 시 서버 발급. */
App.page({title: '신규 직원 등록', crumb: [['lifecycle.html', '입퇴사 관리'], '신규 직원 등록'], desc: '사번은 승인 후 자동 발급됩니다. 선택 항목은 입사 후 인사기록카드에서 보완할 수 있습니다.',
  render: async (el, {me, today}) => {
    const E = App.esc;
    if (!me.actions.includes('corehr.request')) { el.innerHTML = '<div class="errbox">신규 직원 등록 권한이 없습니다.</div>'; return; }
    const [lk, tos] = await Promise.all([App.api('/api/lookups'), App.api('/api/recruiting/requisitions?status=Accepted').catch(() => [])]);
    const orgs = await App.orgList();
    const orgName = id => (orgs.find(o => o.org_id === id) || {}).org_name || id;
    const S = {source: App.qs.get('to') ? 'TO' : 'TO', requisition_id: App.qs.get('to') || '', education: [], career: [], restricted: {}};
    const canRestricted = me.actions.includes('restricted.edit');
    const STEPS = ['등록 경로', '기본정보', '소속·직무·근무지', '학력·경력 (선택)', '보상' + (canRestricted ? '·제한정보' : ''), '확인·요청'];
    let step = 0;
    const to = () => tos.find(t => t.requisition_id === S.requisition_id);
    function body() {
      if (step === 0) return `<div class="form"><div class="field full">등록 경로 <span class="req">*</span>
          <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input type="radio" name="source" value="TO" ${S.source === 'TO' ? 'checked' : ''}> 채용 TO 연계 (오퍼 수락 완료 TO)</label>
          <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input type="radio" name="source" value="DIRECT" ${S.source === 'DIRECT' ? 'checked' : ''}> HR 직접 등록 (TO 없음 — 사유 필수, 승인 이력 관리)</label></div></div>
        <div id="srcbox" style="margin-top:12px"></div>`;
      if (step === 1) return `<div class="form">${App.fields([{name: 'display_name', label: '이름', required: true}, {name: 'name_en', label: '영문명'},
          {name: 'nationality', label: '국적', type: 'select', required: true, options: lk.nationalities}, {name: 'employment_type', label: '고용형태', type: 'select', required: true, blank: false, options: lk.employment_types.map(x => [x, App.L('emp', x)])},
          {name: 'hire_date', label: '입사일', type: 'date', required: true, hint: S.source === 'TO' && to() ? `TO 예정 입사일 ${to().expected_start_date || ''}` : ''}], {employment_type: 'Regular', hire_date: S.source === 'TO' && to() ? to().expected_start_date : '', ...S})}</div>`;
      if (step === 2) {
        if (S.source === 'TO') { const t = to();
          return `<div class="note">TO 기준으로 소속이 정해집니다: <b>${E(orgName(t.org_id))}</b> · ${E(t.job_title)} · ${E(App.L('country', t.work_country))}</div><div class="form">${App.fields([
            {name: 'job_title', label: '직무 (TO와 다를 때만)', type: 'select', options: lk.job_titles, blank: `TO 직무 유지 (${t.job_title})`},
            {name: 'office', label: '근무지', type: 'select', required: true, options: lk.offices.filter(o => o.startsWith(t.work_country + '-'))}], S)}</div>`; }
        return `<div class="form">${App.fields([{name: 'org_id', label: '소속 조직', type: 'org', required: true, display: S.org_id ? orgName(S.org_id) : ''},
          {name: 'job_title', label: '직무', type: 'select', required: true, options: lk.job_titles}, {name: 'work_country', label: '근무국가', type: 'select', required: true, options: lk.countries.map(c => [c, App.L('country', c)])},
          {name: 'office', label: '근무지', type: 'select', required: true, options: lk.offices}], S)}</div>`;
      }
      if (step === 3) return `<div class="sect"><h3>학력</h3><div class="acts"><button type="button" class="sm" data-addrow="education">+ 학력</button></div></div><div id="edu"></div>
        <div class="sect"><h3>이전 경력</h3><div class="acts"><button type="button" class="sm" data-addrow="career">+ 경력</button></div></div><div id="car"></div>
        <div class="hint">없거나 확인 전이면 건너뛰고 입사 후 인사기록카드에서 추가해도 됩니다. 학교·회사는 가상 코드로 입력합니다.</div>`;
      if (step === 4) { const cty = S.source === 'TO' ? to().work_country : S.work_country; const cur = lk.currencies[cty];
        return `<div class="note">통화는 근무국가(${E(App.L('country', cty))}) 기준 <b>${E(cur)}</b>. 연 기본급에는 주 12시간 한도 고정 OT가 포함됩니다.</div><div class="form">${App.fields([
          {name: 'annual_base', label: `연 기본급 (${cur})`, type: 'number', min: 0, required: true}, {name: 'annual_pbb_target', label: `목표 PBB (${cur})`, type: 'number', min: 0}], S)}</div>
          ${canRestricted ? `<div class="sect"><h3>제한정보 (선택)</h3></div><div class="form">${App.fields([{name: 'r_visa_type', label: 'VISA 종류', hint: '없으면 비움'}, {name: 'r_visa_expiry', label: 'VISA 만료일', type: 'date'},
            {name: 'r_emergency_contact_name', label: '비상연락처 이름'}, {name: 'r_emergency_contact_number', label: '비상연락처 번호'}, {name: 'r_emergency_relationship', label: '관계'}],
            Object.fromEntries(Object.entries(S.restricted).map(([k, v]) => ['r_' + k, v])))}</div>` : '<div class="hint">제한정보(VISA·비상연락)는 HR 관리자가 입사 후 입력합니다.</div>'}`; }
      const t = to();
      return `<dl class="kv"><dt>등록 경로</dt><dd>${S.source === 'TO' ? `채용 TO ${E(S.requisition_id)}` : `직접 등록 — ${E(S.direct_reason)}`}</dd><dt>이름</dt><dd>${E(S.display_name)} ${E(S.name_en || '')}</dd>
        <dt>입사일</dt><dd>${E(S.hire_date)}</dd><dt>소속</dt><dd>${E(orgName(S.source === 'TO' ? t.org_id : S.org_id))}</dd><dt>직무</dt><dd>${E(S.job_title || (t && t.job_title))}</dd><dt>근무지</dt><dd>${E(S.office)}</dd>
        <dt>보상</dt><dd>${App.fmt(+S.annual_base)} / 목표 PBB ${App.fmt(+(S.annual_pbb_target || 0))}</dd><dt>학력·경력</dt><dd>${S.education.length}건 · ${S.career.length}건</dd></dl><div id="impact" style="margin-top:12px"><div class="hint">확인 중…</div></div>`;
    }
    const payload = () => { const t = to(); const p = {...S};
      if (S.source === 'TO') { p.requisition_id = t.requisition_id; delete p.org_id; delete p.work_country; } else delete p.requisition_id;
      p.currency = lk.currencies[S.source === 'TO' ? t.work_country : S.work_country];
      if (!Object.values(S.restricted).some(Boolean)) delete p.restricted;
      return p; };
    function rowsTable(kind) {
      const box = document.getElementById(kind === 'education' ? 'edu' : 'car'), list = S[kind];
      box.innerHTML = list.length ? App.table(kind === 'education'
        ? [{key: 'degree', label: '학위', render: r => E(App.L('degree', r.degree))}, {key: 'school_code', label: '학교'}, {key: 'major', label: '전공'}, {key: 'lab_name', label: '연구실'}, {key: 'start_date', label: '입학'}, {key: 'end_date', label: '졸업'}, {key: 'x', label: '', render: (r) => `<button class="ghost sm" data-rm="${kind}:${list.indexOf(r)}">삭제</button>`}]
        : [{key: 'company_code', label: '회사'}, {key: 'job_family', label: '직군'}, {key: 'start_date', label: '시작'}, {key: 'end_date', label: '종료'}, {key: 'x', label: '', render: (r) => `<button class="ghost sm" data-rm="${kind}:${list.indexOf(r)}">삭제</button>`}], list) : '<div class="empty">없음</div>';
      box.querySelectorAll('[data-rm]').forEach(bn => bn.onclick = () => { const [k, i] = bn.dataset.rm.split(':'); S[k].splice(+i, 1); rowsTable(k); });
    }
    function draw() {
      el.innerHTML = `<div class="steps">${STEPS.map((s, i) => `<div class="${i === step ? 'on' : i < step ? 'done' : ''}"><i>${i < step ? '✓' : i + 1}</i>${E(s)}</div>`).join('')}</div>
        <div class="panel"><div id="wbody">${body()}</div><div id="wmsg"></div>
        <div style="display:flex;gap:8px;margin-top:16px;border-top:1px solid var(--border);padding-top:12px">${step ? '<button id="prev">이전</button>' : '<a class="btn" href="lifecycle.html">취소</a>'}
        <span style="flex:1"></span>${step < STEPS.length - 1 ? `<button class="primary" id="next">다음</button>` : '<button class="primary" id="submit">결재 요청</button>'}</div></div>`;
      App.attachPickers(el);
      const wb = document.getElementById('wbody');
      if (step === 0) {
        const src = () => { S.source = wb.querySelector('[name=source]:checked').value;
          document.getElementById('srcbox').innerHTML = S.source === 'TO'
            ? (tos.length ? App.table([{key: 'pick', label: '', render: r => `<input type="radio" name="to" value="${E(r.requisition_id)}" ${S.requisition_id === r.requisition_id ? 'checked' : ''} aria-label="선택">`},
                {key: 'requisition_id', label: 'TO'}, {key: 'org_id', label: '조직', render: r => E(orgName(r.org_id))}, {key: 'job_title', label: '직무'}, {key: 'work_country', label: '국가', render: r => E(App.L('country', r.work_country))}, {key: 'expected_start_date', label: '예정 입사일'}], tos)
              : '<div class="empty">오퍼 수락 완료(Accepted) TO가 없습니다. 직접 등록을 선택하세요.</div>')
            : `<div class="form">${App.fields([{name: 'direct_reason', label: '직접 등록 사유', type: 'textarea', required: true, full: true, hint: '예: 경영진 직접 영입, 계열사 전입 등. 승인자에게 표시됩니다'}], S)}</div>`;
          document.querySelectorAll('[name=to]').forEach(r => r.onchange = () => { S.requisition_id = r.value; });
          document.querySelectorAll('#srcbox tr').forEach(tr => tr.onclick = () => { const r = tr.querySelector('[name=to]'); if (r) { r.checked = true; S.requisition_id = r.value; } }); };
        wb.querySelectorAll('[name=source]').forEach(r => r.onchange = src); src();
      }
      if (step === 3) { rowsTable('education'); rowsTable('career');
        wb.querySelectorAll('[data-addrow]').forEach(bn => bn.onclick = () => { const kind = bn.dataset.addrow;
          const specs = kind === 'education' ? [{name: 'degree', label: '학위', type: 'select', required: true, options: lk.degrees.map(x => [x, App.L('degree', x)])}, {name: 'school_code', label: '학교 (가상 코드)', required: true}, {name: 'major', label: '전공', required: true}, {name: 'lab_name', label: '연구실'}, {name: 'start_date', label: '입학일', type: 'date', required: true}, {name: 'end_date', label: '졸업일', type: 'date', required: true}]
            : [{name: 'company_code', label: '회사 (가상 코드)', required: true}, {name: 'job_family', label: '직군', required: true}, {name: 'start_date', label: '시작일', type: 'date', required: true}, {name: 'end_date', label: '종료일', type: 'date', required: true}];
          App.modal({title: kind === 'education' ? '학력 추가' : '경력 추가', okLabel: '추가', body: `<div class="form">${App.fields(specs)}</div>`, onOk: async m => { const v = App.read(m.body); if (v.end_date <= v.start_date) throw new Error('종료일은 시작일 이후'); S[kind].push(v); rowsTable(kind); }}); }); }
      if (step === 5) App.api('/api/corehr/preview', {method: 'POST', body: {type: 'HIRE', payload: payload()}}).then(pv => { document.getElementById('impact').innerHTML = App.impactHtml(pv); document.getElementById('submit').disabled = !pv.ok; })
        .catch(e => { document.getElementById('impact').innerHTML = `<div class="errbox">${E(e.message)}</div>`; });
      const prev = document.getElementById('prev'); if (prev) prev.onclick = () => { collect(); step--; draw(); };
      const next = document.getElementById('next'); if (next) next.onclick = () => { if (!validate()) return; collect(); step++; draw(); };
      const sub = document.getElementById('submit'); if (sub) sub.onclick = async () => { sub.disabled = true;
        try { const r = await App.api('/api/corehr/requests', {method: 'POST', body: {type: 'HIRE', payload: payload()}});
          el.innerHTML = `<div class="panel"><h2>결재 요청 완료</h2><p>${E(S.display_name)} 입사 등록을 요청했습니다. 다른 승인자가 승인하면 사번이 발급되고 임직원 목록에 나타납니다.</p>
            <div style="display:flex;gap:8px"><a class="btn primary" href="lifecycle.html">입퇴사 관리로</a><a class="btn" href="hire.html">다른 직원 등록</a></div>${App.dev(r.request_id, '요청 번호')}</div>`; }
        catch (e) { document.getElementById('wmsg').innerHTML = `<div class="errbox">${E(e.message)}</div>`; sub.disabled = false; } };
    }
    function collect() {
      const wb = document.getElementById('wbody'); const v = App.read(wb);
      for (const [k, x] of Object.entries(v)) { if (k === 'source' || k === 'to' || k === 'inv') continue; if (k.startsWith('r_')) S.restricted[k.slice(2)] = x; else S[k] = x; }
      const sel = wb.querySelector('[name=source]:checked'); if (sel) S.source = sel.value;
    }
    function validate() {
      const wb = document.getElementById('wbody'); wb.querySelectorAll('.field').forEach(f => { f.classList.remove('invalid'); const e = f.querySelector('.ferr'); if (e) e.textContent = ''; });
      document.getElementById('wmsg').innerHTML = '';
      if (step === 0 && wb.querySelector('[name=source]:checked').value === 'TO' && !S.requisition_id) { document.getElementById('wmsg').innerHTML = '<div class="errbox">TO를 선택하세요.</div>'; return false; }
      let ok = true;
      wb.querySelectorAll('[required]').forEach(i => { if (!i.value.trim()) { ok = false; const f = i.closest('.field'); f.classList.add('invalid'); f.querySelector('.ferr').textContent = '필수 입력'; } });
      wb.querySelectorAll('.picker').forEach(p => { if (!p.querySelector('input[type=hidden]').value) { ok = false; const f = p.closest('.field'); f.classList.add('invalid'); f.querySelector('.ferr').textContent = '목록에서 선택'; } });
      if (step === 2 && S.source === 'DIRECT') { const v = App.read(wb); if (v.office && v.work_country && !v.office.startsWith(v.work_country + '-')) { ok = false; document.getElementById('wmsg').innerHTML = '<div class="errbox">근무지가 근무국가와 맞지 않습니다.</div>'; } }
      return ok;
    }
    draw();
  }});
