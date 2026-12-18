/* 조직 관리: top-down org chart (click a node -> its sub-level opens below), zoom/fit/search, detail panel with members,
   reorganisation plan (create/rename/move/leader/close/assign) -> impact preview -> approval request, Excel reorg upload, before/after compare. */
App.page({title: '조직 관리', crumb: ['조직 관리'], desc: '조직을 클릭하면 하위 조직이 펼쳐지고 오른쪽에 상세가 표시됩니다 · 빈 공간 드래그로 이동, 휠로 확대·축소 (화면 탐색용 — 소속 변경 아님)',
  actions: me => `<button id="cmpBtn">개편 전후 비교</button>${me.actions.includes('org.request') ? '<button id="xlBtn">Excel 조직개편</button><button class="primary" id="planBtn">+ 조직개편 요청</button>' : ''}`,
  render: async (el, {me, today}) => {
    const E = App.esc, canReq = me.actions.includes('org.request');
    let asOf = App.qs.get('as_of') || today, chart = null, flat = {}, parentOf = {}, expanded = new Set(), selected = null, scale = 1;
    el.innerHTML = `<div id="past"></div><div class="grid-side"><div>
      <div class="orgbar"><label class="sub">기준일 <input type="date" id="asof" value="${E(asOf)}"></label><button class="sm" id="todayBtn">오늘</button>
        <div class="picker" style="min-width:240px"><input id="osearch" placeholder="조직·직원 검색" autocomplete="off" aria-label="조직도 검색"><div class="opts" id="sres"></div></div>
        <span style="flex:1"></span><span class="sub" id="hcinfo"></span>
        <button class="sm" id="zo" aria-label="축소">−</button><span class="sub" id="zl">100%</span><button class="sm" id="zi" aria-label="확대">+</button><button class="sm" id="fit" title="화면 맞춤">화면 맞춤</button><button class="sm" id="ctr" title="선택 조직(없으면 최상위)을 가운데로">중앙 정렬</button><span class="olegend"><i class="t-EXEC"></i>경영 <i class="t-GROUP"></i>그룹 <i class="t-TEAM"></i>팀</span>
        <button class="sm" id="expAll">모두 펼치기</button><button class="sm" id="colAll">접기</button></div>
      <div class="orgviewport" id="vp"><div class="orgcanvas" id="cv"></div></div>
      <div class="hint" style="margin-top:6px">인원 = 주소속 기준(사번 중복 없음). 겸직은 별도 표시하고 인원에 더하지 않습니다. 조직장 이력이 없는 기간은 "조직장 미확인"으로 표시합니다.</div></div>
      <div class="panel orgpanel" id="side"><div class="empty">조직을 선택하세요</div></div></div>`;

    async function load(keepSel = true) {
      chart = await App.api('/api/org/chart?as_of=' + asOf);
      flat = {}; parentOf = {};
      const walk = (n, p) => { flat[n.org_id] = n; parentOf[n.org_id] = p; n.children.forEach(c => walk(c, n.org_id)); };
      chart.roots.forEach(r => walk(r, null));
      if (!expanded.size) chart.roots.forEach(r => expanded.add(r.org_id));
      document.getElementById('past').innerHTML = asOf !== today ? `<div class="pastbanner">${E(asOf)} 기준 조직도입니다 (${asOf < today ? '과거' : '예정'}). <a href="#" id="backToday">오늘 기준으로 보기</a></div>` : '';
      const bt = document.getElementById('backToday'); if (bt) bt.onclick = e => { e.preventDefault(); setDate(today); };
      document.getElementById('hcinfo').textContent = `조직 ${Object.keys(flat).length}개 · 재직 ${chart.headcount_distinct}명`;
      if (!keepSel || (selected && !flat[selected])) selected = null;
      draw(); if (chart.roots.length) center(selected || chart.roots[0].org_id, false);
      if (selected) detail(selected); else document.getElementById('side').innerHTML = '<div class="empty">조직을 선택하세요</div>';
    }
    const setDate = d => { asOf = d; document.getElementById('asof').value = d; history.replaceState(null, '', '?as_of=' + d); load(); };

    function node(n) {
      const open = expanded.has(n.org_id), kids = n.children.length;
      return `<li><div class="onode t-${E(n.org_type)} ${selected === n.org_id ? 'sel' : ''}" data-o="${E(n.org_id)}" tabindex="0" role="treeitem" aria-expanded="${kids ? open : ''}">
        <div class="nm" title="${E(App.L('orgType', n.org_type))} 조직">${E(n.org_name)}</div>
        ${n.leader ? `<div class="ld">${E(n.leader.role)} · ${E(n.leader.name)}</div>` : '<div class="ld none">조직장 미확인</div>'}
        <div class="hc">직속 ${n.direct_headcount}명${kids ? ` · 하위 포함 ${n.total_headcount}명` : ''}${n.concurrent.length ? ` · 겸직 ${n.concurrent.length}` : ''}</div>
        ${kids ? `<span class="tog ${open ? 'open' : ''}" aria-hidden="true">${open ? '−' : kids}</span>` : ''}</div>
        ${kids && open ? `<ul>${n.children.map(node).join('')}</ul>` : ''}</li>`;
    }
    function draw() {
      const cv = document.getElementById('cv');
      cv.innerHTML = `<ul class="otree" role="tree">${chart.roots.map(node).join('')}</ul>`;
      cv.style.transform = `scale(${scale})`; document.getElementById('zl').textContent = Math.round(scale * 100) + '%';
      cv.querySelectorAll('.onode').forEach(x => {
        const act = () => { const o = x.dataset.o; if (flat[o].children.length) { expanded.has(o) && selected === o ? expanded.delete(o) : expanded.add(o); } selected = o; draw(); detail(o); center(o); };
        x.onclick = act; x.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(); } };
      });
    }
    function center(o, smooth = true) {   // scroll only the chart viewport (not the page) so the node sits mid-view
      requestAnimationFrame(() => { const vp = document.getElementById('vp'), n = vp.querySelector(`.onode[data-o="${CSS.escape(o)}"]`); if (!n) return;
        const a = vp.getBoundingClientRect(), b = n.getBoundingClientRect();
        vp.scrollTo({left: vp.scrollLeft + (b.left + b.width / 2) - (a.left + a.width / 2), top: Math.max(0, vp.scrollTop + b.top - a.top - 40), behavior: smooth ? 'smooth' : 'auto'}); }); }
    function reveal(o) { let p = parentOf[o]; while (p) { expanded.add(p); p = parentOf[p]; } selected = o; draw(); detail(o);
      setTimeout(() => { const n = document.querySelector(`.onode[data-o="${CSS.escape(o)}"]`); if (n) n.classList.add('hit'); center(o); }, 30); }

    async function detail(o) {
      const side = document.getElementById('side'); side.innerHTML = '<div class="empty">불러오는 중…</div>';
      const d = await App.api(`/api/org/${encodeURIComponent(o)}?as_of=${asOf}`);
      const prim = d.members.filter(m => m.assignment_type === 'PRIMARY'), conc = d.members.filter(m => m.assignment_type !== 'PRIMARY');
      const mlist = list => list.length ? `<div class="memberlist">${list.map(m => `<a href="employee.html?id=${E(m.employee_id)}"><span>${E(m.display_name)} ${m.positions.length ? `<span class="tag t-info">${E(m.positions.join(', '))}</span>` : ''}</span><small>${E(m.job_title)}</small></a>`).join('')}</div>` : '<div class="empty">없음</div>';
      side.innerHTML = `<div class="sub">${E(App.L('orgType', d.org_type))} 조직${d.parent_name ? ` · 상위 ${E(d.parent_name)}` : ''}</div><h2 style="margin:2px 0 10px;font-size:18px">${E(d.org_name)}</h2>
        <dl class="kv"><dt>조직장</dt><dd>${d.leader ? `<a href="employee.html?id=${E(d.leader.employee_id)}">${E(d.leader.name)}</a> · ${E(d.leader.role)} <span class="hint">${E(d.leader.since)}~</span>` : '<span class="tag t-warn">미확인</span>'}</dd>
          <dt>신설일</dt><dd>${E(d.established_date)}${d.closed_date ? ` · 폐지 ${E(d.closed_date)}` : ''}</dd><dt>인원</dt><dd>주소속 ${prim.length}명${conc.length ? ` · 겸직 ${conc.length}명` : ''}</dd></dl>
        ${canReq && d.exists ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin:12px 0"><button class="sm" data-op="LEADER">조직장 변경</button><button class="sm" data-op="CREATE">하위 조직 신설</button><button class="sm" data-op="RENAME">명칭 변경</button><button class="sm" data-op="MOVE">상위 조직 변경</button><button class="sm danger" data-op="CLOSE">폐지</button></div>` : ''}
        <div class="sect"><h3>소속 직원</h3></div>${d.members_visible ? mlist(prim) : '<div class="hint">직원 목록 열람 권한이 없습니다.</div>'}
        ${conc.length ? '<div class="sect"><h3>겸직자 (인원 미가산)</h3></div>' + mlist(conc) : ''}
        ${d.children.length ? `<div class="sect"><h3>하위 조직</h3></div><ul class="list-plain">${d.children.map(c => `<li><a href="#" data-go="${E(c.org_id)}">${E(c.org_name)}</a><span class="r sub">${E(App.L('orgType', c.org_type))}</span></li>`).join('')}</ul>` : ''}
        <details style="margin-top:12px"><summary class="sub" style="cursor:pointer">조직 변경 이력 (${d.history.length}) · 조직장 이력 (${d.leader_history.length})</summary>
          ${App.table([{key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료'}, {key: 'org_name', label: '명칭'}, {key: 'parent_org_id', label: '상위', render: r => E(flat[r.parent_org_id] ? flat[r.parent_org_id].org_name : (r.parent_org_id || ''))}], d.history)}
          <div style="height:8px"></div>${App.table([{key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료'}, {key: 'display_name', label: '조직장'}, {key: 'role', label: '직책'}], d.leader_history, {empty: '조직장 이력 없음'})}</details>`;
      side.querySelectorAll('[data-go]').forEach(a => a.onclick = e => { e.preventDefault(); reveal(a.dataset.go); });
      side.querySelectorAll('[data-op]').forEach(b => b.onclick = () => plan([{op: b.dataset.op, org_id: b.dataset.op === 'CREATE' ? '' : o, parent: b.dataset.op === 'CREATE' ? o : ''}], b.dataset.op === 'CREATE' ? null : o));
    }

    // ------------------------------------------------------------ reorganisation plan builder
    const OPS = {CREATE: '조직 신설', RENAME: '명칭 변경', MOVE: '상위 조직 변경', LEADER: '조직장 변경', CLOSE: '조직 폐지', ASSIGN: '인원 이동'};
    const orgOpts = (ops, sel, blank = '선택') => `<option value="">${blank}</option>` + Object.values(flat).sort((a, b) => a.org_name.localeCompare(b.org_name)).map(o => `<option value="${E(o.org_id)}" ${sel === o.org_id ? 'selected' : ''}>${E(o.org_name)}</option>`).join('')
      + ops.filter(x => x.op === 'CREATE' && x.name).map(x => `<option value="${E(x.name)}" ${sel === x.name ? 'selected' : ''}>(신설) ${E(x.name)}</option>`).join('');
    const label = ref => flat[ref] ? flat[ref].org_name : ref;
    const describe = x => ({CREATE: () => `${E(x.name)} (${E(App.L('orgType', x.org_type))}) 신설 — 상위 ${E(label(x.parent))}`, RENAME: () => `${E(label(x.org_id))} → ${E(x.name)}`, MOVE: () => `${E(label(x.org_id))} 상위 → ${E(label(x.parent))}`,
      LEADER: () => `${E(label(x.org_id))} 조직장 → ${x.employee_id ? E(x._emp || x.employee_id) : '공석'}`, CLOSE: () => `${E(label(x.org_id))} 폐지`, ASSIGN: () => `${E(x._emp || x.employee_id)} → ${E(label(x.org_id))}${x.job_title ? ' · ' + E(x.job_title) : ''}`}[x.op] || (() => x.op))();
    function diffTable(diff) {
      if (!diff || !diff.rows.length) return '<div class="empty">구조 변화 없음</div>';
      return `<div class="hint" style="margin-bottom:6px">${E(diff.from)} → ${E(diff.to)} · 조직 ${diff.orgs_from} → ${diff.orgs_to}개 · 재직 ${diff.headcount_from} → ${diff.headcount_to}명</div>` + App.table([
        {key: 'changes', label: '변화', render: r => r.changes.map(c => `<span class="tag ${c === '신설' ? 't-ok' : c === '폐지' ? 't-bad' : 't-warn'}">${E(c)}</span>`).join(' ')},
        {key: 'org', label: '조직', render: r => r.before_name && r.after_name && r.before_name !== r.after_name ? `${E(r.before_name)} → <b>${E(r.after_name)}</b>` : `<b>${E(r.after_name || r.before_name)}</b>`},
        {key: 'parent', label: '상위', render: r => r.before_parent !== r.after_parent && r.before && r.after ? `${E(label(r.before_parent))} → ${E(label(r.after_parent))}` : E(label(r.after_parent || r.before_parent))},
        {key: 'leader', label: '조직장', render: r => r.before_leader !== r.after_leader ? `${E(r.before_leader || '—')} → ${E(r.after_leader || '—')}` : E(r.after_leader || '')},
        {key: 'hc', label: '직속 인원', render: r => r.before_direct !== r.after_direct ? `${r.before_direct ?? '—'} → <b>${r.after_direct ?? '—'}</b>` : String(r.after_direct ?? '')}], diff.rows);
    }
    function plan(seed = [], focusOrg = null) {
      const ops = [];
      const m = App.modal({title: '조직개편 요청', wide: true, okLabel: '결재 요청', footNote: '한 효력일의 작업을 묶어 한 번에 승인·반영 (실패 시 전체 롤백)',
        body: `<div class="form">${App.fields([{name: 'effective_date', label: '개편 효력일', type: 'date', required: true, hint: '기존 조직 버전은 전날까지로 종료되고 새 버전이 시작됩니다'}])}</div>
          <div class="sect"><h3>작업 목록</h3></div><div data-ops></div>
          <div class="panel" style="margin-top:10px;background:var(--surface-2)"><div class="filters" style="margin:0"><label>작업 추가<select data-newop>${Object.entries(OPS).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select></label><span data-opf style="display:contents"></span><button type="button" class="sm" data-addop>추가</button></div></div>
          <div style="margin-top:10px"><button type="button" class="sm" data-pv>영향 미리보기</button></div><div data-impact></div>`,
        onOk: async m => {
          const p = {effective_date: App.read(m.body).effective_date, ops: ops.map(({_emp, ...x}) => x)};
          if (!ops.length) throw new Error('작업을 하나 이상 추가하세요');
          const pv = await App.api('/api/corehr/preview', {method: 'POST', body: {type: 'ORG_REORG', payload: p}}); showImpact(pv); if (!pv.ok) return false;
          await App.api('/api/corehr/requests', {method: 'POST', body: {type: 'ORG_REORG', payload: p}}); App.toast('조직개편 결재 요청했습니다. 승인되면 효력일 기준으로 반영됩니다.');
        }});
      const B = m.body;
      const opFields = op => ({
        CREATE: `<label>조직명<input data-k="name"></label><label>상위 조직<select data-k="parent">${orgOpts(ops, focusOrg || (seed[0] && seed[0].parent))}</select></label><label>유형<select data-k="org_type"><option value="TEAM">팀</option><option value="GROUP">그룹</option></select></label>`,
        RENAME: `<label>조직<select data-k="org_id">${orgOpts(ops, focusOrg)}</select></label><label>새 명칭<input data-k="name"></label>`,
        MOVE: `<label>조직<select data-k="org_id">${orgOpts(ops, focusOrg)}</select></label><label>새 상위 조직<select data-k="parent">${orgOpts(ops, '')}</select></label>`,
        LEADER: `<label>조직<select data-k="org_id">${orgOpts(ops, focusOrg)}</select></label><label style="min-width:220px">새 조직장 (비우면 공석)<div class="picker" data-picker="employee"><input data-label placeholder="이름·사번 검색" autocomplete="off"><input type="hidden" data-k="employee_id"><div class="opts"></div></div></label>`,
        CLOSE: `<label>조직<select data-k="org_id">${orgOpts(ops, focusOrg)}</select></label><span class="hint">소속 인원은 같은 요청에서 '인원 이동'으로 옮겨야 합니다</span>`,
        ASSIGN: `<label style="min-width:220px">직원<div class="picker" data-picker="employee"><input data-label placeholder="이름·사번 검색" autocomplete="off"><input type="hidden" data-k="employee_id"><div class="opts"></div></div></label><label>이동 조직<select data-k="org_id">${orgOpts(ops, '')}</select></label><label>직무(선택)<input data-k="job_title"></label>`,
      })[op];
      const drawF = () => { B.querySelector('[data-opf]').innerHTML = opFields(B.querySelector('[data-newop]').value); App.attachPickers(B.querySelector('[data-opf]')); };
      const drawOps = () => { B.querySelector('[data-ops]').innerHTML = ops.length ? `<ul class="list-plain">${ops.map((x, i) => `<li><span class="tag t-mute">${i + 1}</span><b>${E(OPS[x.op])}</b> ${describe(x)}<button type="button" class="ghost sm r" data-rm="${i}">삭제</button></li>`).join('')}</ul>` : '<div class="empty">작업을 추가하세요</div>';
        B.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => { ops.splice(+b.dataset.rm, 1); drawOps(); drawF(); }); };
      const showImpact = pv => { B.querySelector('[data-impact]').innerHTML = pv.ok ? `<div class="okmsg">검증 통과 — 승인 시 아래처럼 바뀝니다.</div>${diffTable(pv.org_diff)}${App.dev(pv.changes, '변경 상세')}` : App.impactHtml(pv); };
      B.querySelector('[data-newop]').onchange = drawF;
      B.querySelector('[data-addop]').onclick = () => {
        const op = B.querySelector('[data-newop]').value, x = {op};
        B.querySelectorAll('[data-opf] [data-k]').forEach(i => { if (i.value.trim()) x[i.dataset.k] = i.value.trim(); });
        const lab = B.querySelector('[data-opf] [data-label]'); if (lab && x.employee_id) x._emp = lab.value;
        const need = {CREATE: ['name', 'parent'], RENAME: ['org_id', 'name'], MOVE: ['org_id', 'parent'], LEADER: ['org_id'], CLOSE: ['org_id'], ASSIGN: ['employee_id', 'org_id']}[op];
        if (need.some(k => !x[k])) { App.toast('필수 항목을 입력하세요', true); return; }
        if (op === 'CREATE' && !x.org_type) x.org_type = 'TEAM';
        ops.push(x); drawOps(); drawF(); B.querySelector('[data-impact]').innerHTML = '';
      };
      B.querySelector('[data-pv]').onclick = async () => { const p = {effective_date: App.read(B).effective_date, ops: ops.map(({_emp, ...x}) => x)};
        if (!p.effective_date || !ops.length) { App.toast('효력일과 작업을 입력하세요', true); return; }
        try { showImpact(await App.api('/api/corehr/preview', {method: 'POST', body: {type: 'ORG_REORG', payload: p}})); } catch (e) { B.querySelector('[data-impact]').innerHTML = `<div class="errbox">${E(e.message)}</div>`; } };
      if (seed.length) B.querySelector('[data-newop]').value = seed[0].op;
      drawOps(); drawF();
    }

    // ------------------------------------------------------------ Excel reorg upload
    function excel() {
      const m = App.modal({title: 'Excel 조직개편', wide: true, body: `<ol class="sub" style="padding-left:18px;margin-top:0"><li><a href="/api/excel/templates/org">양식 다운로드</a> (작성 안내 시트 포함)</li><li>작성한 파일 업로드 → 행별 검증과 전체 반영 검증</li><li>오류가 없으면 결재 요청 → 다른 승인자가 승인하면 한 번에 반영</li></ol>
        <div class="filters"><input type="file" accept=".xlsx" data-file aria-label="엑셀 파일"><button type="button" class="primary sm" data-up>업로드·검증</button></div><div data-res></div>`});
      const B = m.body;
      B.querySelector('[data-up]').onclick = async () => {
        const f = B.querySelector('[data-file]').files[0]; if (!f) { App.toast('파일을 선택하세요', true); return; }
        const res = B.querySelector('[data-res]'); res.innerHTML = '<div class="hint">검증 중…</div>';
        try {
          const r = await App.api('/api/excel/imports', {method: 'POST', body: await f.arrayBuffer(), headers: {'X-Filename': f.name, 'X-Module': 'org_reorg'}});
          res.innerHTML = `<div class="${r.status === 'VALIDATED' ? 'okmsg' : 'errbox'}">${r.status === 'VALIDATED' ? '검증 통과' : '오류가 있어 반영할 수 없습니다 — 파일을 고쳐 다시 업로드하세요'} · ${Object.entries(r.counts).map(([k, v]) => `${App.L('status', k)} ${v}`).join(' · ')}</div>`
            + App.table([{key: 'row_no', label: '행'}, {key: 'action', label: '판정', render: x => App.statusTag(x.action)}, {key: '작업', label: '작업'}, {key: '조직코드', label: '조직', render: x => E(x['조직코드'] || x['조직명'])}, {key: '상위조직', label: '상위'}, {key: '사번', label: '사번'},
              {key: 'errors', label: '오류·조치', render: x => x.errors.map(e => `<div class="err">${E(e)}</div>`).join('')}], r.rows)
            + (r.org_diff ? `<div class="sect"><h3>반영 후 변화 (${E(r.rows[0]['효력일'])})</h3></div>${diffTable(r.org_diff)}` : '')
            + (r.status === 'VALIDATED' ? '<div style="margin-top:12px;text-align:right"><button class="primary" data-submit>결재 요청</button></div>' : '');
          const sb = res.querySelector('[data-submit]');
          if (sb) sb.onclick = async () => { sb.disabled = true; try { await App.api(`/api/excel/imports/${r.batch_id}/submit`, {method: 'POST'}); App.toast('조직개편 결재 요청했습니다'); m.close(true); } catch (e) { App.toast(e.message, true); sb.disabled = false; } };
        } catch (e) { res.innerHTML = `<div class="errbox">${E(e.message)}</div>`; }
      };
    }

    // ------------------------------------------------------------ compare
    function compare() {
      const m = App.modal({title: '개편 전후 비교', wide: true, okLabel: '비교', body: `<div class="form">${App.fields([{name: 'from', label: '이전 기준일', type: 'date', required: true, value: asOf}, {name: 'to', label: '이후 기준일', type: 'date', required: true}])}</div><div data-res></div>`,
        onOk: async m => { const v = App.read(m.body); const r = await App.api(`/api/org/compare?from=${v.from}&to=${v.to}`); m.body.querySelector('[data-res]').innerHTML = diffTable(r); return false; }});
    }

    // ------------------------------------------------------------ toolbar
    const vp = document.getElementById('vp');
    const zoom = s => { scale = Math.max(.3, Math.min(1.6, s)); draw(); };
    document.getElementById('zi').onclick = () => zoom(scale + .1);
    document.getElementById('zo').onclick = () => zoom(scale - .1);
    document.getElementById('fit').onclick = () => { scale = 1; draw(); const cv = document.getElementById('cv'); zoom(Math.min(1, (vp.clientWidth - 20) / cv.scrollWidth, (vp.clientHeight - 20) / cv.scrollHeight)); vp.scrollTo(0, 0); };
    document.getElementById('ctr').onclick = () => chart && chart.roots.length && center(selected || chart.roots[0].org_id);
    // drag = pan the view only (never moves an org or a person); a press that moves > 5px is a drag and its click is swallowed
    let drag = null, dragged = false;
    vp.addEventListener('mousedown', e => { if (e.button !== 0 || e.target.closest('a, button, input')) return;
      drag = {x: e.clientX, y: e.clientY, l: vp.scrollLeft, t: vp.scrollTop}; dragged = false; });
    addEventListener('mousemove', e => { if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!dragged && Math.hypot(dx, dy) > 5) { dragged = true; vp.classList.add('panning'); }
      if (dragged) { e.preventDefault(); vp.scrollLeft = drag.l - dx; vp.scrollTop = drag.t - dy; } });
    addEventListener('mouseup', () => { drag = null; vp.classList.remove('panning'); });
    vp.addEventListener('click', e => { if (dragged) { e.stopPropagation(); e.preventDefault(); dragged = false; } }, true);
    vp.addEventListener('wheel', e => { e.preventDefault();                  // wheel = zoom around the cursor
      const r = vp.getBoundingClientRect(), px = e.clientX - r.left + vp.scrollLeft, py = e.clientY - r.top + vp.scrollTop, old = scale;
      zoom(scale * (e.deltaY < 0 ? 1.1 : 1 / 1.1)); const k = scale / old;
      vp.scrollLeft = px * k - (e.clientX - r.left); vp.scrollTop = py * k - (e.clientY - r.top); }, {passive: false});
    document.getElementById('expAll').onclick = () => { Object.keys(flat).forEach(o => expanded.add(o)); draw(); };
    document.getElementById('colAll').onclick = () => { expanded = new Set(chart.roots.map(r => r.org_id)); draw(); };
    document.getElementById('asof').onchange = e => e.target.value && setDate(e.target.value);
    document.getElementById('todayBtn').onclick = () => setDate(today);
    const si = document.getElementById('osearch'), sr = document.getElementById('sres'); let st = null;
    si.oninput = () => { clearTimeout(st); const q = si.value.trim().toLowerCase(); if (!q) { sr.classList.remove('open'); return; }
      st = setTimeout(async () => {
        const orgsHit = Object.values(flat).filter(o => o.org_name.toLowerCase().includes(q) || o.org_id.toLowerCase() === q).slice(0, 8);
        let emps = []; try { emps = (await App.api('/api/search?q=' + encodeURIComponent(q))).employees.filter(e => e.status !== 'TERMINATED').slice(0, 8); } catch (e) { /* no directory permission */ }
        sr.innerHTML = orgsHit.map(o => `<div data-org="${E(o.org_id)}">${E(o.org_name)}<small>${E(App.L('orgType', o.org_type))}</small></div>`).join('') + emps.map(e => `<div data-emp="${E(e.employee_id)}">${E(e.display_name)}<small>${E(e.org_name || '')}</small></div>`).join('') || '<div class="muted">결과 없음</div>';
        sr.classList.add('open');
        sr.querySelectorAll('[data-org]').forEach(x => x.onmousedown = () => { sr.classList.remove('open'); reveal(x.dataset.org); });
        sr.querySelectorAll('[data-emp]').forEach(x => x.onmousedown = async () => { sr.classList.remove('open'); const e = await App.api(`/api/employees/${x.dataset.emp}?as_of=${asOf}`); if (e.basic.org_id && flat[e.basic.org_id]) reveal(e.basic.org_id); else App.toast('기준일에 소속 조직이 없습니다', true); });
      }, 150); };
    si.onblur = () => setTimeout(() => sr.classList.remove('open'), 150);
    document.getElementById('cmpBtn').onclick = compare;
    const pb = document.getElementById('planBtn'); if (pb) pb.onclick = () => plan();
    const xb = document.getElementById('xlBtn'); if (xb) xb.onclick = excel;
    await load();
    const focus = App.qs.get('focus'); if (focus && flat[focus]) reveal(focus);
  }});
