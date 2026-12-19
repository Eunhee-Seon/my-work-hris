/* Executive Report: frozen weekly snapshots of the Executive Dashboard (report_runs). Same aggregator and renderer as the home, so the
   numbers match; each run keeps its SHA-256 and shows the change against the previous run. HR Lead creates runs; viewers without
   comp analytics get the run without pay figures (server-side). The email preview renders the same run (Phase 9). */
App.page({title: 'Executive Report', crumb: [['summary.html', 'People Analytics'], 'Executive Report'],
  desc: '기준일별로 고정한 Executive Dashboard 스냅샷입니다. 웹 보고서와 이메일은 같은 스냅샷을 사용합니다',
  actions: () => '<a class="btn" href="index.html">실시간 대시보드</a>',
  render: async (el) => {
    const E = App.esc, D = App.ds;
    const list = await App.api('/api/reports/exec/runs');
    let id = App.qs.get('run') || (list.runs[0] && list.runs[0].run_id);
    el.innerHTML = `<div class="ds-filterbar"><label class="grow">보고서 (기준일 · 생성 시각)<select id="pick">${list.runs.map(r => `<option value="${E(r.run_id)}" ${r.run_id === id ? 'selected' : ''}>${E(r.as_of_date)} · ${E(r.created_at.replace('T', ' ').slice(0, 16))} · ${E(r.run_id)}</option>`).join('') || '<option value="">아직 만든 보고서 없음</option>'}</select></label>
      <div class="acts">${list.can_create ? '<button class="primary" id="mk">이번 기준일 스냅샷 만들기</button>' : ''}<a class="btn" id="mail" href="#">이메일 미리보기</a></div></div><div id="rep"></div>`;
    async function show() {
      const box = document.getElementById('rep'), mail = document.getElementById('mail');
      if (!id) { box.innerHTML = D.empty(list.can_create ? '아직 보고서가 없습니다. 스냅샷을 만들면 이 기준일의 수치가 고정됩니다.' : '아직 보고서가 없습니다 (인사팀장이 생성).'); mail.style.display = 'none'; return; }
      history.replaceState(null, '', '?run=' + encodeURIComponent(id));
      mail.style.display = ''; mail.href = `email.html?run=${encodeURIComponent(id)}`;
      const r = await App.api('/api/reports/exec/runs/' + encodeURIComponent(id)), p = r.payload;
      ExecView(box, p, {wow: p.wow, head: D.callout(`스냅샷 ${E(r.run_id)} · 기준일 ${E(r.as_of)} · 생성 ${E(r.created_at.replace('T', ' ').slice(0, 16))} · SHA-256 <code>${E(r.sha256.slice(0, 12))}…</code> · ${p.previous ? `전주 대비 = 직전 스냅샷 ${E(p.previous.as_of)} (${E(p.previous.run_id)})와의 차이` : '첫 스냅샷이라 전주 비교 기준 없음'}`, 'info')});
    }
    document.getElementById('pick').onchange = e => { id = e.target.value; show(); };
    const mk = document.getElementById('mk');
    if (mk) mk.onclick = async () => { mk.disabled = true; try { const r = await App.api('/api/reports/exec/runs', {method: 'POST'}); location.href = 'report.html?run=' + encodeURIComponent(r.run_id); } catch (e) { mk.disabled = false; App.toast(e.message); } };
    await show();
  }});
