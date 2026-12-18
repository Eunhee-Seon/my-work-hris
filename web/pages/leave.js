/* 근태·휴직 관리: 현재 휴직자, 전체 휴직 이력, 휴직·복직 결재. 근태는 시드 조회 전용(D2) — 인사기록카드에서 월별 확인 */
App.page({title: '근태·휴직 관리', crumb: ['근태·휴직 관리'], desc: '휴직 등록은 직원 인사기록카드에서 시작합니다. 근태는 현재 조회 전용입니다',
  actions: me => me.actions.includes('corehr.request') ? '<button class="primary" id="newL">+ 휴직 등록</button>' : '',
  render: async (el, {me}) => {
    const E = App.esc;
    el.innerHTML = `<div class="tabs"><button data-s="CURRENT" class="on">현재 휴직 중</button><button data-s="">전체 이력</button></div><div class="panel" id="lv"></div><div class="panel" id="rq"></div>`;
    const can = me.actions.includes('corehr.request');
    const NAME = {PARENTAL: '육아휴직', MEDICAL: '질병휴직', PERSONAL: '개인휴직', RESTRICTED: '제한(열람 권한 필요)'};
    async function load(s) {
      const d = await App.api('/api/leaves' + (s ? '?status=' + s : ''));
      document.getElementById('lv').innerHTML = `<div class="hint" style="margin-bottom:8px">기준일 ${E(d.as_of)} · 휴직자는 재직 인원에 포함</div>` + App.table([
        {key: 'display_name', label: '이름', render: r => `<a href="employee.html?id=${E(r.employee_id)}&tab=leave">${E(r.display_name)}</a>`}, {key: 'leave_type', label: '유형', render: r => E(NAME[r.leave_type] || r.name_ko)},
        {key: 'start_date', label: '시작일'}, {key: 'planned_return_date', label: '복직 예정일'}, {key: 'actual_return_date', label: '실제 복직일'},
        {key: 'status', label: '상태', render: r => App.statusTag(r.status) + (r.overdue ? ' <span class="tag t-warn">복직 예정일 경과</span>' : '')},
        {key: '_a', label: '', render: r => !can || !r.current ? '' : r.return_pending ? '<span class="hint">복직 결재 대기</span>'
          : `<button class="sm" data-return="${E(r.leave_id)}" data-name="${E(r.display_name)}" data-plan="${E(r.planned_return_date)}">복직 처리</button>`}],
        d.rows, {empty: s === 'CURRENT' ? '기준일 현재 휴직 중인 직원이 없습니다' : '휴직 이력 없음'});
      document.querySelectorAll('[data-return]').forEach(b => b.onclick = () => returnModal(b.dataset, s));
    }
    function returnModal(x, s) {
      App.modal({title: `복직 처리 — ${x.name}`, okLabel: '결재 요청', footNote: '승인 후 반영 · 본인 요청은 다른 승인자가 승인',
        body: `<div class="note">복직 예정일 ${E(x.plan)}. 실제 첫 근무일을 입력하세요.</div><div class="form">${App.fields([{name: 'actual_return_date', label: '실제 복직일 (첫 근무일)', type: 'date', required: true, value: x.plan}])}</div><div data-impact></div>`,
        onOk: async m => {
          const p = {leave_id: x.return, ...App.read(m.body)};
          const pv = await App.api('/api/corehr/preview', {method: 'POST', body: {type: 'LEAVE_RETURN', payload: p}});
          m.body.querySelector('[data-impact]').innerHTML = App.impactHtml(pv);
          if (!pv.ok) return false;
          await App.api('/api/corehr/requests', {method: 'POST', body: {type: 'LEAVE_RETURN', payload: p}});
          App.toast('복직 결재를 요청했습니다. 승인되면 반영됩니다.'); setTimeout(() => location.reload(), 600);
        }});
    }
    document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => { document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b)); load(b.dataset.s); });
    await load('CURRENT');
    await App.requests(document.getElementById('rq'), {me, types: ['LEAVE_START', 'LEAVE_RETURN'], title: '휴직·복직 결재'});
    const nb = document.getElementById('newL');
    if (nb) nb.onclick = () => App.modal({title: '휴직 등록 — 직원 선택', okLabel: '인사기록카드에서 진행', body: `<div class="form">${App.fields([{name: 'eid', label: '직원', type: 'employee', required: true, full: true}])}</div>`,
      onOk: async m => { location.href = `employee.html?id=${encodeURIComponent(App.read(m.body).eid)}&tab=leave&act=leave`; }});
  }});
