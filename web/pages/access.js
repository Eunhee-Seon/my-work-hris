/* 권한 관리 (인사팀장 전용): 계정별 역할·범위 부여/회수, 계정 활성화. 회수는 종료일 처리(이력 유지), 모든 변경은 감사 로그. */
App.page({title: '권한 관리', crumb: ['Administration', '권한 관리'], desc: '계정마다 역할과 범위(전사 / 조직 / 본인)를 부여하거나 회수합니다. 변경은 해당 계정의 다음 요청부터 바로 적용되고 감사 로그에 남습니다',
  render: async (el, {meta}) => {
    const E = App.esc;
    let d = await App.api('/api/admin/users'), showEnded = false;
    const ro = meta.read_only;
    function draw() {
      el.innerHTML = `<div class="panel">
        ${ro ? '<div class="note">공개 데모는 조회 전용이라 변경할 수 없습니다.</div>' : ''}
        <label class="chk" style="margin-bottom:10px;display:inline-flex;gap:6px;align-items:center"><input type="checkbox" id="ended" ${showEnded ? 'checked' : ''}> 종료된 역할 이력도 표시</label>
        ${App.table([
          {key: 'login', label: '계정', render: u => `<b>${E(u.login)}</b>${u.is_self ? ' <span class="tag">본인</span>' : ''}<div class="hint">${E(u.display_name)}</div>`},
          {key: 'employee_id', label: '연결 사번', render: u => u.employee_id ? `${E(u.employee_id)} ${E(u.employee_name || '')}` : '<span class="blank">없음</span>'},
          {key: 'roles', label: '역할 · 범위 · 기간', render: u => u.roles.filter(r => showEnded || r.active).map(r =>
            `<div class="acc-role ${r.active ? '' : 'ended'}"><span>${E(r.label)} · ${E(r.scope_label)}</span><span class="hint">${E(r.valid_from)} ~ ${E(r.valid_to || '')}</span>`
            + (r.active && !ro && !(u.is_self && r.role === 'HR_LEAD') ? `<button class="sm ghost" data-rv="${E(u.user_id)}" data-role="${E(r.role)}" data-scope="${E(r.scope)}">회수</button>` : '') + '</div>').join('') || '<span class="blank">역할 없음</span>'},
          {key: 'is_active', label: '상태', render: u => u.is_active ? '활성' : '<span class="tag bad">비활성</span>'},
          {key: '_a', label: '', render: u => ro ? '' : u.system ? '<span class="hint">시스템 계정 (변경 불가)</span>' : `<button class="sm" data-add="${E(u.user_id)}">역할 추가</button>`
            + (u.is_self ? '' : ` <button class="sm ghost" data-act="${E(u.user_id)}" data-on="${u.is_active ? 0 : 1}">${u.is_active ? '비활성화' : '활성화'}</button>`)},
        ], d.users, {empty: '계정 없음'})}
        <div class="hint">· 인사팀장만 이 화면을 쓸 수 있습니다. 본인의 인사팀장 권한 회수와 본인 계정 비활성화는 막혀 있습니다.<br>· 조직 범위는 선택한 조직과 그 하위 조직 전체에 적용됩니다. 회수는 기록을 지우지 않고 종료일을 넣습니다(당일 부여분은 취소).</div></div>`;
      document.getElementById('ended').onchange = e => { showEnded = e.target.checked; draw(); };
      el.querySelectorAll('[data-add]').forEach(b => b.onclick = () => add(d.users.find(u => u.user_id === b.dataset.add)));
      el.querySelectorAll('[data-rv]').forEach(b => b.onclick = () => change(`/api/admin/users/${b.dataset.rv}/roles/revoke`, {role: b.dataset.role, scope: b.dataset.scope}, '역할 회수'));
      el.querySelectorAll('[data-act]').forEach(b => b.onclick = () => change(`/api/admin/users/${b.dataset.act}/active`, {active: b.dataset.on === '1'}, b.dataset.on === '1' ? '계정 활성화' : '계정 비활성화'));
    }
    function change(url, body, title) {
      App.modal({title, okLabel: title.split(' ').pop(), body: `<div class="form">${App.fields([{name: 'reason', label: '사유', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: async m => { d = await App.api(url, {method: 'POST', body: {...body, ...App.read(m.body)}}); App.toast('반영했습니다'); draw(); }});
    }
    function add(u) {
      const m = App.modal({title: `역할 추가 — ${u.login}`, okLabel: '부여', body: `<div class="form">${App.fields([
          {name: 'role', label: '역할', type: 'select', required: true, options: d.roles.map(r => [r.role, r.label])},
          {name: 'kind', label: '범위', type: 'select', required: true, blank: false, options: [['ALL', '전사'], ['ORG', '조직 (하위 포함)'], ['SELF', '본인 (임직원 역할만)']]},
          {name: 'org', label: '조직', type: 'select', options: d.orgs.map(o => [o.org_id, `${o.org_name} (${o.org_id})`])},
          {name: 'reason', label: '사유', type: 'textarea', required: true, full: true}])}</div>`,
        onOk: async mm => { const v = App.read(mm.body);
          const scope = v.kind === 'ORG' ? (v.org ? 'ORG:' + v.org : '') : v.kind;
          if (!scope) throw new Error('조직을 선택하세요');
          d = await App.api(`/api/admin/users/${u.user_id}/roles`, {method: 'POST', body: {role: v.role, scope, reason: v.reason}}); App.toast('부여했습니다'); draw(); }});
      const kind = m.body.querySelector('[name=kind]'), org = m.body.querySelector('[data-f=org]');
      const sync = () => { org.style.display = kind.value === 'ORG' ? '' : 'none'; }; kind.onchange = sync; sync();
    }
    draw();
  }});
