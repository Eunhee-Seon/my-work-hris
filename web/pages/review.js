/* 평가 상세: one employee's review for one year — period, participants, scores, comments, evidence (for reviewer judgement only),
   linked pay decisions (explicit links only), correction history. Server re-checks every section. */
(() => {
  const rid = App.qs.get('id');
  App.page({title: '평가 상세', crumb: [['performance.html', '평가 관리'], '평가 상세'], render: async (el, {me}) => {
    const r = await App.api(`/api/performance/reviews/${encodeURIComponent(rid)}`);
    const E = App.esc, T = App.table, F = App.fmt, G = App.ds.grade, open = r.status !== 'FINAL', mg = r.can_manage;
    document.title = `${r.display_name} ${r.year} 평가 · NEXORA HRIS`;
    document.querySelector('.phead h1').textContent = `${r.display_name} · ${r.year}년 평가`;
    const NEXT = {DRAFT: 'IN_REVIEW', IN_REVIEW: 'CALIBRATION', CALIBRATION: 'FINAL'};
    const ROLE = {EVALUATOR: '평가자', REVIEWER: '추가 평가 참여자', APPROVER: '최종 승인자'};
    const ETYPE = {PATENT: '특허', PUBLICATION: '논문', PROJECT: '연구과제', ACHIEVEMENT: '업무성과', AWARD: '포상'};
    const pctS = p => p === null || p === undefined ? '<span class="blank">산출 불가</span>' : `${p > 0 ? '+' : ''}${F(p, 1)}%`;
    const emp = (id, n) => `<a href="employee.html?id=${encodeURIComponent(id)}">${E(n || id)}</a>`;
    const inPeriod = r.evidence.filter(e => e.in_period), other = r.evidence.filter(e => !e.in_period);
    const FLOW = ['DRAFT', 'IN_REVIEW', 'CALIBRATION', 'FINAL'], fi = FLOW.indexOf(r.status);
    const prev = r.history.find(h => h.year === r.year - 1), nav = r.nav;
    const rate = g => g.target && g.actual !== null && g.actual !== undefined ? F(g.actual / g.target * 100, 0) + '%' : '—';
    el.innerHTML = `<div class="rv-wrap"><div class="rv-top"><a href="#" class="backlink" id="back">← 돌아가기</a>
        ${nav ? `<span class="rv-nav"><span class="hint">${r.year}년 목록 ${nav.pos} / ${nav.n}</span>
          ${nav.prev ? `<a class="btn sm" href="review.html?id=${encodeURIComponent(nav.prev)}">← 이전</a>` : '<button class="sm" disabled>← 이전</button>'}
          ${nav.next ? `<a class="btn sm" href="review.html?id=${encodeURIComponent(nav.next)}">다음 →</a>` : '<button class="sm" disabled>다음 →</button>'}</span>` : ''}</div>
      <div class="panel rv-hero">
        <div class="rv-who">
          <div class="rv-name">${emp(r.employee_id, r.display_name)} <span class="muted">${E(r.employee_id)}</span></div>
          <div class="sub">${r.snapshot.org_id ? `<a href="org.html?focus=${encodeURIComponent(r.snapshot.org_id)}&as_of=${E(r.period_end)}">${E(r.snapshot.org_name)}</a>` : '—'} · ${E(r.snapshot.job_title || '—')}
            <span class="hint">(${E(r.snapshot.source)})</span></div>
          <div class="sub">평가 기간 ${E(r.period_start)} ~ ${E(r.period_end)} · 연 1회</div>
          <ol class="rv-flow">${FLOW.map((s, i) => `<li class="${i < fi ? 'done' : i === fi ? 'cur' : ''}">${E(App.L('status', s))}</li>`).join('')}</ol>
          <div class="sub">${r.finalized_date ? `확정 ${E(r.finalized_date)}` : '확정 전'}${r.revision_no ? ` · <span class="tag t-warn">정정 ${r.revision_no}회</span>` : ''}
            · 평가자 ${r.participants.length ? r.participants.map(p => `${E(ROLE[p.role])} ${emp(p.employee_id, p.display_name)}`).join(', ') : '<span class="muted">기록 없음</span>'}
            · 평가서 ${r.doc_link && /^https?:/.test(r.doc_link) ? `<a href="${E(r.doc_link)}" target="_blank" rel="noopener">열기</a>` : r.doc_link ? `<span class="src">${E(r.doc_link)}</span>` : '<span class="muted">없음</span>'}</div>
          <div class="acts" id="ra" style="margin-top:10px"></div></div>
        <div class="rv-score">
          <div class="rv-grade"><small>종합 등급</small>${r.final_grade ? G(r.final_grade) : '<b>—</b>'}</div>
          <dl class="kv rv-kv"><dt>성과평가</dt><dd>${r.performance_score ?? '<span class="blank">미입력</span>'} <span class="muted">/ 5</span></dd>
            <dt>역량평가</dt><dd>${r.competency_score ?? '<span class="blank">미입력</span>'} <span class="muted">/ 5</span></dd>
            <dt>전년 등급</dt><dd>${prev ? `<a href="review.html?id=${encodeURIComponent(prev.review_id)}">${prev.final_grade ? G(prev.final_grade) : '진행 중'}</a>` : '<span class="muted">없음</span>'}</dd></dl></div></div>

      ${'grade_steps' in r ? gradePath() : ''}

      <div class="panel"><div class="sect"><h3>목표 및 주요 성과</h3><span class="hint">달성률 = 실적 ÷ 목표 (단순 비율, 등급 계산에 쓰지 않음)</span></div>
        ${T([{key: 'goal_name', label: '목표'}, {key: 'unit', label: '단위'}, {key: 'target', label: '목표', num: 1}, {key: 'actual', label: '실적', num: 1}, {key: '_r', label: '달성률', num: 1, render: rate}, {key: 'weight_pct', label: '가중치 %', num: 1}], r.goals, {empty: '등록된 목표 없음'})}</div>

      <div class="panel"><div class="sect"><h3>성과 증빙자료</h3><div class="acts"><a href="employee.html?id=${encodeURIComponent(r.employee_id)}&tab=perf" class="btn sm">성과자료 등록·관리</a></div></div>
        <div class="note">${E(r.evidence_note)} 제목을 누르면 상세가 열립니다. ${open ? '평가에 참고한 자료를 선택하면 확정 시점의 참조로 고정됩니다.' : '확정 당시 참조한 자료가 고정되어 있습니다.'}</div>
        <h4 style="margin:12px 0 6px">평가 대상 기간의 자료 (${inPeriod.length})</h4>${evTable(inPeriod)}
        ${other.length ? `<details class="fold"><summary>그 밖의 기간 자료 <span class="muted">(${other.length})</span></summary>${evTable(other)}</details>` : ''}</div>

      <div class="panel"><div class="sect"><h3>평가 의견</h3></div><dl class="kv">
        <dt>평가 의견</dt><dd style="white-space:pre-wrap">${E(r.comments) || '<span class="blank">—</span>'}</dd><dt>주요 강점</dt><dd style="white-space:pre-wrap">${E(r.strengths) || '<span class="blank">—</span>'}</dd>
        <dt>개선·육성 필요사항</dt><dd style="white-space:pre-wrap">${E(r.development) || '<span class="blank">—</span>'}</dd></dl></div></div>`;
    el.querySelector('.rv-wrap').insertAdjacentHTML('beforeend', `
      ${'comp_links' in r || 'bonus' in r ? `<div class="panel"><div class="sect"><h3>연계 보상 결정</h3><span class="hint">이 평가를 근거로 명시한 기록만 표시합니다</span></div>
        ${'comp_links' in r ? T([{key: 'valid_from', label: '보상 효력일'}, {key: 'reflect', label: '반영연도', render: c => E(c.valid_from.slice(0, 4))}, {key: 'prev_base', label: '변경 전', num: 1},
          {key: 'annual_base', label: '변경 후', num: 1, render: c => `<a href="compchange.html?id=${encodeURIComponent(c.comp_id)}">${F(c.annual_base)}</a>`}, {key: 'pct', label: '인상률', num: 1, render: c => `<a href="compchange.html?id=${encodeURIComponent(c.comp_id)}">${pctS(c.pct)}</a>`},
          {key: 'types', label: '변경 유형', render: c => c.detail ? c.detail.type_names.map(E).join(', ') : ''}], r.comp_links, {empty: r.status === 'FINAL' ? '이 평가에 연결된 연봉 변경 없음 (미연계)' : '평가 진행 중 — 미확정'}) : ''}
        ${'bonus' in r ? `<h4 style="margin:12px 0 6px">PBB 지급</h4>` + T([{key: 'target_amount', label: '목표 PBB', num: 1, render: x => x.target_amount ? F(x.target_amount) : '<span class="blank">미확인</span>'}, {key: 'amount', label: '확정 지급액', num: 1},
          {key: 'rate_pct', label: '지급률', num: 1, render: x => x.rate_pct === null ? '—' : F(x.rate_pct, 1) + '%'}, {key: 'currency', label: '통화'}, {key: 'paid_date', label: '지급일', render: x => E(x.paid_date || x.planned_date || '')},
          {key: 'payment_status', label: '상태', render: x => App.statusTag(x.payment_status)}], r.bonus, {empty: '지급 기록 없음'}) : ''}</div>` : ''}
      <div class="panel"><div class="sect"><h3>과거 평가 이력</h3></div>
        ${T([{key: 'year', label: '연도'}, {key: 'final_grade', label: '등급', render: h => h.review_id === r.review_id ? `${h.final_grade ? G(h.final_grade) : '진행 중'} (현재 화면)` : `<a href="review.html?id=${encodeURIComponent(h.review_id)}">${h.final_grade ? G(h.final_grade) : '진행 중'}</a>`},
          {key: 'status', label: '상태', render: h => App.statusTag(h.status)}, {key: 'finalized_date', label: '확정일'}], r.history)}
        ${r.revisions.length ? `<h4 style="margin:12px 0 6px">확정 후 정정 이력</h4>` + T([{key: 'revision_no', label: '차수', num: 1}, {key: 'approved_at', label: '일시', render: x => E(x.approved_at.slice(0, 16).replace('T', ' '))},
          {key: 'g', label: '등급 변경', render: x => App.ds.gradeChange(JSON.parse(x.before_json).final_grade, JSON.parse(x.after_json).final_grade)}, {key: 'reason', label: '사유'}, {key: 'approved_by_name', label: '처리자'}], r.revisions) : ''}</div>`);
    el.querySelectorAll('[data-evd]').forEach(a => a.onclick = e => { e.preventDefault(); evModal(r.evidence[+a.dataset.evd]); });
    function gradePath() {
      const ST = {SELF: '본인 평가', LEADER: '조직장 평가', CALIBRATION: '캘리브레이션', FINAL: '확정'};
      const lab = x => x.stage === 'CALIBRATION' ? `${x.round_no}차 캘리브레이션` : ST[x.stage];
      const key = x => x.stage === 'CALIBRATION' ? 'C' + x.round_no : x.stage;
      const last = {}, hist = {};             // latest entry per stage/round = the path; earlier values = corrections (all kept in the log)
      r.grade_steps.forEach(x => { const k = key(x); (hist[k] = hist[k] || []).push(x); last[k] = x; });
      const path = ['SELF', 'LEADER', ...Object.keys(last).filter(k => k[0] === 'C'), 'FINAL'].map(k => last[k] || (k === 'FINAL' && r.final_grade ? {stage: 'FINAL', grade: r.final_grade, legacy: 1} : {stage: k, none: 1}));
      const prevG = i => path.slice(0, i).reverse().find(p => p.grade)?.grade;
      return `<div class="panel"><div class="sect"><h3>등급 결정 과정</h3><span class="hint">본인 → 조직장 → 캘리브레이션(차수별) → 확정 · 수정도 모두 기록 · 평가 대상자 본인에게는 표시하지 않음</span></div>
        <ol class="gp">${path.map((x, i) => { const pg = prevG(i), ch = x.grade && pg && pg !== x.grade;
          return `<li class="${x.none ? 'none' : ''}"><small>${E(x.none ? ST[x.stage] : lab(x))}</small><b>${x.none ? '—' : x.grade ? G(x.grade, {draft: x.stage !== 'FINAL'}) : '삭제'}</b>
            ${ch ? `<span class="gp-ch">변경 ${App.ds.gradeChange(pg, x.grade)}</span>` : ''}
            <span class="hint">${x.none ? '기록 없음' : x.legacy ? '원천 데이터 (과정 기록 없음)' : `${E(x.entered_at.slice(0, 10))} · ${E(x.entered_by_name)}`}</span>
            ${x.note ? `<span class="hint">사유: ${E(x.note)}</span>` : ''}
            ${!x.none && hist[key(x)] && hist[key(x)].length > 1 ? `<span class="hint">수정 ${hist[key(x)].length - 1}회 · 이전 ${hist[key(x)].slice(0, -1).map(h => E(h.grade || '—')).join(' → ')}</span>` : ''}</li>`; }).join('')}</ol>
        ${r.grade_steps.length ? `<details class="fold"><summary>입력 기록 전체 <span class="muted">(${r.grade_steps.length})</span></summary>` +
          T([{key: 'entered_at', label: '일시', render: x => E(x.entered_at.slice(0, 16).replace('T', ' '))}, {key: 'stage', label: '단계', render: (x, i) => E(lab(x)) + (r.grade_steps.slice(0, r.grade_steps.indexOf(x)).some(p => key(p) === key(x)) ? ' <span class="tag t-warn">수정</span>' : '')},
            {key: 'grade', label: '등급', render: x => x.grade ? G(x.grade, {draft: x.stage !== 'FINAL'}) : '삭제'}, {key: 'note', label: '사유'}, {key: 'entered_by_name', label: '입력자'}], r.grade_steps) + '</details>'
          : '<div class="hint">이 평가에는 단계별 입력 기록이 없습니다 (이 기능 도입 전 데이터).</div>'}</div>`;
    }
    function evModal(x) {
      App.modal({title: x.title, cancelLabel: '닫기', body: `<dl class="kv">
        <dt>유형</dt><dd>${E(x.subtype || ETYPE[x.type])}</dd><dt>일자</dt><dd>${x.dates.map(d => `${E(d[0])} ${E(d[1])}`).join(' · ')}</dd>
        <dt>상태</dt><dd>${E(x.status || '—')}</dd><dt>이 직원의 역할</dt><dd>${E(x.role || '—')}</dd>
        <dt>참여자</dt><dd>${x.members.map(m => emp(m.employee_id, m.name)).join(', ') || '—'}</dd>
        ${x.description ? `<dt>설명</dt><dd style="white-space:pre-wrap">${E(x.description)}</dd>` : ''}${x.note ? `<dt>메모</dt><dd style="white-space:pre-wrap">${E(x.note)}</dd>` : ''}
        <dt>문서</dt><dd>${x.link && /^https?:/.test(x.link) ? `<a href="${E(x.link)}" target="_blank" rel="noopener">외부 문서 열기</a>` : x.link ? `<span class="src">${E(x.link)}</span> <span class="hint">문서 관리 시스템 번호 (링크 아님)</span>` : '<span class="muted">없음</span>'}</dd>
        <dt>평가 참조</dt><dd>${x.linked ? '참조됨' : '참조 안 함'}</dd></dl>`});
    }
    function evTable(rows) {
      return T([{key: 'type', label: '유형', render: e => `<span class="tag t-mute">${E(e.subtype || ETYPE[e.type])}</span>`}, {key: 'title', label: '제목', render: e => `<a href="#" data-evd="${r.evidence.indexOf(e)}">${E(e.title)}</a>`},
        {key: 'dates', label: '일자', render: e => e.dates.map(x => `${E(x[0])} ${E(x[1])}`).join('<br>')}, {key: 'status', label: '상태'}, {key: 'role', label: '참여 역할'},
        {key: 'linked', label: '평가 참조', render: e => mg && open ? `<label><input type="checkbox" data-ev="${E(e.type)}|${E(e.id)}" ${e.linked ? 'checked' : ''}> 참조</label>` : e.linked ? '<span class="tag t-acc">참조됨</span>' : ''}], rows, {empty: '없음'});
    }
    document.getElementById('back').onclick = e => { e.preventDefault(); App.back(`employee.html?id=${encodeURIComponent(r.employee_id)}&tab=perf`); };
    el.querySelectorAll('[data-ev]').forEach(cb => cb.onchange = async () => {
      const [t, i] = cb.dataset.ev.split('|');
      try { await App.api(`/api/performance/reviews/${encodeURIComponent(rid)}/evidence`, {method: 'POST', body: {evidence_type: t, evidence_id: i, unlink: !cb.checked}}); App.toast(cb.checked ? '평가 참조로 연결했습니다' : '참조를 해제했습니다'); }
      catch (e) { cb.checked = !cb.checked; App.toast(e.message, true); }
    });
    const ra = document.getElementById('ra');
    if (mg && open) {
      ra.innerHTML = `<button id="edit">평가 결과 입력</button><button class="primary" id="next">${NEXT[r.status] === 'FINAL' ? '평가 확정' : '다음 단계로 (' + App.L('status', NEXT[r.status]) + ')'}</button>`;
      document.getElementById('edit').onclick = () => {
        const parts = r.participants.map(p => ({...p}));
        const m = App.modal({title: `평가 결과 입력 — ${r.display_name} ${r.year}`, wide: true, footNote: '저장 즉시 반영 · 감사 기록 · 확정 전까지 수정 가능',
          body: `<div class="form">${App.fields([{name: 'performance_score', label: '성과평가 (1–5)', type: 'select', options: ['1', '2', '3', '4', '5'], blank: '미입력'}, {name: 'competency_score', label: '역량평가 (1–5)', type: 'select', options: ['1', '2', '3', '4', '5'], blank: '미입력'},
            {name: 'comments', label: '평가 의견', type: 'textarea', full: true}, {name: 'strengths', label: '주요 강점', type: 'textarea', full: true}, {name: 'development', label: '개선·육성 필요사항', type: 'textarea', full: true},
            {name: 'doc_link', label: '평가서 참조 링크', full: true}, {name: 'pp', label: '평가 참여자 추가', type: 'employee'}, {name: 'prole', label: '역할', type: 'select', blank: false, options: Object.entries(ROLE)}],
            {...r, performance_score: r.performance_score ? String(r.performance_score) : '', competency_score: r.competency_score ? String(r.competency_score) : ''})}</div>
            <div class="field full" style="margin-top:8px">평가자 · 참여자<div class="chips" data-parts></div></div>`,
          onOk: async m => { const v = App.read(m.body); delete v.pp; delete v.prole;
            await App.api(`/api/performance/reviews/${encodeURIComponent(rid)}`, {method: 'PUT', body: {...v, participants: parts.map(p => ({employee_id: p.employee_id, role: p.role}))}});
            App.toast('저장했습니다'); setTimeout(() => location.reload(), 300); }});
        const draw = () => { m.body.querySelector('[data-parts]').innerHTML = parts.map((p, i) => `<span class="chip">${E(ROLE[p.role])} · ${E(p.display_name || p.employee_id)} <button type="button" data-rm="${i}" aria-label="제거">✕</button></span>`).join('') || '<span class="muted">없음</span>';
          m.body.querySelectorAll('[data-rm]').forEach(x => x.onclick = () => { parts.splice(+x.dataset.rm, 1); draw(); }); };
        draw();
        const hid = m.body.querySelector('input[name=pp]');
        hid.addEventListener('change', () => { const lab = hid.parentElement.querySelector('[data-label]'), role = m.body.querySelector('select[name=prole]').value;
          if (hid.value && !parts.some(p => p.employee_id === hid.value && p.role === role)) parts.push({employee_id: hid.value, display_name: lab.value, role}); hid.value = ''; lab.value = ''; draw(); });
      };
      document.getElementById('next').onclick = () => {
        const to = NEXT[r.status];
        if (to !== 'FINAL') return App.api(`/api/performance/reviews/${encodeURIComponent(rid)}/transition`, {method: 'POST', body: {to}}).then(() => location.reload(), e => App.toast(e.message, true));
        App.modal({title: '평가 확정', okLabel: '확정', footNote: '확정 후에는 잠기며, 등급 변경은 정정 절차(사유·이력)로만 가능합니다',
          body: `<div class="note">평가 당시 소속·직무(${E(r.snapshot.org_name || '—')} · ${E(r.snapshot.job_title || '—')})와 참조 성과자료가 확정 시점으로 고정됩니다. 확정된 등급으로 인상률·PBB를 자동 결정하지 않습니다.</div>
            <div class="form">${App.fields([{name: 'final_grade', label: '최종 평가등급', type: 'select', required: true, options: r.grades}])}</div>`,
          onOk: async m => { await App.api(`/api/performance/reviews/${encodeURIComponent(rid)}/transition`, {method: 'POST', body: {to: 'FINAL', ...App.read(m.body)}}); App.toast('평가를 확정했습니다'); setTimeout(() => location.reload(), 300); }});
      };
    } else if (mg && r.status === 'FINAL') {
      ra.innerHTML = '<button id="corr">등급 정정</button>';
      document.getElementById('corr').onclick = () => App.modal({title: '확정 평가 정정', okLabel: '정정', footNote: '정정 전/후가 정정 이력으로 보존됩니다',
        body: `<div class="form">${App.fields([{name: 'final_grade', label: '정정 등급', type: 'select', required: true, options: r.grades}, {name: 'reason', label: '정정 사유', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: async m => { await App.api(`/api/performance/reviews/${encodeURIComponent(rid)}/correction`, {method: 'POST', body: App.read(m.body)}); App.toast('정정했습니다'); setTimeout(() => location.reload(), 300); }});
    }
  }});
})();
