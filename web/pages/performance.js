/* 평가 관리: 연도별 전사 평가 목록 (진행 중 / 확정 구분). 이름 -> 인사기록카드, 등급 -> 해당 평가 상세. 과거 평가는 평가 당시 소속으로 표시.
   ds 레이아웃: 검색(필터 바) · 현황(통계 카드 + 완료율 + 등급 분포) · 대상자 표(정렬, 머리·사번·이름 고정) · 일괄 작업 메뉴. 평가·확정 로직은 서버 그대로. */
App.page({title: '평가 관리', crumb: ['평가 관리'], desc: '평가연도별 대상자 · 진행 상태 · 결과. 등급을 누르면 해당 평가 상세로 이동합니다',
  render: async (el, {me, today}) => {
    const E = App.esc, F = App.fmt, qs = App.qs, D = App.ds, mg = me.actions.includes('performance.manage');
    const bulk = mg && me.actions.includes('excel.import');
    const first = await App.api(`/api/performance/list?year=${qs.get('year') || today.slice(0, 4)}`);
    const years = first.years;
    let year = +(qs.get('year') || years[0]), status = qs.get('status') || 'ALL', q = qs.get('q') || '';
    el.innerHTML = `<form id="f">${D.filterbar(`<label>평가연도<select name="year">${years.map(y => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select></label>
        <label>진행 상태<select name="status"><option value="ALL">전체</option><option value="OPEN" ${status === 'OPEN' ? 'selected' : ''}>진행 중</option><option value="FINAL" ${status === 'FINAL' ? 'selected' : ''}>확정</option></select></label>
        <label class="grow">검색<input name="q" value="${E(q)}" placeholder="이름·사번"></label><button class="primary">조회</button>`,
        bulk ? D.menu('일괄 작업', [{act: 'tpl', label: '평가 입력 양식 내려받기 (진행 중)'}, {act: 'xl', label: 'Excel 평가 결과 일괄 반영', hint: '검증 → 변경 전후 확인 → 반영'}]) : '')}</form>
      <div id="sum"></div>
      <div class="panel"><div id="res"></div>
        <ul class="ds-hints"><li>평가 대상 기간: 해당 연도 1/1~12/31 (연 1회, 설정값).</li><li>확정된 평가는 잠기며 등급 변경은 정정 이력으로만 남습니다.</li><li>평가등급으로 인상률·PBB를 자동 결정하지 않습니다.</li></ul></div>`;
    const f = document.getElementById('f');
    const GO = Object.fromEntries(App.ds.GRADES.map((g, i) => [g, i]));
    let state = null;
    async function load() {
      const d = year === +(qs.get('year') || years[0]) && !load.done ? first : await App.api(`/api/performance/list?year=${year}`);
      load.done = true;
      const all = d.rows, rows = all.filter(r => (status === 'ALL' || (status === 'FINAL') === (r.status === 'FINAL')) && (!q || (r.employee_id + ' ' + r.display_name).toLowerCase().includes(q.toLowerCase())));
      const fin = all.filter(r => r.status === 'FINAL').length, dist = {};
      // a cycle still in progress has no final grades yet: show the previous finalized cycle's grade next to it (read-only context)
      const prevYear = years.filter(y => y < year)[0], prev = {};
      if (!fin && prevYear) (await App.api(`/api/performance/list?year=${prevYear}`)).rows.forEach(r => { if (r.final_grade) prev[r.employee_id] = r; });
      const showPrev = Object.keys(prev).length > 0;
      all.filter(r => r.final_grade).forEach(r => dist[r.final_grade] = (dist[r.final_grade] || 0) + 1);
      const rate = all.length ? fin / all.length * 100 : 0;
      document.getElementById('sum').innerHTML = `<div class="pf-top">${D.stats([{label: '평가 대상자', value: F(all.length)}, {label: '진행 중', value: F(all.length - fin)}, {label: '확정', value: F(fin)},
          {label: '완료율', value: F(rate, 1), unit: '%', meter: rate, sub: `확정 ${F(fin)} / 대상 ${F(all.length)}`}])}
        <div class="ds-stat pf-dist"><span>등급 분포 (확정)</span>${fin ? D.dist(d.grades.map(g => ({label: g, n: dist[g] || 0, grade: App.ds.GRADES.includes(g) ? g : null})), {label: '확정 등급 분포'})
          : `<em>${year}년 확정 등급 없음 — 확정되면 표시됩니다</em>`}</div></div>
        ${!q && status === 'ALL' && d.total > all.length ? D.callout(`권한상 표시되지 않는 평가 ${F(d.total - all.length)}건 · 평가 정보는 인사팀장(hrlead), 평가보상 담당(comphr), 해당 조직장만 볼 수 있습니다. 본인 평가는 내 인사기록에서 확인합니다`) : ''}
        ${showPrev ? D.callout(`${year}년 평가는 진행 중이라 확정 등급이 아직 없습니다 (등급 ${E(d.grades.join('/'))} ${d.grades.length}단계). 표에 ${prevYear}년 확정 등급을 참고로 함께 표시합니다 · <a href="?year=${prevYear}">${prevYear}년 결과 보기</a>`, 'info') : ''}`;
      const gsort = k => r => r[k] ? GO[r[k]] ?? 9 : 99;
      const cols = [{key: 'employee_id', label: '사번', fixed: true}, {key: 'display_name', label: '이름', fixed: true, render: r => `<a class="nw" href="employee.html?id=${encodeURIComponent(r.employee_id)}&tab=perf">${E(r.display_name)}</a>`},
        {key: 'org_name_at_review', label: '평가 당시 조직'}, {key: 'job_title_at_review', label: '직무'}, {key: 'evaluators', label: '평가자', render: r => r.evaluators ? E(r.evaluators) : '<span class="blank">미등록</span>'},
        {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'performance_score', label: '성과', num: 1}, {key: 'competency_score', label: '역량', num: 1},
        {key: 'final_grade', label: '최종 등급', sortValue: gsort('final_grade'), render: r => `<a class="nw" href="review.html?id=${encodeURIComponent(r.review_id)}">${r.final_grade ? D.grade(r.final_grade) : E(r.status === 'FINAL' ? '—' : mg ? '입력·확정' : '진행 중')}</a>`},
        {key: 'proposed_grade', label: '제안 / 조정', sortValue: gsort('proposed_grade'), render: r => r.status === 'FINAL' ? '' : `<span class="nw">${D.grade(r.proposed_grade, {draft: true})} / ${D.grade(r.calibrated_grade, {draft: true})}</span>`},
        ...(showPrev ? [{key: '_prev', label: `${prevYear} 확정 등급`, sortValue: r => prev[r.employee_id] ? GO[prev[r.employee_id].final_grade] ?? 9 : 99,
          render: r => prev[r.employee_id] ? `<a href="review.html?id=${encodeURIComponent(prev[r.employee_id].review_id)}">${D.grade(prev[r.employee_id].final_grade)}</a>` : '<span class="blank">없음</span>'}] : []),
        {key: 'finalized_date', label: '확정일', render: r => r.finalized_date ? `<span class="nw">${E(r.finalized_date)}</span>` : ''}, {key: 'revision_no', label: '정정', num: 1}];
      App.grid(document.getElementById('res'), {columns: cols, rows, key: 'review_id', sticky: 2, state, onState: s => { state = s; }, empty: '해당 없음', pageSize: 100,
        cards: r => `<a class="ds-card" href="review.html?id=${encodeURIComponent(r.review_id)}"><b>${E(r.display_name)}</b> <span class="muted">${E(r.employee_id)}</span> ${App.statusTag(r.status)}
          <div class="muted">${E(r.org_name_at_review || '')} · 최종 ${r.final_grade ? D.grade(r.final_grade) : '—'}</div></a>`});
    }
    f.onsubmit = e => { e.preventDefault(); const v = App.form(f); year = +v.year; status = v.status; q = v.q || ''; history.replaceState(null, '', '?' + new URLSearchParams({year, status, ...(q ? {q} : {})})); load(); };
    load();
    el.querySelectorAll('[data-act]').forEach(b => b.onclick = () => b.dataset.act === 'tpl' ? (location.href = `/api/excel/templates/reviews?year=${year}`) : excel());
    function excel() { let file = null;
      const m = App.modal({title: `평가 결과 일괄 반영 — ${year}년`, wide: true, okLabel: '반영', footNote: '검증 → 변경 전후 확인 → 반영 · 오류가 있으면 전체 중단 · 같은 파일 재업로드 시 중복 없음',
        body: `<div class="note">① 진행 중 평가 양식을 내려받아 점수·최종등급·평가자·의견을 입력합니다. 최종등급을 넣은 행은 확정(FINAL)됩니다. 확정된 평가는 이 방법으로 바꿀 수 없습니다(정정 절차).</div>
          <p><a href="/api/excel/templates/reviews?year=${year}" class="btn sm">① 양식 내려받기 (${year} 진행 중)</a></p><input type="file" accept=".xlsx" data-file> <button type="button" class="sm" data-chk>② 검증</button><div data-res style="margin-top:10px"></div>`,
        onOk: async () => { if (!file) { App.toast('먼저 검증하세요', true); return false; }
          await App.api('/api/excel/reviews?commit=1', {method: 'POST', body: await file.arrayBuffer(), headers: {'Content-Type': 'application/octet-stream'}}); App.toast('반영했습니다'); load.done = true; load(); }});
      m.body.querySelector('[data-chk]').onclick = async () => { const fl = m.body.querySelector('[data-file]').files[0]; if (!fl) return; const box = m.body.querySelector('[data-res]');
        try { const res = await App.api('/api/excel/reviews', {method: 'POST', body: await fl.arrayBuffer(), headers: {'Content-Type': 'application/octet-stream'}});
          file = res.counts.ERROR ? null : fl;
          box.innerHTML = `<div class="${res.counts.ERROR ? 'errbox' : 'okmsg'}">${res.counts.ERROR ? `오류 ${res.counts.ERROR}행` : '검증 통과'} · 확정 ${res.counts.FINALIZE || 0} · 수정 ${res.counts.UPDATE || 0} · 변경 없음 ${res.counts.SAME || 0}</div>`
            + App.table([{key: 'row_no', label: '행', num: 1}, {key: 'employee_id', label: '사번'}, {key: 'b', label: '현재', render: x => x.before ? `${E(App.L('status', x.before.status))} ${E(x.before.grade || '')}` : ''},
              {key: 'a', label: '반영 후', render: x => `${x.after.grade ? '확정 ' + E(x.after.grade) : ''} ${x.after.perf ? '성과 ' + E(x.after.perf) : ''} ${x.after.comp ? '역량 ' + E(x.after.comp) : ''}`},
              {key: 'action', label: '처리', render: x => E({FINALIZE: '확정', UPDATE: '수정', SAME: '변경 없음', ERROR: '오류'}[x.action])}, {key: 'errors', label: '오류', render: x => x.errors.map(E).join('<br>')}], res.rows.filter(x => x.action !== 'SAME'), {empty: '변경 없음'}); }
        catch (e) { file = null; box.innerHTML = `<div class="errbox">${E(e.message)}</div>`; } };
    }
  }});
