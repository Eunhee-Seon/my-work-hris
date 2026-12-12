/* NEXORA HRIS shared UI. All numbers come from the API (no hard-coded figures). All text is escaped. */
const App = (() => {
  const esc = v => v === null || v === undefined ? '' : String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = (v, d = 0) => v === null || v === undefined || v === '' ? '' : (typeof v === 'number' ? v.toLocaleString('ko-KR', {maximumFractionDigits: d}) : v);
  const qs = new URLSearchParams(location.search);

  async function api(path, opts = {}) {
    const o = {credentials: 'same-origin', ...opts, headers: {'X-Requested-With': 'nexora', ...(opts.headers || {})}};
    if (o.body && typeof o.body === 'object' && !(o.body instanceof Blob) && !(o.body instanceof ArrayBuffer)) {
      o.body = JSON.stringify(o.body); o.headers['Content-Type'] = 'application/json';
    }
    const r = await fetch(path, o);
    if (r.status === 401) { location.href = '/login.html?next=' + encodeURIComponent(location.pathname + location.search); throw new Error('401'); }
    const ct = r.headers.get('content-type') || '';
    const body = ct.includes('json') ? await r.json() : await r.blob();
    if (!r.ok) throw new Error((body && body.detail) ? (typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)) : r.status);
    return body;
  }

  const NAV = [
    ['Workspace', [['index.html', 'Executive Summary', null], ['quality.html', '데이터 검증', 'quality']]],
    ['Core HR', [['employees.html', 'Employee Directory', 'directory'], ['corehr.html', '입사·퇴사·발령·휴복직', 'corehr.request|comp.request']]],
    ['Organization', [['org.html', '조직도 (기준일)', 'org']]],
    ['HR Administration', [['certificates.html', '증명서 신청·발급대장', 'cert.request|cert.review']]],
    ['Talent', [['recruiting.html', 'Recruiting', 'recruiting'], ['performance.html', 'Performance', 'performance.view'], ['research.html', 'Research', 'research']]],
    ['Analytics', [['analytics.html', 'People Analytics', 'analytics']]],
    ['Data & Admin', [['excel.html', 'Excel 내보내기·가져오기', 'excel.export|excel.import'], ['audit.html', '감사 로그', 'audit.view']]],
  ];
  const can = (me, perm) => !perm || perm.split('|').some(p => me.actions.includes(p));

  async function page({title, unit = '명', source = 'DB', render}) {
    let me, meta;
    try { [me, meta] = await Promise.all([api('/api/me'), api('/api/meta')]); } catch (e) { return; }
    const here = location.pathname.split('/').pop() || 'index.html';
    const nav = NAV.map(([h, items]) => {
      const links = items.filter(i => can(me, i[2])).map(i => `<a href="${i[0]}" class="${i[0] === here ? 'active' : ''}">${esc(i[1])}</a>`).join('');
      return links ? `<h6>${esc(h)}</h6>${links}` : '';
    }).join('');
    const q = meta.latest_quality, s = meta.latest_snapshot;
    const qtag = q ? (q.fail_count ? `<span class="tag t-bad">검증 FAIL ${q.fail_count}</span>` : `<span class="tag t-ok">검증 PASS</span>${q.warn_count ? ` <span class="tag t-warn">WARN ${q.warn_count}</span>` : ''}`) : '<span class="tag t-mute">검증 미실행</span>';
    document.body.innerHTML = `<div class="shell"><nav class="side"><div class="brand">NEXORA HRIS<small>100% synthetic · demo</small></div>${nav}
      <h6>Account</h6><a href="#" id="logout">로그아웃</a></nav>
      <main><div class="topbar"><h1>${esc(title)}</h1>
      <div class="meta"><span>기준일 <b id="asofLabel">${esc(qs.get('as_of') || meta.business_date)}</b></span><span>단위 ${esc(unit)}</span>
      <span>출처 ${esc(source)}</span><span>${qtag}${q ? ` <span class="src">${esc(q.run_id)}</span>` : ''}</span>
      ${s ? `<span>스냅샷 ${esc(s.status)} <span class="src">${esc(s.run_id)}</span></span>` : ''}</div>
      <div class="user">${esc(me.display_name)} · ${me.roles.map(r => esc(r.role + ':' + r.scope)).join(', ')}</div></div><div id="content"></div></main></div>`;
    document.getElementById('logout').onclick = async e => { e.preventDefault(); await api('/api/auth/logout', {method: 'POST'}); location.href = '/login.html'; };
    const el = document.getElementById('content');
    try { await render(el, {me, meta, asOf: qs.get('as_of') || meta.business_date}); }
    catch (e) { el.innerHTML += `<div class="err">${esc(e.message)}</div>`; }
  }

  function table(cols, rows, {empty = '데이터 없음'} = {}) {
    if (!rows || !rows.length) return `<div class="muted">${esc(empty)}</div>`;
    const th = cols.map(c => `<th class="${c.num ? 'num' : ''}">${esc(c.label || c.key)}</th>`).join('');
    const tb = rows.map(r => '<tr>' + cols.map(c => {
      const v = c.render ? c.render(r) : esc(c.num ? fmt(r[c.key], c.d) : r[c.key]);
      return `<td class="${c.num ? 'num' : ''}">${v === '' || v === null || v === undefined ? '<span class="blank">—</span>' : v}</td>`;
    }).join('') + '</tr>').join('');
    return `<div class="tablewrap"><table><thead><tr>${th}</tr></thead><tbody>${tb}</tbody></table></div>`;
  }
  const tag = (v, map = {}) => `<span class="tag ${map[v] || 't-mute'}">${esc(v)}</span>`;
  const statusTag = v => tag(v, {ACTIVE: 't-ok', ON_LEAVE: 't-info', TERMINATED: 't-mute', PASS: 't-ok', FAIL: 't-bad', WARN: 't-warn', INFO: 't-info',
    PENDING: 't-warn', APPLIED: 't-ok', REJECTED: 't-mute', FAILED: 't-bad', REQUESTED: 't-warn', ISSUED: 't-ok', REVOKED: 't-bad', SUPERSEDED: 't-mute',
    FINAL: 't-ok', IN_REVIEW: 't-warn', CALIBRATION: 't-info', PUBLISHED: 't-ok', VALIDATED: 't-ok', COMMITTED: 't-ok', NEW: 't-info', SAME: 't-mute', ERROR: 't-bad',
    UNKNOWN: 't-warn', KNOWN: 't-ok'});
  const form = el => Object.fromEntries([...new FormData(el)].filter(([, v]) => v !== '').map(([k, v]) => [k, v]));
  function chart(el, option) {
    if (!window.echarts) { el.innerHTML = '<div class="muted">차트 라이브러리(오프라인) 미로드 — 아래 표를 참조</div>'; return; }
    const c = echarts.init(el); c.setOption({color: ['#2f6fd6', '#e0702e', '#14a37f', '#c99a06', '#8a5cc7', '#5d6b7e'],
      textStyle: {fontFamily: 'Pretendard, Malgun Gothic, sans-serif'}, grid: {left: 48, right: 16, top: 28, bottom: 36}, tooltip: {trigger: 'axis'}, ...option});
    addEventListener('resize', () => c.resize());
  }
  return {api, page, table, esc, fmt, tag, statusTag, form, chart, qs};
})();
