/* 보상 변경 상세: one compensation_history row — before/after, raise, change types & reasons, approval, linked review, salary round. */
(() => {
  const cid = App.qs.get('id');
  App.page({title: '보상 변경 상세', crumb: [['compensation.html', '보상 관리'], '보상 변경 상세'], render: async (el) => {
    const c = await App.api(`/api/comp/changes/${encodeURIComponent(cid)}`);
    const E = App.esc, F = App.fmt, d = c.detail || {};
    document.querySelector('.phead h1').textContent = `${c.display_name} · ${c.kind === 'HIRE' ? '입사 처우' : '보상 변경'} ${c.valid_from}`;
    const pct = c.pct === null || c.pct === undefined ? `<span class="blank">${E(c.pct_note || '—')}</span>` : `${c.pct > 0 ? '+' : ''}${F(c.pct, 2)}%`;
    const ra = d.reason_amounts ? Object.entries(d.reason_amounts).map(([k, v]) => `${E((d.type_names || [])[d.change_types.indexOf(k)] || k)} ${F(v)}`).join(' · ') : null;
    el.innerHTML = `<a href="#" class="backlink" id="back">← 돌아가기</a>
      <div class="panel"><div class="kpirow"><div>변경 전 기본연봉<b>${c.prev_base === null ? '—' : E(c.prev_currency) + ' ' + F(c.prev_base)}</b></div><div>변경 후 기본연봉<b>${E(c.currency)} ${F(c.annual_base)}</b></div>
        <div>인상액<b>${c.delta === null ? '—' : F(c.delta)}</b></div><div>인상률<b>${pct}</b></div><div>목표 PBB<b>${F(c.annual_pbb_target)}</b></div></div>
        <div class="grid2"><dl class="kv"><dt>직원</dt><dd><a href="employee.html?id=${encodeURIComponent(c.employee_id)}&tab=comp">${E(c.display_name)}</a> <span class="muted">${E(c.employee_id)}</span></dd>
          <dt>효력일</dt><dd>${E(c.valid_from)}${c.valid_to ? ` ~ ${E(c.valid_to)} 전일` : ' ~ 현재'}</dd><dt>변경 유형</dt><dd>${c.kind === 'HIRE' ? '입사 처우' : d.type_names ? d.type_names.map(E).join(', ') : '<span class="blank">미확인</span>'}</dd>
          <dt>사유별 금액</dt><dd>${ra || '<span class="blank">입력 없음 (확인된 경우에만 입력)</span>'}</dd><dt>변경 사유</dt><dd style="white-space:pre-wrap">${E(d.reason) || '<span class="blank">—</span>'}</dd></dl>
        <dl class="kv"><dt>근거 평가</dt><dd>${c.review_link ? (c.review_link.hidden ? '<span class="blank">연결됨 (열람 권한 없음)</span>' : `<a href="review.html?id=${encodeURIComponent(c.review_link.review_id)}">${E(c.review_link.year)}년 평가 ${E(c.review_link.final_grade)}</a>`) : `<span class="blank">${c.kind === 'HIRE' ? '해당 없음' : c.detail ? '평가 연계 없음 (다른 사유로 변경)' : '미확인'}</span>`}</dd>
          <dt>연봉조정</dt><dd>${c.round ? `<a href="round.html?id=${encodeURIComponent(c.round.round_id)}">${E(c.round.name)}</a>` : '<span class="blank">개별 변경</span>'}</dd>
          <dt>요청 · 승인</dt><dd>${c.detail ? `${E(c.requested_by_name || '—')} → ${E(c.approved_by_name || '—')} <span class="muted">${E(d.request_id || '')}</span>` : '<span class="blank">기록 없음</span>'}</dd>
          <dt>관련 문서</dt><dd>${d.doc_link ? `<a href="${E(d.doc_link)}" target="_blank" rel="noopener">열기</a>` : '<span class="blank">없음</span>'}</dd></dl></div>
        ${c.note ? `<div class="note">${E(c.note)}</div>` : ''}
        <div class="hint">기본연봉에는 주 12시간 한도 고정 OT가 포함되어 있습니다. 기존 이력을 덮어쓰지 않고 효력일 기준으로 새 이력을 추가합니다.</div></div>`;
    document.getElementById('back').onclick = e => { e.preventDefault(); App.back(`employee.html?id=${encodeURIComponent(c.employee_id)}&tab=comp`); };
  }});
})();
