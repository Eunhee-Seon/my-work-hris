/* 평가 관리: 연도별 전사 평가 목록 (진행 중 / 확정 구분). 이름 -> 인사기록카드, 등급 -> 해당 평가 상세. 과거 평가는 평가 당시 소속으로 표시. */
App.page({title: '평가 관리', crumb: ['평가 관리'], desc: '평가연도별 대상자 · 진행 상태 · 결과. 등급을 누르면 해당 평가 상세로 이동합니다',
  actions: me => me.actions.includes('performance.manage') && me.actions.includes('excel.import') ? '<button id="xl">Excel 평가 결과 일괄 반영</button>' : '',
  render: async (el, {me, today}) => {
    const E = App.esc, F = App.fmt, qs = App.qs, mg = me.actions.includes('performance.manage');
    const first = await App.api(`/api/performance/list?year=${qs.get('year') || today.slice(0, 4)}`);
    const years = first.years;
    let year = +(qs.get('year') || years[0]), status = qs.get('status') || 'ALL', q = qs.get('q') || '';
    el.innerHTML = `<div class="panel"><form class="filters" id="f"><label>평가연도<select name="year">${years.map(y => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select></label>
      <label>진행 상태<select name="status"><option value="ALL">전체</option><option value="OPEN" ${status === 'OPEN' ? 'selected' : ''}>진행 중</option><option value="FINAL" ${status === 'FINAL' ? 'selected' : ''}>확정</option></select></label>
      <label>검색<input name="q" value="${E(q)}" placeholder="이름·사번"></label><button class="primary">조회</button></form>
      <div id="sum" class="kpirow"></div><div id="res"></div>
      <div class="hint">평가 대상 기간: 해당 연도 1/1~12/31 (연 1회, 설정값). 확정된 평가는 잠기며 등급 변경은 정정 이력으로만 남습니다. 평가등급으로 인상률·PBB를 자동 결정하지 않습니다.</div></div>`;
    const f = document.getElementById('f');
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
      document.getElementById('sum').innerHTML = `<div>평가 대상자<b>${F(all.length)}</b></div><div>진행 중<b>${F(all.length - fin)}</b></div><div>확정<b>${F(fin)}</b></div>
        <div>완료율<b>${all.length ? F(fin / all.length * 100, 1) : 0}%</b></div><div>등급 분포 (확정)<b style="font-size:14px">${d.grades.map(g => `${g} ${dist[g] || 0}`).join(' · ')}</b></div>
        ${!q && status === 'ALL' && d.total > all.length ? `<div class="note" style="flex-basis:100%">권한상 표시되지 않는 평가 ${F(d.total - all.length)}건 · 평가 정보는 인사팀장(hrlead), 평가보상 담당(comphr), 해당 조직장만 볼 수 있습니다. 본인 평가는 내 인사기록에서 확인합니다</div>` : ''}
        ${showPrev ? `<div class="note" style="flex-basis:100%">${year}년 평가는 진행 중이라 확정 등급이 아직 없습니다 (등급 ${E(d.grades.join('/'))} ${d.grades.length}단계). 오른쪽에 ${prevYear}년 확정 등급을 참고로 함께 표시합니다 · <a href="?year=${prevYear}">${prevYear}년 결과 보기</a></div>` : ''}`;
      document.getElementById('res').innerHTML = App.table([{key: 'employee_id', label: '사번'}, {key: 'display_name', label: '이름', render: r => `<a class="nw" href="employee.html?id=${encodeURIComponent(r.employee_id)}&tab=perf">${E(r.display_name)}</a>`},
        {key: 'org_name_at_review', label: '평가 당시 조직'}, {key: 'job_title_at_review', label: '직무'}, {key: 'evaluators', label: '평가자', render: r => r.evaluators ? E(r.evaluators) : '<span class="blank">미등록</span>'},
        {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'performance_score', label: '성과', num: 1}, {key: 'competency_score', label: '역량', num: 1},
        {key: 'final_grade', label: '최종 등급', render: r => `<a class="nw" href="review.html?id=${encodeURIComponent(r.review_id)}">${E(r.final_grade || (r.status === 'FINAL' ? '—' : mg ? '입력·확정' : '진행 중'))}</a>`},
        {key: 'proposed_grade', label: '제안 / 조정', render: r => r.status === 'FINAL' ? '' : `${E(r.proposed_grade || '—')} / ${E(r.calibrated_grade || '—')}`},
        ...(showPrev ? [{key: '_prev', label: `${prevYear} 확정 등급`, render: r => prev[r.employee_id] ? `<a href="review.html?id=${encodeURIComponent(prev[r.employee_id].review_id)}"><b>${E(prev[r.employee_id].final_grade)}</b></a>` : '<span class="blank">없음</span>'}] : []),
        {key: 'finalized_date', label: '확정일'}, {key: 'revision_no', label: '정정', num: 1}], rows, {empty: '해당 없음'});
    }
    f.onsubmit = e => { e.preventDefault(); const v = App.form(f); year = +v.year; status = v.status; q = v.q || ''; history.replaceState(null, '', '?' + new URLSearchParams({year, status, ...(q ? {q} : {})})); load(); };
    load();
    const xb = document.getElementById('xl');
    if (xb) xb.onclick = () => { let file = null;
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
    };
  }});
