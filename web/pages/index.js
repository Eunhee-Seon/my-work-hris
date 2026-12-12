/* HR Workspace: daily HR work first. Executives land on People Analytics, employees on their own record card. */
(async () => {
  let me;
  try { me = await App.api('/api/me'); } catch (e) { return; }
  if (!me.actions.includes('directory')) {
    if (me.actions.includes('analytics')) { location.replace('summary.html'); return; }
    if (me.employee_id) { location.replace('employee.html?id=' + encodeURIComponent(me.employee_id)); return; }
  }
  App.page({title: 'HR Workspace', desc: '오늘 처리할 인사 업무와 확인 필요 항목', render: async (el, {me, today}) => {
    const has = a => me.actions.includes(a);
    const [ws, act, lv] = await Promise.all([App.api('/api/workspace'), App.api('/api/employees?limit=1'), App.api('/api/employees?status=ON_LEAVE&limit=1')]);
    const in30 = new Date(today); in30.setDate(in30.getDate() + 30); const lim = in30.toISOString().slice(0, 10);
    const soon = ws.upcoming_events.filter(e => e.effective_date <= lim && e.status === 'Scheduled');
    const pend = ws.pending;
    const quick = [
      has('corehr.request') && ['hire.html', '신규 직원 등록', 'TO 연계 · 직접 등록'],
      has('directory') && ['employees.html', '임직원 조회', '검색 · 인사기록카드'],
      has('corehr.request') && ['corehr.html?new=1', '인사발령', '소속 · 직무 변경'],
      has('org.request') && ['org.html', '조직개편', '신설 · 폐지 · 조직장'],
      has('corehr.request') && ['lifecycle.html?tab=exit', '퇴사 처리', '영향 미리보기'],
      (has('cert.issue') || has('cert.request')) && ['certificates.html', '증명서 발급', '재직 · 경력'],
      (has('excel.import') || has('excel.export') || has('org.request')) && ['excel.html', 'Excel 업로드', '양식 · 검증 · 반영'],
      has('corehr.request') && ['leave.html', '휴직 · 복직', '현재 휴직자'],
    ].filter(Boolean);
    el.innerHTML = `<div class="kpis">
        <a class="kpi" href="employees.html"><b>${App.fmt(act.total)}</b><span>재직 인원 (${App.esc(today)})</span></a>
        <a class="kpi" href="employees.html?status=ON_LEAVE"><b>${App.fmt(lv.total)}</b><span>휴직 중</span></a>
        ${pend.hr_change_requests !== undefined ? `<a class="kpi" href="corehr.html"><b>${App.fmt(pend.hr_change_requests)}</b><span>인사 결재 대기</span></a>` : ''}
        <a class="kpi" href="#soon"><b>${App.fmt(soon.length)}</b><span>30일 내 입·퇴사 예정</span></a></div>
      <div class="panel"><h2>빠른 업무</h2><div class="quick">${quick.map(q => `<a href="${q[0]}">${App.esc(q[1])}<small>${App.esc(q[2])}</small></a>`).join('')}</div></div>
      <div class="grid2"><div class="panel" id="inbox"></div>
      <div><div class="panel" id="soon"><h2>30일 내 예정 (${App.esc(today)} ~ ${App.esc(lim)})</h2>
        ${App.table([{key: 'effective_date', label: '효력일'}, {key: 'event_type', label: '구분', render: r => App.esc({'Planned hire': '입사 예정', 'Planned exit': '퇴사 예정'}[r.event_type] || r.event_type)},
          {key: 'org_id', label: '조직'}, {key: 'employee_id', label: '대상', render: r => r.employee_id ? `<a href="employee.html?id=${App.esc(r.employee_id)}">${App.esc(r.employee_id)}</a>` : (r.requisition_id ? `TO ${App.esc(r.requisition_id)}` : '')}], soon, {empty: '30일 내 예정된 입·퇴사가 없습니다'})}</div>
      <div class="panel"><h2>확인 필요</h2><ul class="list-plain">
        ${pend.certificate_requests !== undefined ? `<li>증명서 검토 대기 <b>${pend.certificate_requests}</b>건<a class="r" href="certificates.html">처리</a></li>` : ''}
        ${(pend.visa_expiring_90d || []).map(v => `<li>비자 만료 임박 · <a href="employee.html?id=${App.esc(v.employee_id)}&tab=restricted">${App.esc(v.employee_id)}</a> ${App.esc(v.visa_type)} ${App.esc(v.visa_expiry)}</li>`).join('')}
        ${(pend.refund_reviews || []).length ? `<li>헤드헌팅 환급 확인 <b>${pend.refund_reviews.length}</b>건 · ${pend.refund_reviews.map(r => App.esc(r.display_name)).join(', ')}<a class="r" href="recruit_channels.html#refunds">처리</a></li>` : ''}
        ${pend.quality_open_items ? `<li>데이터 검증 경고 <b>${pend.quality_open_items.filter(q => q.status !== 'INFO').length}</b>건 · 참고 ${pend.quality_open_items.filter(q => q.status === 'INFO').length}건<a class="r" href="quality.html">보기</a></li>` : ''}
      </ul></div></div></div>`;
    if (pend.hr_change_requests !== undefined) App.requests(document.getElementById('inbox'), {me, title: '결재함 (승인 대기)'});
    else document.getElementById('inbox').innerHTML = '<h2>결재함</h2><div class="empty">결재 권한 없음</div>';
  }});
})();
