# UI_UX_FINAL_REVIEW

Screenshots were reviewed in real Chrome at 1440×900 (`HRIS_SHOTS`).

## Employee 360 modal (§5)
- Opens from a name click in the directory, org chart, lifecycle, performance, compensation, TO, refund and exit lists. It reuses `employee.html` inside a same-origin iframe in embed mode, so it has the same 9 tabs and the same API and permissions.
- Size: min(88vw, 1200px) × 88vh, radius 20, internal scroll, sticky profile and tabs. The background is dimmed.
- Controls: ← 이전 (in-modal history), 새 창 (direct URL), 전체 화면, 닫기 ✕, and ESC. Focus is trapped while open and returns to the opener on close.
- One modal only: a new link replaces the content instead of stacking. The list's filters stay in the URL and `?emp=ID` reopens the modal. Unsaved form input asks before closing. If the modal saved anything, the list reloads on close.
- Security: framing is `SAMEORIGIN` / `frame-ancestors 'self'` (previously `DENY`), so other sites still cannot frame the app.

## Design tokens (§6)
Primary #FFC928 is used only for primary buttons, the active menu and selection. Charcoal #22252A, canvas #F7F8FA, border #E5E7EB, secondary text #626871. Radii: panel 12, modal 16/20, input 8, tag 6. Shadows only on modals; table lines are light. Removed the sidebar accent bar, org-node top bars and shadows, and the org viewport gradient.

## Fixes found in screenshot review
| Screen | Problem | Fix |
|---|---|---|
| Directory → modal | iframe blocked by `X-Frame-Options: DENY`; the parent `App` was unreachable (`const` global) | SAMEORIGIN + `window.App` |
| Refund table | Korean dates, vendors and remedies wrapped badly; "미확정" shown where no refund applies | Merged columns, no-wrap, "해당 없음", open cases first |
| TO detail | HM and purpose missing for seed TOs; interviewer stage shown as a raw code; dates wrapped | Fallback to requisition details, Korean stage labels, no-wrap |
| Summary charts | Bar labels clipped at the top | Larger top margin |

## Added later in this round (on request)
- Org chart: drag empty space to pan, wheel zoom at the cursor, +/−/화면 맞춤/중앙 정렬, collapse/expand (existing). A drag of more than 5px is never treated as a click, and dragging never changes membership.
- People Analytics 요약 → "인력 구성": gender, education, research master's/PhD share, age, experience, tenure, Tech/Non-Tech, new/experienced hires, country, employment type, top schools/majors/employers, leaders, concurrent assignments, on leave, 전문연구요원. Linked to the org filter. Data not in the DB shows as 미확인.

## Known remaining
- The modal is an iframe, so the card's own page header ("인사기록카드") is not repeated in the modal title bar. The employee name is shown there instead.
- Mobile layout was not re-reviewed (desktop-first HR tool).
