/* HR Calendar: month view over dates already in the DB (GET /api/calendar). Read-only; nothing is registered here. */
App.page({title: 'HR Calendar', desc: '입퇴사·휴복직·채용·평가·보상·VISA·전문연구요원·인사발령 일정을 기존 데이터에서 자동으로 모아 보여줍니다. 데이터가 없는 일정은 만들지 않습니다.',
  render: async (el, {today}) => {
  const E = App.esc;
  let ym = /^\d{4}-\d{2}$/.test(App.qs.get('m') || '') ? App.qs.get('m') : today.slice(0, 7);
  let off = new Set((App.qs.get('off') || '').split(',').filter(Boolean)), sel = null, data = null;
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const chip = (e, full) => `<a class="cal-ev" href="${E(e.link || '#')}" style="--c:${App.CAL_COLORS[e.group]}" title="${E(e.label)}${e.name ? ' · ' + E(e.name) : ''}${e.detail ? ' · ' + E(e.detail) : ''}">
      <b>${E(full ? e.label : e.short)}</b>${e.name ? ' ' + E(e.name) : e.ref ? ' ' + E(e.ref) : ''}</a>`;
  // same day + same kind, 3 or more -> one expandable row (approved #5)
  const fold = list => { const out = [], seen = {};
    list.forEach(e => { const k = e.date + '|' + e.label, n = list.filter(x => x.date + '|' + x.label === k).length;
      if (n < 3) out.push(e); else if (!seen[k]) { seen[k] = 1; out.push({many: list.filter(x => x.date + '|' + x.label === k), ...e}); } }); return out; };
  const chipN = (e, full) => e.many ? `<span class="cal-ev cal-n" style="--c:${App.CAL_COLORS[e.group]}" title="${E(e.label)} ${e.many.length}건"><b>${E(full ? e.label : e.short)}</b> ${e.many.length}건</span>` : chip(e, full);
  const sync = () => { const u = new URLSearchParams(location.search); u.set('m', ym); off.size ? u.set('off', [...off].join(',')) : u.delete('off'); history.replaceState(null, '', '?' + u); };
  const draw = () => {
    const [y, m] = ym.split('-').map(Number), first = new Date(y, m - 1, 1), start = new Date(first); start.setDate(1 - first.getDay());
    const evs = data.events.filter(e => !off.has(e.group)), by = {};
    evs.forEach(e => (by[e.date] = by[e.date] || []).push(e));
    const groups = Object.entries(data.groups).map(([g, label]) => ({g, label, n: data.events.filter(e => e.group === g).length, ok: data.types.some(t => t.group === g && t.allowed)})).filter(x => x.ok);
    let cells = '';
    const ncell = Math.ceil((first.getDay() + new Date(y, m, 0).getDate()) / 7) * 7;
    for (let i = 0; i < ncell; i++) {
      const d = new Date(start); d.setDate(start.getDate() + i); const k = iso(d), list = by[k] || [];
      cells += `<div class="cal-d${d.getMonth() !== m - 1 ? ' out' : ''}${k === today ? ' today' : ''}${k === sel ? ' sel' : ''}${[0, 6].includes(d.getDay()) ? ' we' : ''}" data-d="${k}">
        <span class="n">${d.getDate()}</span>${(f => f.slice(0, 3).map(e => chipN(e)).join('') + (f.length > 3 ? `<button class="cal-more" data-d="${k}">+${f.length - 3}건</button>` : ''))(fold(list))}</div>`;
    }
    const day = sel ? (by[sel] || []) : evs.filter(e => e.date.startsWith(ym));
    const unav = data.types.filter(t => t.unavailable);
    el.querySelector('#calb').innerHTML = `<div class="cal-head"><button id="prev" aria-label="이전 달">‹</button><h2>${y}년 ${m}월</h2><button id="next" aria-label="다음 달">›</button>
        <button id="tod" class="sm">오늘</button><span class="muted cal-cnt">이번 달 ${evs.filter(e => e.date.startsWith(ym)).length}건</span></div>
      <div class="cal-filter">${groups.map(x => `<label class="cal-f${off.has(x.g) ? ' off' : ''}" style="--c:${App.CAL_COLORS[x.g]}"><input type="checkbox" data-g="${x.g}" ${off.has(x.g) ? '' : 'checked'}><i></i>${E(x.label)} <small>${x.n}</small></label>`).join('')}</div>
      <div class="cal-wrap"><div class="cal"><div class="cal-w">${['일', '월', '화', '수', '목', '금', '토'].map(w => `<span>${w}</span>`).join('')}</div><div class="cal-g">${cells}</div></div>
        <aside class="cal-side panel"><h2>${sel ? E(sel) + ' 일정' : `${m}월 전체 일정`}</h2>${sel ? '<button class="sm" id="clr">선택 해제</button>' : '<div class="sub">날짜를 누르면 그날 일정만 봅니다</div>'}
          <div class="cal-list">${day.length ? fold(day).map(e => { const dt = sel ? '' : `<span class="dt">${E(e.date.slice(5))}</span>`;
            return e.many ? `<details class="cal-li cal-grp" style="--c:${App.CAL_COLORS[e.group]}"><summary>${dt}${chipN(e, 1)} <span class="muted">펼치기</span></summary>${e.many.map(x => `<div class="cal-sub">${chip(x, 1)}${x.detail ? `<div class="dd">${E(x.detail)}</div>` : ''}</div>`).join('')}</details>`
              : `<div class="cal-li" style="--c:${App.CAL_COLORS[e.group]}">${dt}${chip(e, 1)}${e.detail ? `<div class="dd">${E(e.detail)}</div>` : ''}</div>`; }).join('') : '<div class="empty">일정 없음</div>'}</div></aside></div>
      ${unav.length ? `<div class="hint">표시하지 않는 일정: ${unav.map(t => E(t.unavailable)).join(' · ')}. 보이는 일정 유형은 계정 권한에 따라 다릅니다.</div>` : ''}`;
    const go = d => { const [yy, mm] = ym.split('-').map(Number), x = new Date(yy, mm - 1 + d, 1); ym = iso(x).slice(0, 7); sel = null; load(); };
    el.querySelector('#prev').onclick = () => go(-1); el.querySelector('#next').onclick = () => go(1);
    el.querySelector('#tod').onclick = () => { ym = today.slice(0, 7); sel = today; load(); };
    el.querySelectorAll('.cal-filter input').forEach(c => c.onchange = () => { c.checked ? off.delete(c.dataset.g) : off.add(c.dataset.g); sync(); draw(); });
    el.querySelectorAll('.cal-d').forEach(c => c.onclick = e => { if (e.target.closest('a')) return; sel = c.dataset.d === sel ? null : c.dataset.d; draw(); });
    const clr = el.querySelector('#clr'); if (clr) clr.onclick = () => { sel = null; draw(); };
  };
  const load = async () => {
    sync();
    const [y, m] = ym.split('-').map(Number), a = new Date(y, m - 1, 1), b = new Date(y, m, 0);
    a.setDate(1 - a.getDay()); b.setDate(b.getDate() + 6 - b.getDay());          // whole weeks shown in the grid
    data = await App.api(`/api/calendar?from=${iso(a)}&to=${iso(b)}`);
    draw();
  };
  el.innerHTML = '<div id="calb"><div class="empty">불러오는 중…</div></div>';
  await load();
}});
