/* 평가 캘리브레이션: 제안 등급(평가자) → 조정 등급(캘리브레이션) → 일괄 확정. 본부별 분포를 참고 분포(HR 입력, 강제 없음)와 비교.
   보상 권한이 있으면 등급별 인상률(사용자 입력 가정)로 인건비 영향을 미리 봅니다 — 저장·반영 없음. */
App.page({title: '캘리브레이션', crumb: [['performance.html', '평가 관리'], '캘리브레이션'], desc: '본인 평가 → 조직장 평가 → 캘리브레이션(차수) → 확정. 본부별 분포를 비교한 뒤 일괄 확정합니다. 등급은 사람이 정하며 점수로 계산하지 않습니다',
  render: async (el, {today}) => {
    const E = App.esc, F = App.fmt, qs = App.qs, D = App.ds;
    let year = +(qs.get('year') || today.slice(0, 4)), div = qs.get('div') || '', st = qs.get('st') || 'OPEN';
    let d = await App.api(`/api/performance/calibration?year=${year}`);
    const dirty = new Map();
    const pct = (n, t) => t ? Math.round(n / t * 1000) / 10 : 0;
    function bar(counts, total) {
      return `<div class="ds-dist cb-mini" title="${d.grades.map(g => `${g} ${counts[g]}`).join(' · ')}"><div class="bar">${d.grades.map(g => counts[g] ? `<i style="flex:${counts[g]};--g:var(--ds-grade-${g.toLowerCase()})"></i>` : '').join('')}</div></div>`;
    }
    function draw() {
      const rows = d.rows.filter(r => (!div || r.division === div) && (st === 'ALL' || (st === 'OPEN') === (r.status !== 'FINAL')));
      const sum = d.summary.filter(s => !div || s.division === div || s.division === '전체');
      const mg = d.can_manage, n = s => d.rows.filter(s).length;
      el.innerHTML = `<form id="f" class="ds-filterbar" role="search">
          <label>평가연도<select name="year">${d.years.map(y => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select></label>
          <label>본부<select name="div"><option value="">전체</option>${[...new Set(d.rows.map(r => r.division))].sort().map(v => `<option ${v === div ? 'selected' : ''}>${E(v)}</option>`).join('')}</select></label>
          <label>상태<select name="st"><option value="OPEN" ${st === 'OPEN' ? 'selected' : ''}>진행 중</option><option value="ALL" ${st === 'ALL' ? 'selected' : ''}>전체</option></select></label></form>
        ${D.stats([{label: '대상', value: F(d.rows.length)}, {label: '조직장 평가 입력', value: F(n(r => r.proposed_grade || r.status === 'FINAL')), meter: pct(n(r => r.proposed_grade || r.status === 'FINAL'), d.rows.length)},
          {label: '캘리브레이션 단계', value: F(n(r => r.status === 'CALIBRATION'))}, {label: '확정', value: F(n(r => r.status === 'FINAL')), meter: pct(n(r => r.status === 'FINAL'), d.rows.length), sub: `완료율 ${F(pct(n(r => r.status === 'FINAL'), d.rows.length), 1)}%`}])}
        ${D.callout(E(d.note))}

      <div class="panel"><div class="sect"><h3>본부별 등급 분포</h3><span class="hint">현재 등급 = 확정 → 캘리브레이션 → 조직장 평가 순으로 있는 값</span>
        ${mg ? '<div class="acts"><button class="sm" id="guide">참고 분포 설정</button></div>' : ''}</div>
        ${App.table([{key: 'division', label: '본부', render: s => s.division === '전체' ? '<b>전체</b>' : E(s.division)}, {key: 'n', label: '대상', num: 1}, {key: 'graded', label: '등급 있음', num: 1},
          ...d.grades.map(g => ({key: g, label: g, num: 1, render: s => `${F(s.current[g])} <span class="muted">${s.graded ? F(pct(s.current[g], s.graded), 1) + '%' : ''}</span>`})),
          {key: '_b', label: '분포', render: s => bar(s.current, s.graded)}], sum, {empty: '대상 없음'})}
        ${d.guide ? `<div class="note">참고 분포 (${year}, HR 입력 · 비교용): ${d.grades.map(g => `${g} ${d.guide[g] ?? '—'}%`).join(' · ')}</div>` : '<div class="hint">참고 분포가 설정되지 않았습니다. 회사 가이드가 있으면 입력해 비교할 수 있습니다(강제 없음).</div>'}
        <div class="cb-legend">${d.grades.map(g => `<span>${D.grade(g)}</span>`).join('')}<span class="muted">막대 = 등급 비율 (S 진함 → D 옅음)</span></div></div>

      ${d.can_pay ? `<div class="panel"><div class="sect"><h3>보상 영향 미리보기</h3><span class="hint">등급별 인상률은 직접 입력하는 가정값입니다 · 저장·반영 없음</span></div>
        <form id="pf">${D.fgrid(d.grades.map(g => ({name: g, label: `${g} 인상률 %`, type: 'number'})), {}, {cols: 5})}${D.actbar('<button class="primary">계산</button>', '빈 칸 = 그 등급은 계산에서 제외')}</form><div id="pres"></div></div>` : ''}

      <div class="panel"><div class="sect"><h3>대상자</h3>
        ${mg ? `<div class="acts"><button class="ghost" id="all">전체 선택</button>${D.menu('선택 항목 처리', [{act: 'toCal', label: '선택 → 캘리브레이션', hint: '검토 중 → 캘리브레이션 단계'}, {act: 'toRound', label: '선택 → 다음 차수', hint: '캘리브레이션 상태만'}, {act: 'toFin', label: '선택 → 확정', hint: '확정 후 잠김 · 정정 절차로만 변경'}])}<button id="save" class="primary">입력 저장</button></div>` : ''}</div>
        <div class="hint">본인 평가(자기평가서 기준)는 검토 단계까지, 조직장 평가는 확정 전까지, 캘리브레이션 등급은 캘리브레이션 단계에서만 입력합니다. 모든 입력은 확정 전까지 수정할 수 있고, 수정할 때마다 이력이 남습니다. 2차·3차 회의는 '다음 차수'로 시작합니다. 확정하면 캘리브레이션 등급(없으면 조직장 평가)이 최종 등급이 되고 잠깁니다.</div>
        <div class="ds-input cb-list">${App.table([
          ...(mg ? [{key: '_c', label: '선택', render: r => r.status === 'FINAL' ? '' : `<input type="checkbox" data-sel="${E(r.review_id)}" data-st="${E(r.status)}">`}] : []),
          {key: 'display_name', label: '이름', render: r => `<a class="nw" href="review.html?id=${encodeURIComponent(r.review_id)}">${E(r.display_name)}</a> <span class="muted">${E(r.employee_id)}</span>`},
          {key: 'division', label: '본부'}, {key: 'org_name', label: '조직'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)},
          {key: 'performance_score', label: '성과', num: 1}, {key: 'competency_score', label: '역량', num: 1}, {key: 'prev_grade', label: `${year - 1} 등급`, render: r => r.prev_grade ? D.grade(r.prev_grade) : ''},
          {key: 'self_grade', label: '본인 평가', render: r => sel(r, 'self_grade', mg && (r.status === 'DRAFT' || r.status === 'IN_REVIEW'))},
          {key: 'proposed_grade', label: '조직장 평가', render: r => sel(r, 'proposed_grade', mg && r.status !== 'FINAL')},
          {key: 'calibrated_grade', label: '캘리브레이션', render: r => sel(r, 'calibrated_grade', mg && r.status === 'CALIBRATION') + (r.cal_round ? ` <span class="tag t-mute">${r.cal_round}차</span>` : '')},
          {key: 'final_grade', label: '최종', render: r => r.final_grade ? D.grade(r.final_grade) : ''},
          {key: 'note', label: '조정 사유', render: r => mg && r.status === 'CALIBRATION' ? `<input data-k="note" data-r="${E(r.review_id)}" value="${E(r.note || '')}" style="width:150px">` : E(r.note || '')}],
          rows, {empty: '해당 없음'})}</div></div>`;
      wire();
    }
    function sel(r, k, editable) {
      if (!editable) return r[k] ? D.grade(r[k], {draft: true}) : '<span class="blank">—</span>';
      return `<select data-k="${k}" data-r="${E(r.review_id)}" aria-label="${({self_grade: '본인 평가', proposed_grade: '조직장 평가', calibrated_grade: '캘리브레이션'})[k]}"><option value="">—</option>${d.grades.map(g => `<option ${r[k] === g ? 'selected' : ''}>${g}</option>`).join('')}</select>`;
    }
    async function reload() { d = await App.api(`/api/performance/calibration?year=${year}`); dirty.clear(); draw(); }
    function wire() {
      const f = document.getElementById('f');
      f.onchange = async () => { const v = App.form(f); div = v.div; st = v.st; history.replaceState(null, '', '?' + new URLSearchParams({year: v.year, ...(div ? {div} : {}), st}));
        if (+v.year !== year) { year = +v.year; await reload(); } else draw(); };
      el.querySelectorAll('[data-k]').forEach(i => i.addEventListener(i.tagName === 'SELECT' ? 'change' : 'input', () => {
        const x = dirty.get(i.dataset.r) || {review_id: i.dataset.r}; x[i.dataset.k] = i.value; dirty.set(i.dataset.r, x); }));
      const all = document.getElementById('all');
      if (all) all.onclick = () => { const cs = [...el.querySelectorAll('[data-sel]')], on = !cs.every(c => c.checked); cs.forEach(c => { c.checked = on; }); };
      const on = (id, fn) => { const b = document.getElementById(id) || el.querySelector(`[data-act="${id}"]`); if (b) b.onclick = fn; };
      on('save', save);
      on('toCal', () => move('CALIBRATION', 'IN_REVIEW', '캘리브레이션 단계로 넘깁니다. 이후 조정 등급을 입력할 수 있습니다.'));
      on('toRound', () => { const ids = [...el.querySelectorAll('[data-sel]:checked')].filter(c => c.dataset.st === 'CALIBRATION').map(c => c.dataset.sel);
        if (!ids.length) { App.toast('캘리브레이션 상태인 대상을 선택하세요', true); return; }
        App.modal({title: '다음 차수 캘리브레이션', okLabel: '시작', body: `<div class="note">선택한 ${ids.length}명의 캘리브레이션을 다음 차수(2차, 3차 …)로 넘깁니다. 현재 등급을 그대로 가져가며, 이후 바꾸는 값은 새 차수의 등급으로 기록됩니다. 같은 차수 안에서 바꾸면 그 차수의 수정으로 기록됩니다.</div>
          <div class="form">${App.fields([{name: 'note', label: '회의·사유', placeholder: '예: 전사 2차 회의'}])}</div>`,
          onOk: async m => { if (dirty.size && !(await save())) return false; await App.api('/api/performance/calibration/next-round', {method: 'POST', body: {review_ids: ids, ...App.read(m.body)}}); App.toast('다음 차수를 시작했습니다'); await reload(); }}); });
      on('toFin', () => move('FINAL', 'CALIBRATION', '선택한 평가를 확정합니다. 조정 등급(없으면 제안 등급)이 최종 등급이 되고, 이후 변경은 정정 절차로만 가능합니다.'));
      on('guide', guideModal);
      const pf = document.getElementById('pf');
      if (pf) pf.onsubmit = async e => { e.preventDefault(); const box = document.getElementById('pres');
        try { const p = await App.api('/api/performance/calibration/pay-preview', {method: 'POST', body: {year, guide: App.form(pf)}});
          const ex = p.excluded;
          box.innerHTML = `<div class="note">${E(p.assumption)} ${E(p.basis)}</div>`
            + (() => { const piv = {};
                p.rows.filter(b => !div || b.division === div || b.division === '전체').forEach(b => { const k = b.division + '|' + b.currency;
                  const x = piv[k] || (piv[k] = {division: b.division, currency: b.currency}); x[b.grade] = b; });
                return App.table([{key: 'division', label: '본부', render: x => x.division === '전체' ? '<b>전체</b>' : E(x.division)}, {key: 'currency', label: '통화'},
                  ...d.grades.map(g => ({key: g, label: `${g} 증가액`, num: 1, render: x => x[g] ? `${F(x[g].increase)} <span class="muted">(${x[g].n})</span>` : ''})),
                  {key: '_n', label: '인원', num: 1, render: x => F(x['합계'].n)}, {key: '_b', label: '현재 Base 합계', num: 1, render: x => F(x['합계'].base)},
                  {key: '_i', label: '연간 증가액', num: 1, render: x => `<b>${F(x['합계'].increase)}</b>`}, {key: '_p', label: '증가율 %', num: 1, render: x => F(x['합계'].increase_pct, 2)}],
                  Object.values(piv), {empty: '계산 대상 없음'}); })()
            + `<div class="hint">제외: 등급 없음 ${F(ex.no_grade)}명 · 인상률 미입력 등급 ${F(ex.no_pct)}명 · 재직/보상 이력 없음 ${F(ex.no_comp)}명. 실제 반영은 보상 관리 → 연봉조정 라운드에서 결재 후 이루어집니다.</div>`; }
        catch (x) { box.innerHTML = `<div class="errbox">${E(x.message)}</div>`; } };
    }
    async function save() {
      if (!dirty.size) { App.toast('변경 없음'); return true; }
      try { const r = await App.api('/api/performance/calibration', {method: 'PUT', body: {items: [...dirty.values()]}}); App.toast(`저장했습니다 (${r.changed}건)`); await reload(); return true; }
      catch (e) { App.toast(e.message, true); return false; }
    }
    function move(to, from, msg) {
      const ids = [...el.querySelectorAll('[data-sel]:checked')].filter(c => c.dataset.st === from).map(c => c.dataset.sel);
      if (!ids.length) { App.toast(`${from === 'IN_REVIEW' ? '검토 중' : '캘리브레이션'} 상태인 대상을 선택하세요`, true); return; }
      App.modal({title: to === 'FINAL' ? '평가 확정' : '캘리브레이션 시작', okLabel: to === 'FINAL' ? '확정' : '진행', body: `<div class="${to === 'FINAL' ? 'warnbox' : 'note'}">${E(msg)} 대상 ${ids.length}명.${dirty.size ? ' 저장하지 않은 입력을 먼저 저장합니다.' : ''}</div>`,
        onOk: async () => { if (dirty.size && !(await save())) return false; await App.api('/api/performance/calibration/move', {method: 'POST', body: {review_ids: ids, to}}); App.toast('반영했습니다'); await reload(); }});
    }
    function guideModal() {
      App.modal({title: `참고 분포 설정 — ${year}`, okLabel: '저장', body: `<div class="note">회사 가이드가 있을 때만 입력하세요. 비교용으로만 표시되며 등급 입력을 막지 않습니다. 모두 비우면 삭제됩니다. 합계 100%.</div>
        <div class="form">${App.fields(d.grades.map(g => ({name: g, label: `${g} (%)`, type: 'number', value: d.guide ? d.guide[g] ?? '' : ''})))}</div>`,
        onOk: async m => { const v = App.read(m.body); const g = Object.values(v).some(x => x !== '' && x !== null) ? v : null;
          d = await App.api('/api/performance/calibration/guide', {method: 'PUT', body: {year, guide: g}}); App.toast('저장했습니다'); draw(); }});
    }
    draw();
  }});
