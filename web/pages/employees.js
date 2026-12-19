/* 임직원 관리: search / filter / sort / select / columns / Excel; row -> 인사기록카드. Filters live in the URL (back button restores). */
App.page({title: '임직원 관리', crumb: ['임직원 관리'], desc: '이름·사번을 클릭하면 인사기록카드가 열립니다 (목록 유지)',
  actions: me => `${me.actions.includes('excel.export') ? '<button id="xl">Excel 추출</button>' : ''}${me.actions.includes('corehr.request') ? '<a class="btn primary" href="hire.html">+ 신규 직원 등록</a>' : ''}`,
  render: async (el, {me, today}) => {
    const [orgs, lk] = await Promise.all([App.orgList(), App.api('/api/lookups')]);
    const P = Object.fromEntries(App.qs);
    el.innerHTML = `<form class="ds-filterbar" role="search" id="f">
      <label class="grow">검색<input name="q" placeholder="이름 · 영문명 · 사번 · 조직명" value="${App.esc(P.q || '')}"></label>
      <label>재직상태<select name="status">${[['ACTIVE', '재직(휴직 포함)'], ['ON_LEAVE', '휴직'], ['TERMINATED', '퇴사'], ['ALL', '전체']].map(([v, l]) => `<option value="${v}" ${P.status === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
      <label>조직(하위 포함)<select name="org_id"><option value="">전체</option>${orgs.slice().sort((a, b) => a.org_name.localeCompare(b.org_name)).map(o => `<option value="${App.esc(o.org_id)}" ${P.org_id === o.org_id ? 'selected' : ''}>${App.esc(o.org_name)}</option>`).join('')}</select></label>
      <label>근무지<select name="office"><option value="">전체</option>${lk.offices.map(o => `<option ${P.office === o ? 'selected' : ''}>${App.esc(o)}</option>`).join('')}</select></label>
      <label>기준일<input type="date" name="as_of" value="${App.esc(P.as_of || today)}"></label>
      <button class="primary">조회</button><button type="button" id="reset">초기화</button></form><div id="past"></div><div class="panel"><div id="res"></div></div>`;
    const f = document.getElementById('f');
    let grid = null, data = null;
    const gstate = P.sort ? {sort: P.sort, dir: +P.dir || 1} : null;
    async function load() {
      const v = App.form(f);
      const params = new URLSearchParams({...v, limit: 1000});
      document.getElementById('res').innerHTML = '<div class="empty">불러오는 중…</div>';
      data = await App.api('/api/employees?' + params);
      document.getElementById('past').innerHTML = v.as_of && v.as_of !== today ? `<div class="pastbanner">기준일 ${App.esc(v.as_of)} 시점의 소속·상태입니다 (오늘 ${App.esc(today)})</div>` : '';
      const term = v.status === 'TERMINATED' || v.status === 'ALL';
      const link = r => `employee.html?id=${encodeURIComponent(r.employee_id)}${v.as_of && v.as_of !== today ? '&as_of=' + v.as_of : ''}`;
      grid = App.grid(document.getElementById('res'), {key: 'employee_id', selectable: me.actions.includes('excel.export'), rows: data.rows, pageSize: 50, sticky: 2,
        cards: r => `<a class="ds-card" href="${link(r)}"><b>${App.esc(r.display_name)}</b> <span class="muted">${App.esc(r.employee_id)}</span> ${App.statusTag(r.status)}<div class="muted">${App.esc(r.org_name || '')} · ${App.esc(r.job_title || '')}</div></a>`,
        state: gstate, onState: s => { const u = new URLSearchParams({...v, ...(s.sort ? {sort: s.sort, dir: s.dir} : {})}); history.replaceState(null, '', '?' + u); },
        onRow: r => { App.openEmployee(r.employee_id, {asOf: v.as_of && v.as_of !== today ? v.as_of : null}); },
        columns: [
          {key: 'employee_id', label: '사번', fixed: true, render: r => `<a href="${link(r)}">${App.esc(r.employee_id)}</a>`},
          {key: 'display_name', label: '이름', fixed: true, render: r => `<a href="${link(r)}"><b>${App.esc(r.display_name)}</b></a>`},
          {key: 'name_en', label: '영문명'},
          {key: 'org_name', label: '조직'},
          {key: 'position', label: '직책'},
          {key: 'job_title', label: '직무'},
          {key: 'office', label: '근무지'},
          {key: 'hire_date', label: '입사일'},
          {key: 'status', label: '상태', render: r => App.statusTag(r.status)},
          {key: 'exit_date', label: '퇴사일(효력)', hidden: !term},
          {key: 'exit_type', label: '퇴사 유형', hidden: !term, render: r => App.esc(App.L('exit', r.exit_type))},
          {key: 'nationality', label: '국적', hidden: true},
          {key: 'employment_type', label: '고용형태', hidden: true, render: r => App.esc(App.L('emp', r.employment_type))},
        ]});
    }
    f.onsubmit = e => { e.preventDefault(); history.replaceState(null, '', '?' + new URLSearchParams(App.form(f))); load(); };
    document.getElementById('reset').onclick = () => { location.href = 'employees.html'; };
    const xl = document.getElementById('xl');
    if (xl) xl.onclick = () => {
      const sel = grid ? grid.selected() : [];
      const sheets = [['assignments', '인사발령 이력'], ['education', '학력'], ['career', '이전 경력'], ['compensation', '보상 (권한 필요)'], ['performance', '평가 (권한 필요)'], ['patents', '특허'], ['training', '교육']];
      App.modal({title: 'Excel 추출', okLabel: '다운로드', body: `<div class="note">대상: ${sel.length ? `<b>선택한 ${sel.length}명</b>` : `현재 조회 조건 <b>${App.fmt(data ? data.total : 0)}명</b>`} · 기준일 ${App.esc(App.form(f).as_of || today)}<br>권한이 없는 항목은 서버에서 제외되고 파일 README 시트에 표시됩니다. 다운로드는 감사 로그에 기록됩니다.</div>
        <div class="form"><div class="field full">포함 항목 (기본정보 시트는 항상 포함)<div class="chips">${sheets.map(([k, l], i) => `<label class="chip" style="padding-right:10px"><input type="checkbox" name="s_${k}" ${i < 3 ? 'checked' : ''}> ${l}</label>`).join('')}</div></div></div>`,
        onOk: async m => {
          const v = App.form(f), chosen = sheets.filter(([k]) => m.body.querySelector(`[name=s_${k}]`).checked).map(([k]) => k);
          const q = new URLSearchParams({...(v.as_of ? {as_of: v.as_of} : {}), status: v.status || 'ACTIVE', ...(v.org_id ? {org_id: v.org_id} : {}), ...(v.office ? {office: v.office} : {}), sheets: chosen.join(','), ...(sel.length ? {ids: sel.join(',')} : {})});
          location.href = '/api/excel/export?' + q; App.toast('다운로드를 시작했습니다');
        }});
    };
    await load();
  }});
