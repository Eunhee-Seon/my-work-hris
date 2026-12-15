/* 연봉조정 라운드: 대상자 목록(현재 Base·최근 평가는 기존 DB에서) -> 인상률/변경 Base 입력(서로 자동 계산) -> 인건비 시뮬레이션 -> 결재 요청 -> 승인 시 반영. */
(() => {
  const rid = App.qs.get('id');
  App.page({title: '연봉조정', crumb: [['compensation.html', '보상 관리'], '연봉조정'], render: async (el, {me}) => {
    const E = App.esc, F = App.fmt, lk = await App.api('/api/lookups');
    let r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}`);
    const TYPES = lk.comp_change_types, TN = Object.fromEntries(TYPES.map(t => [t.code, t.name_ko]));
    const edit = () => r.status === 'DRAFT' && me.actions.includes('comp.request') && r.lines;
    const dirty = new Map();
    const pctS = p => p === null || p === undefined ? '' : `${p > 0 ? '+' : ''}${F(p, 2)}%`;
    function draw() {
      document.querySelector('.phead h1').textContent = r.name;
      const s = r.simulation, t = s.total_krw;
      const q = (document.getElementById('lq') || {}).value || '', only = (document.getElementById('lonly') || {}).checked;
      const lines = (r.lines || []).filter(l => (!q || (l.employee_id + ' ' + l.display_name + ' ' + (l.org_name || '')).toLowerCase().includes(q.toLowerCase())) && (!only || l.new_base !== null || l.new_pbb_target !== null || dirty.has(l.employee_id)));
      el.innerHTML = `<a href="compensation.html" class="backlink">← 보상 관리</a>
        <div class="panel"><div class="grid2"><dl class="kv"><dt>상태</dt><dd>${App.statusTag(r.status)}${r.request ? ` <span class="muted">결재 ${E(r.request.request_id)} · ${E(App.L('status', r.request.status))}</span>` : ''}</dd>
          <dt>효력일</dt><dd>${E(r.effective_date)}</dd><dt>참고 평가</dt><dd>${r.review_year ? E(r.review_year) + '년 확정 평가' : '최근 확정 평가'} <span class="muted">(참고 표시 · 자동 반영 없음)</span></dd></dl>
          <dl class="kv"><dt>대상자</dt><dd>${F(r.n_lines)}명</dd><dt>작성</dt><dd>${E(r.created_by_name)} · ${E(r.created_at.slice(0, 10))}</dd><dt>환율</dt><dd>${r.fx_usd_krw ? `USD 1 = KRW ${F(r.fx_usd_krw)} (${E(r.fx_basis_date)} 기준)` : '<span class="blank">미입력 — 원통화별로만 집계</span>'}</dd></dl></div>
          <div class="acts" style="margin-top:10px">${edit() ? '<button id="save" class="primary">입력 저장</button><button id="xlDown">Excel 내려받기</button><button id="xlUp">Excel 업로드</button><button id="submit">결재 요청</button><button id="cancel" class="ghost">라운드 취소</button>' : ''}
            ${r.status === 'APPLIED' ? '<span class="tag t-ok">반영 완료 — 직원별 보상 이력 생성됨</span>' : ''}${r.status === 'REVIEW' ? '<span class="hint">결재 대기 중 — 승인 전에는 실제 연봉이 바뀌지 않습니다</span>' : ''}</div></div>
        ${planPanel()}
        <div class="panel"><div class="sect"><h3>인건비 시뮬레이션</h3><span class="hint">${E(s.basis)}</span></div>
          ${t ? `<div class="kpirow"><div>기존 기본연봉 총액<b>₩${F(t.base_before_krw)}</b></div><div>변경 후 총액<b>₩${F(t.base_after_krw)}</b></div><div>연간 증가액<b>₩${F(t.increase_krw)}</b></div>
            <div>증가율<b>${F(t.increase_pct, 2)}%</b></div><div>평균 / 중앙 인상률<b>${s.avg_pct === null ? '—' : F(s.avg_pct, 2) + '% / ' + F(s.median_pct, 2) + '%'}</b></div>
            <div>승인 예산 대비<b class="${t.budget_diff_krw !== null && t.budget_diff_krw < 0 ? 'neg' : ''}">${t.budget_diff_krw === null ? '예산 미입력' : (t.budget_diff_krw >= 0 ? '잔여 ₩' : '초과 ₩') + F(Math.abs(t.budget_diff_krw))}</b></div></div>
            <div class="hint">${E(t.fx_basis)} · 인상 대상 ${s.n_raised}명</div>
            <div class="kpirow rp-kpi"><div>현재 인건비 (기본+목표 PBB)<b>₩${F(t.comp_before_krw)}</b></div><div>변경 후 인건비<b>₩${F(t.comp_after_krw)}</b></div>
              <div>기본 인상 (직책+등급)<b>₩${F(t.base_raise_krw)}</b></div><div>추가 재원 배분<b>₩${F(t.extra_krw)}</b></div>
              ${t.other_raise_krw ? `<div>직접 입력·Excel<b>₩${F(t.other_raise_krw)}</b></div>` : ''}
              <div>추가 재원 잔여<b id="poolLeft" class="${s.extra_pool.remaining_krw !== null && s.extra_pool.remaining_krw < 0 ? 'neg' : ''}">${s.extra_pool.pool_krw === null ? '재원 미입력' : '₩' + F(s.extra_pool.remaining_krw)}</b></div></div>` : `<div class="warnbox">${E(s.total_note)}</div>`}
          ${App.table([{key: 'currency', label: '통화'}, {key: 'headcount', label: '대상자', num: 1}, {key: 'changed', label: '변경 입력', num: 1}, {key: 'base_before', label: '기존 Base 총액', num: 1}, {key: 'base_after', label: '변경 후 총액', num: 1},
            {key: 'increase', label: '증가액', num: 1}, {key: 'increase_pct', label: '증가율 %', num: 1, d: 2}, {key: 'pbb', label: '목표 PBB 증가', num: 1, render: x => F(x.pbb_after - x.pbb_before)}], s.by_currency)}
          <details class="fold"><summary>조직(그룹)별</summary>${App.table([{key: 'group', label: '그룹'}, {key: 'currency', label: '통화'}, {key: 'headcount', label: '인원', num: 1}, {key: 'base_before', label: '기존', num: 1}, {key: 'base_after', label: '변경 후', num: 1},
            {key: 'increase', label: '증가액', num: 1}, {key: 'increase_pct', label: '증가율 %', num: 1, d: 2}], s.by_group)}</details>
          <details class="fold" open><summary>직책별</summary>${App.table([{key: 'position', label: '직책'}, {key: 'currency', label: '통화'}, {key: 'headcount', label: '인원', num: 1},
            {key: 'base_before', label: '기존', num: 1}, {key: 'base_after', label: '변경 후', num: 1}, {key: 'extra', label: '추가 배분', num: 1}, {key: 'increase', label: '증가액', num: 1}, {key: 'increase_pct', label: '증가율 %', num: 1, d: 2}], s.by_position || [])}</details>
          <details class="fold"><summary>평가등급별</summary>${App.table([{key: 'grade', label: '등급'}, {key: 'currency', label: '통화'}, {key: 'headcount', label: '인원', num: 1}, {key: 'raised', label: '인상 입력', num: 1},
            {key: 'base_before', label: '기존', num: 1}, {key: 'base_after', label: '변경 후', num: 1}, {key: 'increase', label: '증가액', num: 1}, {key: 'increase_pct', label: '증가율 %', num: 1, d: 2}], s.by_grade || [])}</details></div>
        ${r.lines ? `<div class="panel"><div class="sect"><h3>대상자</h3><div class="acts"><input id="lq" placeholder="이름·사번·조직" value="${E(q)}" style="width:180px"><label class="hint"><input type="checkbox" id="lonly" ${only ? 'checked' : ''}> 변경 입력만</label></div></div>
          <div class="hint">기본률(%)과 추가 배분액을 넣으면 변경 후 Base = 현재 Base × (1 + 기본률) + 추가 배분액으로 계산됩니다. 평가등급으로 인상률을 자동 제안하지 않습니다. 위 '인상 기준'은 직접 입력한 값으로만 채우며, 사람별로 고칠 수 있습니다. 복수 변경 유형은 Excel로 입력할 수 있습니다.</div>
          ${App.table([{key: 'employee_id', label: '사번'}, {key: 'display_name', label: '이름', render: l => `<a href="employee.html?id=${encodeURIComponent(l.employee_id)}&tab=comp" style="white-space:nowrap">${E(l.display_name)}</a>`},
            {key: 'org_name', label: '조직'}, {key: 'final_grade', label: '최근 평가', render: l => l.review_id ? `<a href="review.html?id=${encodeURIComponent(l.review_id)}">${E(l.review_year_)} ${E(l.final_grade)}</a>` : '<span class="blank">없음</span>'},
            {key: 'position_ko', label: '직책', render: l => `<span class="nw">${E(l.position_ko)}</span>`},
            {key: 'current_base', label: '현재 Base', num: 1, render: l => `<span class="nw">${E(l.currency)} ${F(l.current_base)}</span>`},
            {key: 'current_pbb', label: '목표 PBB', num: 1}, {key: 'current_total', label: '현재 인건비', num: 1},
            {key: 'base_pct', label: '기본률 %', num: 1, render: l => edit() ? `<input class="cell" data-k="bp" data-e="${E(l.employee_id)}" value="${l.base_pct ?? ''}" inputmode="decimal" aria-label="기본 인상률" style="width:64px">` : (l.base_pct ?? '')},
            {key: 'base_raise', label: '기본 인상액', num: 1, render: l => `<span data-br="${E(l.employee_id)}">${l.base_raise === null ? '' : F(l.base_raise)}</span>`},
            {key: 'extra_amount', label: '추가 배분액', num: 1, render: l => edit() ? `<input class="cell" data-k="ex" data-e="${E(l.employee_id)}" value="${l.extra_amount ?? ''}" inputmode="numeric" aria-label="추가 배분액" style="width:110px">` : (l.extra_amount ? F(l.extra_amount) : '')},
            {key: 'new_base', label: '변경 후 Base', num: 1, render: l => `<span data-nb="${E(l.employee_id)}">${l.result_comp_id ? `<a href="compchange.html?id=${encodeURIComponent(l.result_comp_id)}">${F(l.new_base)}</a>` : (l.new_base === null ? '' : F(l.new_base))}</span>`},
            {key: 'pct', label: '총 인상률', num: 1, render: l => `<span data-pct="${E(l.employee_id)}">${pctS(l.pct)}</span>`},
            {key: 'change_types', label: '유형', render: l => edit() ? `<select data-k="type" data-e="${E(l.employee_id)}" aria-label="변경 유형"><option value="">—</option>${TYPES.map(t => `<option value="${t.code}" ${l.change_types[0] === t.code ? 'selected' : ''}>${E(t.name_ko)}</option>`).join('')}</select>${l.change_types.length > 1 ? ` +${l.change_types.length - 1}` : ''}` : l.change_types.map(c => E(TN[c] || c)).join(', ')},
            {key: 'link_review', label: '평가 근거', render: l => edit() ? (l.review_id ? `<input type="checkbox" data-k="link" data-e="${E(l.employee_id)}" ${l.link_review ? 'checked' : ''} aria-label="평가 연계">` : '') : l.link_review ? '연계' : ''},
            {key: 'comment', label: '검토 의견', render: l => edit() ? `<input data-k="comment" data-e="${E(l.employee_id)}" value="${E(l.comment || '')}" style="width:140px">` : E(l.comment || '')},
            {key: 'status', label: '상태', render: l => l.result_comp_id ? '<span class="tag t-ok">반영</span>' : (l.new_base !== null || l.new_pbb_target !== null) ? (r.status === 'APPLIED' ? '' : '<span class="tag t-warn">입력</span>') : ''}], lines, {empty: '해당 없음'})}</div>`
          : '<div class="note">대상자별 상세는 보상 담당자만 볼 수 있습니다. 위 집계만 표시합니다.</div>'}`;
      wire();
    }
    const lineOf = e => r.lines.find(l => l.employee_id === e);
    function planPanel() {
      if (!r.lines) return '';
      const pl = r.plan || {position: {}, grade_bonus: {}}, ro = !edit();
      const box = (name, val, w = 70) => ro ? `<b>${val ?? '—'}</b>` : `<input type="number" step="any" name="${name}" value="${val ?? ''}" style="width:${w}px">`;
      return `<div class="panel"><div class="sect"><h3>인상 기준</h3><span class="hint">모든 값은 이 라운드에서 직접 정하는 값입니다 (시스템 기본값 없음). 최종 기본률 = 직책 기본률 + 평가등급 가산률</span></div>
        <form id="plan" class="rp-plan">
          <div><span class="rp-l">직책 기본률 %</span>${Object.entries(r.positions).map(([k, v]) => `<label>${E(v)} ${box('p_' + k, pl.position[k])}</label>`).join('')}</div>
          <div><span class="rp-l">등급 가산률 %</span>${lk.grades.map(g => `<label>${g} ${box('g_' + g, pl.grade_bonus[g], 60)}</label>`).join('')}<span class="hint">평가 없음 = 가산 0</span></div>
          <div><span class="rp-l">추가 재원 (원)</span><label>${box('extra_pool_krw', r.extra_pool_krw, 150)}</label>
            ${ro ? '' : `<label>변경 유형 <select name="change_type">${TYPES.map(t => `<option value="${t.code}">${E(t.name_ko)}</option>`).join('')}</select></label>
            <label>적용 범위 <select name="only_blank"><option value="1">기본률이 비어 있는 대상자만</option><option value="0">전원 (기본률 덮어씀, 추가 배분액 유지)</option></select></label>`}</div>
          ${ro ? '' : '<div class="acts"><button type="button" id="planSave">기준 저장</button><button type="button" class="primary" id="planApply">기준 적용 → 사람별 기본률 채우기</button></div>'}
        </form><div class="hint">추가 재원은 아래 표의 '추가 배분액'에 사람마다 직접 입력합니다. 잔여는 위 시뮬레이션에 바로 반영되고, 재원을 넘으면 빨간색으로 표시됩니다. 직책은 효력일(미래면 오늘) 기준 조직장 이력에서 가져옵니다.</div></div>`;
    }
    function planBody(apply) {
      const v = App.read(document.getElementById('plan')), position = {}, grade_bonus = {};
      Object.keys(r.positions).forEach(k => { if (v['p_' + k] !== '') position[k] = v['p_' + k]; });
      lk.grades.forEach(g => { if (v['g_' + g] !== '') grade_bonus[g] = v['g_' + g]; });
      return {position, grade_bonus, extra_pool_krw: v.extra_pool_krw, apply, change_type: v.change_type, only_blank: v.only_blank === '1'};
    }
    function poolLeft() {
      const b = document.getElementById('poolLeft'); if (!b || r.extra_pool_krw === null || r.extra_pool_krw === undefined) return;
      const fx = {KRW: 1, USD: r.fx_usd_krw};
      let used = 0, ok = true;
      r.lines.forEach(l => { const x = dirty.get(l.employee_id), ex = x ? x.extra_amount : l.extra_amount; if (ex) { if (!fx[l.currency]) ok = false; else used += ex * fx[l.currency]; } });
      if (!ok) { b.textContent = '환율 입력 필요'; return; }
      const left = Math.round(r.extra_pool_krw - used); b.textContent = '₩' + F(left); b.classList.toggle('neg', left < 0);
    }
    function wire() {
      const lq = document.getElementById('lq'), lo = document.getElementById('lonly');
      if (lq) { lq.oninput = () => { clearTimeout(lq._t); lq._t = setTimeout(() => { const pos = lq.selectionStart; draw(); const n = document.getElementById('lq'); n.focus(); n.setSelectionRange(pos, pos); }, 250); }; lo.onchange = draw; }
      el.querySelectorAll('[data-k]').forEach(inp => inp.addEventListener(inp.type === 'checkbox' || inp.tagName === 'SELECT' ? 'change' : 'input', () => {
        const e = inp.dataset.e, l = lineOf(e), x = dirty.get(e) || {employee_id: e, change_types: l.change_types, link_review: l.link_review, comment: l.comment, base_pct: l.base_pct, extra_amount: l.extra_amount};
        const row = inp.closest('tr');
        if (inp.dataset.k === 'bp' || inp.dataset.k === 'ex') {
          const bp = row.querySelector('[data-k=bp]').value, ex = row.querySelector('[data-k=ex]').value;
          x.base_pct = bp === '' ? null : parseFloat(bp); x.extra_amount = ex === '' ? null : parseInt(ex, 10);
          const br = x.base_pct === null ? null : Math.round(l.current_base * x.base_pct / 100);
          const nb = x.base_pct === null && x.extra_amount === null ? null : l.current_base + (br || 0) + (x.extra_amount || 0);
          row.querySelector('[data-br]').textContent = br === null ? '' : F(br);
          row.querySelector('[data-nb]').textContent = nb === null ? '' : F(nb);
          row.querySelector('[data-pct]').textContent = nb === null ? '' : pctS(Math.round((nb / l.current_base - 1) * 10000) / 100);
        }
        if (inp.dataset.k === 'type') x.change_types = inp.value ? [inp.value, ...l.change_types.filter((c, i) => i > 0 && c !== inp.value)] : [];
        if (inp.dataset.k === 'link') x.link_review = inp.checked ? 1 : 0;
        if (inp.dataset.k === 'comment') x.comment = inp.value;
        dirty.set(e, x);
        if (inp.dataset.k === 'bp' || inp.dataset.k === 'ex') poolLeft();
      }));
      const on = (i, f) => { const b = document.getElementById(i); if (b) b.onclick = f; };
      on('save', save);
      on('planSave', async () => { try { r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/plan`, {method: 'PUT', body: planBody(false)}); App.toast('기준을 저장했습니다'); draw(); } catch (e) { App.toast(e.message, true); } });
      on('planApply', async () => { if (dirty.size && !(await save())) return;
        try { r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/plan`, {method: 'PUT', body: planBody(true)}); App.toast(`적용했습니다 (${r.changed}명)`); draw(); } catch (e) { App.toast(e.message, true); } });
      on('submit', async () => { if (dirty.size && !(await save())) return;
        App.modal({title: '결재 요청', okLabel: '결재 요청', body: `<div class="note">변경 입력 대상자 ${r.lines.filter(l => l.new_base !== null || l.new_pbb_target !== null).length}명 · 연간 증가액 ${r.simulation.total_krw ? '₩' + F(r.simulation.total_krw.increase_krw) : '원통화별 표 참조'}. 승인되면 효력일(${E(r.effective_date)}) 기준으로 직원별 보상 이력이 생성됩니다. 요청 후에는 수정할 수 없습니다(반려 시 초안으로 돌아옴).</div>`,
          onOk: async () => { r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/submit`, {method: 'POST'}); App.toast('결재 요청했습니다'); draw(); }}); });
      on('cancel', () => App.modal({title: '라운드 취소', okLabel: '취소 처리', body: '<div class="warnbox">초안을 취소합니다. 실제 연봉에는 영향이 없습니다.</div>', onOk: async () => { r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/cancel`, {method: 'POST'}); draw(); }}));
      on('xlDown', async () => { const blob = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/excel`); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `salary_round_${rid}.xlsx`; a.click(); });
      on('xlUp', () => { let file = null;
        const m = App.modal({title: '연봉조정표 업로드', wide: true, okLabel: '반영', footNote: '검증 → 변경 전후 확인 → 반영 · 오류가 있으면 전체 중단 · 같은 파일을 다시 올려도 중복 기록 없음',
          body: `<input type="file" accept=".xlsx" data-file> <button type="button" class="sm" data-chk>검증</button><div data-res style="margin-top:10px"></div>`,
          onOk: async m => { if (!file) { App.toast('먼저 검증하세요', true); return false; }
            const res = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/excel?commit=1`, {method: 'POST', body: await file.arrayBuffer(), headers: {'Content-Type': 'application/octet-stream'}});
            App.toast(`반영했습니다 (${res.changed}명 변경)`); r = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}`); dirty.clear(); draw(); }});
        m.body.querySelector('[data-chk]').onclick = async () => { const f = m.body.querySelector('[data-file]').files[0]; if (!f) return; const box = m.body.querySelector('[data-res]');
          try { const res = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/excel`, {method: 'POST', body: await f.arrayBuffer(), headers: {'Content-Type': 'application/octet-stream'}});
            file = res.counts.ERROR ? null : f;
            box.innerHTML = `<div class="${res.counts.ERROR ? 'errbox' : 'okmsg'}">${res.counts.ERROR ? `오류 ${res.counts.ERROR}행 — 수정 후 다시 올리세요` : '검증 통과'} · 변경 ${res.counts.UPDATE || 0} · 동일 ${res.counts.SAME || 0}</div>`
              + App.table([{key: 'row_no', label: '행', num: 1}, {key: 'employee_id', label: '사번'}, {key: 'current_base', label: '현재', num: 1}, {key: 'new_base', label: '변경 Base', num: 1}, {key: 'pct', label: '인상률', num: 1, render: x => pctS(x.pct)},
                {key: 'action', label: '처리', render: x => App.statusTag(x.action)}, {key: 'errors', label: '오류', render: x => x.errors.map(E).join('<br>')}], res.rows.filter(x => x.action !== 'SAME'), {empty: '변경 없음'}); }
          catch (e) { file = null; box.innerHTML = `<div class="errbox">${E(e.message)}</div>`; } };
      });
    }
    async function save() {
      if (!dirty.size) { App.toast('변경 없음'); return true; }
      try { const res = await App.api(`/api/comp/rounds/${encodeURIComponent(rid)}/lines`, {method: 'PUT', body: {lines: [...dirty.values()].map(x => ({employee_id: x.employee_id, base_pct: x.base_pct ?? '', extra_amount: x.extra_amount ?? '', change_types: x.change_types, link_review: x.link_review, comment: x.comment}))}});
        r = res; dirty.clear(); App.toast(`저장했습니다 (${res.changed}명)`); draw(); return true; }
      catch (e) { App.toast(e.message, true); return false; }
    }
    draw();
  }});
})();
