/* 입퇴사 관리: 입사 예정 · 최근 입사 · 퇴사자 · 입퇴사 결재 */
App.page({title: '입퇴사 관리', crumb: ['입퇴사 관리'], desc: '입사는 TO 연계 또는 직접 등록, 퇴사는 직원을 선택해 인사기록카드에서 처리합니다',
  actions: me => me.actions.includes('corehr.request') ? '<button id="exitBtn">퇴사 처리</button><a class="btn primary" href="hire.html">+ 신규 직원 등록</a>' : '',
  render: async (el, {me, today}) => {
    const E = App.esc;
    const TABS = [['join', '입사'], ['exit', '퇴사자'], ['req', '입퇴사 결재']];
    el.innerHTML = `<div class="tabs">${TABS.map(t => `<button data-t="${t[0]}">${t[1]}</button>`).join('')}</div><div id="tab"></div>`;
    const orgs = await App.orgList(); const on = id => (orgs.find(o => o.org_id === id) || {}).org_name || id;
    const R = {
      join: async box => {
        const [tos, all] = await Promise.all([App.api('/api/recruiting/requisitions?status=Accepted').catch(() => []), App.api('/api/employees?status=ALL&limit=1000')]);
        const recent = all.rows.filter(r => r.hire_date).sort((a, b) => b.hire_date.localeCompare(a.hire_date)).slice(0, 15);
        box.innerHTML = `<div class="panel"><div class="ph"><h2>입사 예정 (오퍼 수락 TO)</h2></div>${App.table([{key: 'expected_start_date', label: '예정 입사일'}, {key: 'org_id', label: '조직', render: r => E(on(r.org_id))}, {key: 'job_title', label: '직무'},
          {key: 'work_country', label: '국가', render: r => E(App.L('country', r.work_country))}, {key: 'requisition_id', label: 'TO'}, {key: 'x', label: '', render: r => me.actions.includes('corehr.request') ? `<a class="btn sm primary" href="hire.html?to=${E(r.requisition_id)}">입사 등록</a>` : ''}],
          [...tos].sort((a, b) => (a.expected_start_date || '').localeCompare(b.expected_start_date || '')), {empty: '입사 예정 TO 없음'})}</div>
          <div class="panel"><h2>최근 입사자</h2>${App.table([{key: 'hire_date', label: '입사일'}, {key: 'display_name', label: '이름', render: r => `<a href="employee.html?id=${E(r.employee_id)}">${E(r.display_name)}</a>`}, {key: 'employee_id', label: '사번'}, {key: 'org_name', label: '조직'}, {key: 'job_title', label: '직무'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], recent)}</div>`;
      },
      exit: async box => {
        const d = await App.api('/api/employees?status=TERMINATED&limit=1000');
        box.innerHTML = '<div class="panel"><div class="hint" style="margin-bottom:8px">퇴사자 데이터는 삭제하지 않습니다. 이름을 누르면 퇴사 시점까지의 이력을 볼 수 있습니다.</div><div id="g"></div></div>';
        App.grid(document.getElementById('g'), {key: 'employee_id', rows: d.rows, sort: 'exit_date', onRow: r => { App.openEmployee(r.employee_id, {tab: 'history'}); }, columns: [
          {key: 'exit_date', label: '퇴사일(효력)'}, {key: 'display_name', label: '이름', render: r => `<a href="employee.html?id=${E(r.employee_id)}">${E(r.display_name)}</a>`}, {key: 'employee_id', label: '사번'},
          {key: 'org_name', label: '최종 소속'}, {key: 'job_title', label: '직무'}, {key: 'hire_date', label: '입사일'}, {key: 'exit_type', label: '퇴사 유형', render: r => E(App.L('exit', r.exit_type))}]});
      },
      req: async box => { box.innerHTML = '<div class="panel" id="rq"></div>'; await App.requests(document.getElementById('rq'), {me, types: ['HIRE', 'TERMINATE'], title: '입사·퇴사 결재'}); },
    };
    const show = async t => { document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.t === t)); history.replaceState(null, '', '?tab=' + t);
      const box = document.getElementById('tab'); box.innerHTML = '<div class="empty">불러오는 중…</div>'; try { await R[t](box); } catch (e) { box.innerHTML = App.errorState(e); } };
    document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => show(b.dataset.t));
    const eb = document.getElementById('exitBtn');
    if (eb) eb.onclick = () => App.modal({title: '퇴사 처리 — 직원 선택', okLabel: '인사기록카드에서 진행', body: `<div class="form">${App.fields([{name: 'eid', label: '직원', type: 'employee', required: true, full: true}])}</div><div class="hint">퇴사 효력일·유형·사유 입력과 영향 미리보기는 인사기록카드에서 진행합니다.</div>`,
      onOk: async m => { location.href = `employee.html?id=${encodeURIComponent(App.read(m.body).eid)}&act=exit`; }});
    show(TABS.some(t => t[0] === App.qs.get('tab')) ? App.qs.get('tab') : 'join');
  }});
