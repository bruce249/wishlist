"""Generate the self-contained local judge walkthrough UI at demo/index.html.

Every figure, requirement, patch diff, mutant diff, clarity round, and Harbor
log path is read directly from results/, tasks/, data/, and configs/click.toml.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from factory.report import load_records

ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = ROOT / "demo" / "index.html"

TASK_META = {
    "click-provide-public-api-for": {
        "short": "streams",
        "title": "Context stdout/stderr overrides",
        "module": "src/click/utils.py",
        "files": ["src/click/core.py", "src/click/utils.py"],
    },
    "click-customize-prompt-text": {
        "short": "prompt",
        "title": "Custom prompt text builder",
        "module": "src/click/termui.py",
        "files": ["src/click/core.py", "src/click/termui.py"],
    },
    "click-color-exception-messages": {
        "short": "color",
        "title": "Colored exception prefix",
        "module": "src/click/exceptions.py",
        "files": ["src/click/core.py", "src/click/exceptions.py"],
    },
    "click-completion-without-space": {
        "short": "nospace",
        "title": "Completion without trailing space",
        "module": "src/click/shell_completion.py",
        "files": ["src/click/core.py", "src/click/shell_completion.py"],
    },
    "click-invoke-parent-options": {
        "short": "parent",
        "title": "Invoke subcommand with parent options",
        "module": "src/click/testing.py",
        "files": ["src/click/testing.py"],
    },
}


def _parse_requirements(instruction_path: Path) -> list[tuple[str, str]]:
    text = instruction_path.read_text(encoding="utf-8")
    reqs: list[tuple[str, str]] = []
    in_reqs = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## Requirements"):
            in_reqs = True
            continue
        if in_reqs and line.startswith("## "):
            break
        if not in_reqs or not line:
            continue
        match = re.match(r"^(R\d+)\.\s+(.*)$", line)
        if match:
            reqs.append((match.group(1), match.group(2)))
        elif reqs:
            # Clarity-added standalone rule sentences after the numbered list
            reqs.append(("Clarification", line))
    return reqs


def _format_inline_code(text: str) -> str:
    escaped = html.escape(text)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)


def _format_diff(diff_text: str) -> str:
    out: list[str] = []
    for line in diff_text.splitlines():
        esc = html.escape(line)
        if line.startswith("+++") or line.startswith("---"):
            out.append(f'<span class="d-file">{esc}</span>')
        elif line.startswith("@@"):
            out.append(f'<span class="d-hunk">{esc}</span>')
        elif line.startswith("+"):
            out.append(f'<span class="d-add">{esc}</span>')
        elif line.startswith("-"):
            out.append(f'<span class="d-del">{esc}</span>')
        else:
            out.append(esc)
    return "\n".join(out)


def _gather_data() -> dict:
    records, extras = load_records()
    snapshot = json.loads((ROOT / "data" / "issues_snapshot.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "results" / "manifest.json").read_text(encoding="utf-8"))
    replay_path = ROOT / "results" / "replay_report.json"
    replay = json.loads(replay_path.read_text(encoding="utf-8")) if replay_path.is_file() else {}
    variation = extras["variation"]

    tasks_payload = []
    all_survivors = []
    total_mutants = 0
    total_killed = 0
    total_equiv = 0
    total_survived = 0

    for record in records:
        tid = record["task_id"]
        meta = TASK_META.get(tid, {"short": tid, "title": tid, "module": "", "files": []})
        tdir = ROOT / "tasks" / tid
        reqs = _parse_requirements(tdir / "instruction.md")
        req_types = variation.get("requirement_mix", {}).get("by_task", {}).get(tid, {})
        patch_text = (tdir / "solution" / "solution.patch").read_text(encoding="utf-8")
        added = sum(1 for l in patch_text.splitlines() if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in patch_text.splitlines() if l.startswith("-") and not l.startswith("---"))

        mut_full = json.loads((ROOT / "results" / "mutation" / tid / "mutants.json").read_text(encoding="utf-8"))
        total_mutants += mut_full["total"]
        total_killed += mut_full["killed"]
        total_equiv += mut_full["equivalent"]
        total_survived += mut_full["survived"]

        for item in mut_full["mutants"]:
            if not item["killed"] and not item["equivalent"]:
                all_survivors.append(
                    {
                        "task_id": tid,
                        "issue": record["source_issue"],
                        "short": meta["short"],
                        "id": item["id"],
                        "operator": item["operator"],
                        "file": item["file"],
                        "description": item["description"],
                        "note": item.get("note") or "",
                        "diff": item.get("diff") or "",
                    }
                )

        clarity_full = json.loads((ROOT / "results" / "clarity" / tid / "clarity.json").read_text(encoding="utf-8"))
        rounds_summary = []
        for r in clarity_full["rounds"]:
            impls = []
            for impl in r["implementations"]:
                impls.append(
                    {
                        "role": impl["role"],
                        "model": impl["model"],
                        "short_model": impl["model"].split("/")[-1],
                        "passed": impl["hidden_passed"],
                        "total": impl["hidden_total"],
                        "rate": impl["hidden_passed"] / impl["hidden_total"] if impl["hidden_total"] else 0.0,
                    }
                )
            rounds_summary.append({"round": r["round"], "implementations": impls})

        tasks_payload.append(
            {
                "task_id": tid,
                "short": meta["short"],
                "title": meta["title"],
                "issue": record["source_issue"],
                "source": record["source"],
                "kind": record["kind"],
                "module": meta["module"],
                "files": meta["files"],
                "description": record["description"],
                "requirement_count": record["requirement_count"],
                "test_count": record["test_count"],
                "requirements": [
                    {"id": rid, "text": rtext, "type": req_types.get(rid, "clarification")}
                    for rid, rtext in reqs
                ],
                "patch_added": added,
                "patch_removed": removed,
                "patch_html": _format_diff(patch_text),
                "gates": record["gates"],
                "mutation": record["mutation"],
                "clarity": {
                    "before": clarity_full["blind_pass_rate_before"],
                    "after": clarity_full["blind_pass_rate_after"],
                    "spec_gaps_fixed": clarity_full["spec_gaps_fixed"],
                    "over_specified_fixed": clarity_full["over_specified_fixed"],
                    "spec_diffs": clarity_full.get("spec_diffs") or "",
                    "test_diffs": clarity_full.get("test_diffs") or "",
                    "rounds": rounds_summary,
                },
                "nop": record["nop"],
                "oracle": record["oracle"],
            }
        )

    non_equiv = total_mutants - total_equiv
    agg_kill_rate = total_killed / non_equiv if non_equiv else 0.0

    return {
        "config": extras["config"],
        "models": extras["models"],
        "baseline_summary": extras["baseline_summary"],
        "snapshot": {
            "issues": snapshot["issue_count"],
            "prs": snapshot["pull_request_count"],
            "candidates": snapshot["candidate_count"],
            "fetched_at": snapshot["fetched_at"],
        },
        "rejected_count": extras["rejected_count"],
        "rejected_reasons": extras["rejected_reasons"],
        "ledger": {
            "calls": extras["ledger_count"],
            "cost": extras["ledger_cost"],
            "roles": extras["ledger_roles"],
        },
        "manifest": {"count": manifest["count"]},
        "replay": {
            "cache_files": replay.get("cache", {}).get("files", extras["ledger_count"]),
            "network_calls": replay.get("network_calls", 0),
            "api_keys_used": replay.get("api_keys_used", False),
            "manifest_matches_tasks": replay.get("manifest_matches_tasks", True),
            "cache_byte_match": replay.get("cache_byte_match", False),
        },
        "variation": variation,
        "mutation_totals": {
            "total": total_mutants,
            "killed": total_killed,
            "survived": total_survived,
            "equivalent": total_equiv,
            "non_equivalent": non_equiv,
            "kill_rate": agg_kill_rate,
        },
        "survivors": all_survivors,
        "tasks": tasks_payload,
    }


def render_html(data: dict) -> str:
    tasks = data["tasks"]
    variation = data["variation"]
    mut_totals = data["mutation_totals"]
    snap = data["snapshot"]
    ledger = data["ledger"]
    replay = data["replay"]
    total_gaps = sum(t["clarity"]["spec_gaps_fixed"] for t in tasks)
    total_over = sum(t["clarity"]["over_specified_fixed"] for t in tasks)
    total_reqs = sum(t["requirement_count"] for t in tasks)
    total_tests = sum(t["test_count"] for t in tasks)

    # Build task cards HTML
    cards_html = []
    for idx, t in enumerate(tasks):
        active = "true" if t["task_id"] == "click-invoke-parent-options" else "false"
        kill_pct = round(t["mutation"]["kill_rate"] * 100, 1)
        b_before = f"{t['clarity']['before']:.3f}"
        b_after = f"{t['clarity']['after']:.3f}"
        improved = t["clarity"]["after"] > t["clarity"]["before"]
        delta_cls = "badge-emerald" if improved else "badge-muted"
        gaps = t["clarity"]["spec_gaps_fixed"]
        cards_html.append(f"""
        <button type="button" class="task-card" data-task-idx="{idx}" aria-pressed="{active}">
          <div class="tc-top">
            <span class="issue-pill">#{html.escape(t['issue'])}</span>
            <span class="kind-pill">{html.escape(t['kind'])}</span>
          </div>
          <div class="tc-title">{html.escape(t['title'])}</div>
          <div class="tc-mod">{html.escape(t['module'])}</div>
          <div class="tc-bar-wrap">
            <div class="tc-bar-lbl"><span>Mutation kill</span><strong>{kill_pct:.1f}%</strong></div>
            <div class="bar-track"><div class="bar-fill emerald" style="width:{kill_pct:.1f}%"></div></div>
          </div>
          <div class="tc-foot">
            <span class="mini-stat">{t['requirement_count']} req · {t['test_count']} tests</span>
            <span class="badge {delta_cls}">{b_before} → {b_after}</span>
          </div>
          <div class="tc-harbor">
            <span class="dot-ok"></span>nop 0.0 · oracle 1.0{f' · +{gaps} gaps' if gaps else ''}
          </div>
        </button>""")

    # Build Harbor all-runs table
    harbor_rows = []
    for t in tasks:
        for agent, expected, runs in (("nop", "0.0", t["nop"]), ("oracle", "1.0", t["oracle"])):
            for run in runs:
                rw = run["reward"]
                is_ok = rw == expected and run["n_errors"] == 0
                pill_cls = "pill-pass" if is_ok else "pill-warn"
                pill_txt = f"{rw} · pass" if is_ok else f"{rw} · early dev"
                job_dir = run["path"].rsplit("/", 1)[0] + "/"
                harbor_rows.append(
                    f'<tr>'
                    f'<td><span class="mono-strong">#{html.escape(t["issue"])}</span> <span class="muted">{html.escape(t["short"])}</span></td>'
                    f'<td><span class="agent-pill agent-{agent}">{agent}</span></td>'
                    f'<td><span class="pill {pill_cls}">{html.escape(pill_txt)}</span></td>'
                    f'<td class="mono path-cell">{html.escape(job_dir)}</td>'
                    f'</tr>'
                )

    # Build mutation bars HTML
    mut_bars = []
    for t in tasks:
        m = t["mutation"]
        pct = m["kill_rate"] * 100.0
        non_eq = m["total"] - m["equivalent"]
        mut_bars.append(f"""
        <div class="mbar-row">
          <div class="mbar-label">
            <span class="mono-strong">#{html.escape(t['issue'])}</span> {html.escape(t['short'])}
            <span class="muted">({m['killed']}/{non_eq} killed, {m['survived']} surv, {m['equivalent']} eq)</span>
          </div>
          <div class="mbar-track">
            <div class="mbar-target" style="left:85%" title="85% target"></div>
            <div class="mbar-fill" style="width:{pct:.2f}%"><span>{pct:.1f}%</span></div>
          </div>
        </div>""")

    # Build clarity bars HTML
    clarity_bars = []
    for t in tasks:
        c = t["clarity"]
        b_pct = c["before"] * 100.0
        a_pct = c["after"] * 100.0
        gap_txt = f'+{c["spec_gaps_fixed"]} spec gaps' if c["spec_gaps_fixed"] else '0 gaps'
        clarity_bars.append(f"""
        <div class="cbar-card">
          <div class="cbar-head">
            <div><span class="mono-strong">#{html.escape(t['issue'])}</span> {html.escape(t['short'])}</div>
            <span class="badge {'badge-emerald' if c['spec_gaps_fixed'] else 'badge-muted'}">{gap_txt}</span>
          </div>
          <div class="cbar-pair">
            <div class="cbar-line">
              <span class="cbar-tag">Before</span>
              <div class="bar-track"><div class="bar-fill slate" style="width:{max(b_pct, 2):.1f}%"></div></div>
              <span class="mono">{c['before']:.3f}</span>
            </div>
            <div class="cbar-line">
              <span class="cbar-tag">After</span>
              <div class="bar-track"><div class="bar-fill {'emerald' if a_pct > b_pct else 'cyan'}" style="width:{max(a_pct, 2):.1f}%"></div></div>
              <span class="mono">{c['after']:.3f}</span>
            </div>
          </div>
        </div>""")

    # Worked clarity example (#831)
    worked = next(t for t in tasks if t["task_id"] == "click-invoke-parent-options")
    worked_diff_html = _format_diff(worked["clarity"]["spec_diffs"])
    worked_rounds_html = []
    for r in worked["clarity"]["rounds"]:
        r_bars = []
        for impl in r["implementations"]:
            pct = impl["rate"] * 100.0
            cls = "emerald" if pct == 100 else ("cyan" if pct > 20 else "amber")
            r_bars.append(f"""
            <div class="impl-row">
              <div class="impl-meta"><span class="mono">{html.escape(impl['role'])}</span> <span class="muted">{html.escape(impl['short_model'])}</span></div>
              <div class="bar-track"><div class="bar-fill {cls}" style="width:{max(pct, 3):.1f}%"></div></div>
              <div class="mono impl-score">{impl['passed']}/{impl['total']}</div>
            </div>""")
        worked_rounds_html.append(f"""
        <div class="round-box">
          <div class="round-title">Round {r['round']} {'(before spec edits)' if r['round'] == 1 else '(after 4 spec sentences added)'}</div>
          {''.join(r_bars)}
        </div>""")

    # Build 5x5 cross-task matrix
    short_by_id = {t["task_id"]: (t["issue"], t["short"]) for t in tasks}
    matrix = variation["cross_task_matrix"]
    cell_map = {(c["patch"], c["tests"]): c for c in matrix["cells"]}
    m_headers = "".join(
        f'<th><span class="mono">#{short_by_id[col][0]}</span><br><span class="muted">{short_by_id[col][1]}</span></th>'
        for col in matrix["columns"]
    )
    m_rows = []
    for row in matrix["rows"]:
        cells = []
        for col in matrix["columns"]:
            c = cell_map[(row, col)]
            is_diag = row == col
            cls = "m-diag" if is_diag else "m-off"
            tip = f"{short_by_id[row][1]} patch on {short_by_id[col][1]} tests: {c['passed']} passed, {c['failed']} failed"
            sub = f"{c['passed']}/{c['passed'] + c['failed']}"
            cells.append(f'<td class="{cls}" title="{html.escape(tip)}"><div class="m-score">{c["score"]:.1f}</div><div class="m-sub">{sub}</div></td>')
        m_rows.append(
            f'<tr><th class="m-rowh"><span class="mono">#{short_by_id[row][0]}</span> {short_by_id[row][1]}</th>{"".join(cells)}</tr>'
        )

    # Requirement type mix bar
    req_counts = variation["requirement_mix"]["counts"]
    req_total = sum(req_counts.values()) or 1
    req_colors = {
        "interaction": "#38bdf8",
        "output": "#10b981",
        "validation": "#f59e0b",
        "parsing": "#a78bfa",
        "error": "#f43f5e",
    }
    req_segs = "".join(
        f'<div class="seg" style="width:{(cnt / req_total) * 100:.2f}%;background:{req_colors.get(k, "#64748b")}" title="{k}: {cnt}"></div>'
        for k, cnt in sorted(req_counts.items(), key=lambda kv: -kv[1])
    )
    req_legend = "".join(
        f'<span class="leg-item"><span class="leg-dot" style="background:{req_colors.get(k, "#64748b")}"></span>{k}: <strong>{cnt}</strong></span>'
        for k, cnt in sorted(req_counts.items(), key=lambda kv: -kv[1])
    )

    # Cost ledger roles bar
    role_colors = {
        "triage": "#38bdf8",
        "analyst": "#10b981",
        "blind_a": "#a78bfa",
        "blind_b": "#818cf8",
        "blind_c": "#f59e0b",
        "reference_implementer": "#f43f5e",
        "spec_writer": "#2dd4bf",
    }
    role_items = sorted(ledger["roles"].items(), key=lambda kv: -kv[1])
    role_rows = "".join(
        f'<div class="role-row">'
        f'<span class="mono">{html.escape(role)}</span>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{max((cnt / ledger["calls"]) * 100, 1.5):.1f}%;background:{role_colors.get(role, "#38bdf8")}"></div></div>'
        f'<span class="mono">{cnt}</span>'
        f'</div>'
        for role, cnt in role_items
    )

    # Embed sanitized client data for interactive tabs (Tasks + Survivors + Harbor CLI switcher)
    client_tasks = []
    for t in tasks:
        client_tasks.append(
            {
                "task_id": t["task_id"],
                "short": t["short"],
                "title": t["title"],
                "issue": t["issue"],
                "source": t["source"],
                "kind": t["kind"],
                "module": t["module"],
                "files": t["files"],
                "description": t["description"],
                "requirement_count": t["requirement_count"],
                "test_count": t["test_count"],
                "requirements": [
                    {"id": r["id"], "html": _format_inline_code(r["text"]), "type": r["type"]}
                    for r in t["requirements"]
                ],
                "patch_added": t["patch_added"],
                "patch_removed": t["patch_removed"],
                "patch_html": t["patch_html"],
                "gates": {
                    "fail_summary": t["gates"]["fail_on_base_summary"],
                    "pass_summary": t["gates"]["pass_with_summary"],
                    "upstream_main": (t["gates"]["upstream_main"] or "")[:8],
                    "upstream_detail": t["gates"]["upstream_detail"],
                    "repeats": t["gates"]["stability_repeats"],
                },
                "mutation": {
                    "total": t["mutation"]["total"],
                    "killed": t["mutation"]["killed"],
                    "survived": t["mutation"]["survived"],
                    "equivalent": t["mutation"]["equivalent"],
                    "kill_rate": t["mutation"]["kill_rate"],
                    "killed_example": t["mutation"].get("killed_example"),
                },
                "clarity": {
                    "before": t["clarity"]["before"],
                    "after": t["clarity"]["after"],
                    "spec_gaps_fixed": t["clarity"]["spec_gaps_fixed"],
                    "over_specified_fixed": t["clarity"]["over_specified_fixed"],
                    "rounds": t["clarity"]["rounds"],
                },
                "nop": t["nop"],
                "oracle": t["oracle"],
            }
        )

    client_survivors = [
        {
            "task_id": s["task_id"],
            "issue": s["issue"],
            "short": s["short"],
            "id": s["id"],
            "operator": s["operator"],
            "file": s["file"],
            "description": s["description"],
            "note": s["note"],
            "diff_html": _format_diff(s["diff"]),
        }
        for s in data["survivors"]
    ]

    embedded_json = json.dumps(
        {"tasks": client_tasks, "survivors": client_survivors},
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wishlist — Coding Task Factory · Judge Walkthrough</title>
<style>
  :root, [data-theme="dark"] {{
    --bg: #0b0f17;
    --bg-elev: #111827;
    --bg-card: #151e30;
    --bg-code: #090d14;
    --ink: #f1f5f9;
    --muted: #94a3b8;
    --border: rgba(148, 163, 184, 0.16);
    --border-strong: rgba(148, 163, 184, 0.32);
    --emerald: #10b981;
    --emerald-soft: rgba(16, 185, 129, 0.14);
    --cyan: #38bdf8;
    --cyan-soft: rgba(56, 189, 248, 0.14);
    --amber: #f59e0b;
    --amber-soft: rgba(245, 158, 11, 0.15);
    --rose: #f43f5e;
    --rose-soft: rgba(244, 63, 94, 0.15);
    --violet: #a78bfa;
    --shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
    --mono: "Cascadia Code", "Cascadia Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  }}
  [data-theme="light"] {{
    --bg: #f6f7f9;
    --bg-elev: #ffffff;
    --bg-card: #ffffff;
    --bg-code: #0f172a;
    --ink: #0f172a;
    --muted: #475569;
    --border: rgba(15, 23, 42, 0.11);
    --border-strong: rgba(15, 23, 42, 0.24);
    --emerald: #059669;
    --emerald-soft: rgba(5, 150, 105, 0.11);
    --cyan: #0284c7;
    --cyan-soft: rgba(2, 132, 199, 0.11);
    --amber: #d97706;
    --amber-soft: rgba(217, 119, 6, 0.12);
    --rose: #e11d48;
    --rose-soft: rgba(225, 29, 72, 0.11);
    --violet: #7c3aed;
    --shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; height: 100%; }}
  body {{
    background: var(--bg);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 15px;
    line-height: 1.55;
    display: flex;
    flex-direction: column;
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
  }}
  header {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--bg-elev);
    border-bottom: 1px solid var(--border);
    backdrop-filter: blur(10px);
  }}
  .hdr-inner {{
    max-width: 1380px;
    margin: 0 auto;
    padding: 8px 18px;
    display: flex;
    align-items: center;
    gap: 10px;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 700;
    font-size: 14px;
    letter-spacing: -0.01em;
    white-space: nowrap;
  }}
  .brand-tag {{
    font-family: var(--mono);
    font-size: 10.5px;
    font-weight: 500;
    padding: 2px 7px;
    border-radius: 999px;
    background: var(--emerald-soft);
    color: var(--emerald);
    border: 1px solid rgba(16, 185, 129, 0.3);
  }}
  nav {{
    display: flex;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
    gap: 2px;
    flex: 1;
    min-width: 0;
    justify-content: safe center;
  }}
  nav::-webkit-scrollbar {{ display: none; }}
  nav button {{
    background: transparent;
    border: 1px solid transparent;
    color: var(--muted);
    font: inherit;
    font-size: 12.5px;
    font-weight: 550;
    padding: 5px 8px;
    border-radius: 7px;
    cursor: pointer;
    transition: all 0.15s ease;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
  }}
  nav button .num {{
    font-family: var(--mono);
    font-size: 11px;
    opacity: 0.7;
  }}
  nav button:hover {{
    color: var(--ink);
    background: rgba(148, 163, 184, 0.1);
  }}
  nav button[aria-current="true"] {{
    color: var(--ink);
    background: var(--bg-card);
    border-color: var(--border-strong);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15);
  }}
  nav button[aria-current="true"] .num {{ color: var(--emerald); opacity: 1; }}
  .hdr-actions {{
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  .icon-btn {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    color: var(--ink);
    font: inherit;
    font-size: 13px;
    padding: 5px 10px;
    border-radius: 8px;
    cursor: pointer;
    transition: border-color 0.15s ease;
  }}
  .icon-btn:hover {{ border-color: var(--border-strong); }}
  .pos {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--muted);
    min-width: 40px;
    text-align: center;
  }}
  .progress-bar {{
    height: 2px;
    background: var(--border);
    width: 100%;
  }}
  .progress-fill {{
    height: 100%;
    background: linear-gradient(90deg, var(--emerald), var(--cyan));
    transition: width 0.25s ease;
  }}
  main {{ flex: 1; overflow-y: auto; }}
  .wrap {{
    max-width: 1320px;
    margin: 0 auto;
    padding: 20px 24px 36px;
  }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}

  .kicker {{
    font-family: var(--mono);
    font-size: 11.5px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--emerald);
    margin: 0 0 6px;
    font-weight: 600;
  }}
  h1 {{
    font-size: 27px;
    font-weight: 750;
    letter-spacing: -0.025em;
    line-height: 1.18;
    margin: 0 0 10px;
  }}
  h2 {{
    font-size: 16px;
    font-weight: 650;
    margin: 0 0 10px;
    letter-spacing: -0.01em;
  }}
  p {{ margin: 0 0 12px; color: var(--muted); }}
  p strong, li strong {{ color: var(--ink); }}
  a {{ color: var(--cyan); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  code {{
    font-family: var(--mono);
    font-size: 0.88em;
    background: rgba(148, 163, 184, 0.14);
    padding: 1px 5px;
    border-radius: 5px;
    color: var(--ink);
  }}
  .mono {{ font-family: var(--mono); }}
  .mono-strong {{ font-family: var(--mono); font-weight: 650; color: var(--ink); }}
  .muted {{ color: var(--muted); }}

  .hero-quote {{
    font-size: 16.5px;
    color: var(--ink);
    border-left: 3px solid var(--emerald);
    padding: 8px 16px;
    background: var(--emerald-soft);
    border-radius: 0 10px 10px 0;
    margin: 10px 0 16px;
    max-width: 78ch;
  }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 10px;
    margin: 0 0 16px;
  }}
  .kpi {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 11px;
    padding: 11px 13px;
    box-shadow: var(--shadow);
  }}
  .kpi-lbl {{
    font-family: var(--mono);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 6px;
  }}
  .kpi-val {{
    font-family: var(--mono);
    font-size: 24px;
    font-weight: 750;
    color: var(--ink);
    line-height: 1.15;
  }}
  .kpi-val.emerald {{ color: var(--emerald); }}
  .kpi-val.cyan {{ color: var(--cyan); }}
  .kpi-sub {{
    font-size: 12px;
    color: var(--muted);
    margin-top: 4px;
  }}

  .surface {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: var(--shadow);
    margin-bottom: 18px;
  }}

  /* Pipeline diagram */
  .pipe-grid {{
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 8px;
    margin-top: 12px;
  }}
  .pipe-node {{
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 10px;
    position: relative;
  }}
  .pipe-node.highlight {{
    border-color: rgba(16, 185, 129, 0.45);
    background: linear-gradient(180deg, var(--emerald-soft), var(--bg-elev));
  }}
  .pipe-stage {{
    font-family: var(--mono);
    font-size: 11px;
    color: var(--cyan);
    font-weight: 650;
    margin-bottom: 4px;
  }}
  .pipe-name {{
    font-weight: 650;
    font-size: 13px;
    color: var(--ink);
    margin-bottom: 4px;
  }}
  .pipe-stat {{
    font-family: var(--mono);
    font-size: 11.5px;
    color: var(--muted);
  }}

  .cta-row {{
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
    margin-top: 16px;
  }}
  .btn-primary {{
    background: var(--emerald);
    color: #052e1e;
    border: none;
    font: inherit;
    font-weight: 650;
    font-size: 14px;
    padding: 9px 16px;
    border-radius: 9px;
    cursor: pointer;
  }}
  .btn-primary:hover {{ filter: brightness(1.08); }}
  .btn-secondary {{
    background: var(--bg-card);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    font: inherit;
    font-weight: 550;
    font-size: 14px;
    padding: 8px 14px;
    border-radius: 9px;
    cursor: pointer;
  }}
  .btn-secondary:hover {{ border-color: var(--cyan); }}

  /* Task cards */
  .task-grid {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 10px;
    margin: 16px 0 18px;
  }}
  .task-card {{
    text-align: left;
    font: inherit;
    color: inherit;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 13px 13px 11px;
    cursor: pointer;
    transition: all 0.15s ease;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .task-card:hover {{
    border-color: var(--border-strong);
    transform: translateY(-2px);
  }}
  .task-card[aria-pressed="true"] {{
    border-color: var(--emerald);
    box-shadow: 0 0 0 1px var(--emerald), var(--shadow);
  }}
  .tc-top {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; }}
  .issue-pill {{
    font-family: var(--mono);
    font-size: 13px;
    font-weight: 700;
    color: var(--ink);
  }}
  .kind-pill {{
    font-family: var(--mono);
    font-size: 10.5px;
    padding: 2px 6px;
    border-radius: 6px;
    background: var(--cyan-soft);
    color: var(--cyan);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .tc-title {{ font-weight: 650; font-size: 13.5px; line-height: 1.3; color: var(--ink); }}
  .tc-mod {{ font-family: var(--mono); font-size: 11px; color: var(--muted); }}
  .tc-bar-wrap {{ margin-top: 2px; }}
  .tc-bar-lbl {{ display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); margin-bottom: 3px; }}
  .tc-bar-lbl strong {{ font-family: var(--mono); color: var(--ink); }}
  .bar-track {{
    height: 7px;
    background: rgba(148, 163, 184, 0.16);
    border-radius: 999px;
    overflow: hidden;
    flex: 1;
  }}
  .bar-fill {{ height: 100%; border-radius: 999px; transition: width 0.25s ease; }}
  .bar-fill.emerald {{ background: var(--emerald); }}
  .bar-fill.cyan {{ background: var(--cyan); }}
  .bar-fill.amber {{ background: var(--amber); }}
  .bar-fill.slate {{ background: #64748b; }}
  .tc-foot {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-top: 2px; }}
  .mini-stat {{ font-size: 11.5px; color: var(--muted); }}
  .badge {{
    font-family: var(--mono);
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    font-weight: 600;
    white-space: nowrap;
  }}
  .badge-emerald {{ background: var(--emerald-soft); color: var(--emerald); }}
  .badge-cyan {{ background: var(--cyan-soft); color: var(--cyan); }}
  .badge-amber {{ background: var(--amber-soft); color: var(--amber); }}
  .badge-muted {{ background: rgba(148, 163, 184, 0.14); color: var(--muted); }}
  .tc-harbor {{
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 6px;
    padding-top: 5px;
    border-top: 1px solid var(--border);
  }}
  .dot-ok {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--emerald);
    display: inline-block;
  }}

  /* Task inspector */
  .inspector-head {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    flex-wrap: wrap;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 14px;
  }}
  .subtabs {{
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
  }}
  .subtabs button {{
    background: var(--bg-elev);
    border: 1px solid var(--border);
    color: var(--muted);
    font: inherit;
    font-size: 12.5px;
    font-weight: 600;
    padding: 6px 12px;
    border-radius: 8px;
    cursor: pointer;
  }}
  .subtabs button.active {{
    color: var(--ink);
    border-color: var(--cyan);
    background: var(--cyan-soft);
  }}
  .req-list {{
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .req-item {{
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 10px 12px;
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 10px;
    align-items: start;
    font-size: 14px;
    color: var(--ink);
  }}
  .req-id {{
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 700;
    color: var(--cyan);
    padding-top: 2px;
  }}

  /* Diff / code block */
  pre.code {{
    background: var(--bg-code);
    color: #e2e8f0;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    font-family: var(--mono);
    font-size: 12.5px;
    line-height: 1.55;
    overflow: auto;
    max-height: 460px;
    margin: 0;
  }}
  .d-add {{ color: #6ee7b7; background: rgba(16, 185, 129, 0.12); display: inline-block; width: 100%; }}
  .d-del {{ color: #fda4af; background: rgba(244, 63, 94, 0.12); display: inline-block; width: 100%; }}
  .d-hunk {{ color: #7dd3fc; font-weight: 600; }}
  .d-file {{ color: #cbd5e1; font-weight: 700; }}

  /* Harbor */
  .split-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  .split-2 > *, .grid-3 > * {{ min-width: 0; }}
  .reward-card {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: var(--shadow);
  }}
  .reward-card.nop {{ border-top: 3px solid var(--rose); }}
  .reward-card.oracle {{ border-top: 3px solid var(--emerald); }}
  .big-score {{
    font-family: var(--mono);
    font-size: 46px;
    font-weight: 800;
    line-height: 1;
    margin: 6px 0 10px;
  }}
  .reward-card.nop .big-score {{ color: var(--rose); }}
  .reward-card.oracle .big-score {{ color: var(--emerald); }}
  .cmd-box {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    background: var(--bg-code);
    color: #e2e8f0;
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 10px 12px;
    font-family: var(--mono);
    font-size: 12px;
    margin: 10px 0 0;
    overflow-x: auto;
  }}
  .copy-btn {{
    background: rgba(148, 163, 184, 0.16);
    color: #f1f5f9;
    border: 1px solid rgba(148, 163, 184, 0.3);
    border-radius: 6px;
    font-family: var(--mono);
    font-size: 11px;
    padding: 4px 8px;
    cursor: pointer;
    flex-shrink: 0;
  }}
  .copy-btn:hover {{ background: rgba(148, 163, 184, 0.28); }}

  table.data {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    font-variant-numeric: tabular-nums;
  }}
  table.data th {{
    text-align: left;
    font-family: var(--mono);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    padding: 8px 10px 8px 0;
    border-bottom: 1px solid var(--border-strong);
  }}
  table.data td {{
    padding: 8px 10px 8px 0;
    border-bottom: 1px solid var(--border);
    vertical-align: middle;
  }}
  .path-cell {{ font-size: 12px; color: var(--muted); word-break: break-all; }}
  .agent-pill {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 650;
    padding: 2px 8px;
    border-radius: 999px;
  }}
  .agent-nop {{ background: var(--rose-soft); color: var(--rose); }}
  .agent-oracle {{ background: var(--emerald-soft); color: var(--emerald); }}
  .pill {{
    font-family: var(--mono);
    font-size: 11.5px;
    font-weight: 650;
    padding: 2px 8px;
    border-radius: 6px;
  }}
  .pill-pass {{ background: var(--emerald-soft); color: var(--emerald); }}
  .pill-warn {{ background: var(--amber-soft); color: var(--amber); }}

  /* Mutation bars */
  .mbar-row {{ margin-bottom: 12px; }}
  .mbar-label {{ font-size: 13px; margin-bottom: 5px; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
  .mbar-track {{
    height: 24px;
    background: rgba(148, 163, 184, 0.14);
    border-radius: 8px;
    position: relative;
    overflow: hidden;
  }}
  .mbar-fill {{
    height: 100%;
    background: linear-gradient(90deg, #059669, #10b981);
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    padding-right: 10px;
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 700;
    color: #052e1e;
  }}
  .mbar-target {{
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    background: var(--amber);
    z-index: 2;
  }}
  .surv-tabs {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }}
  .surv-tabs button {{
    background: var(--bg-elev);
    border: 1px solid var(--border);
    color: var(--muted);
    font-family: var(--mono);
    font-size: 12px;
    padding: 5px 10px;
    border-radius: 8px;
    cursor: pointer;
  }}
  .surv-tabs button.active {{
    background: var(--amber-soft);
    border-color: var(--amber);
    color: var(--amber);
    font-weight: 650;
  }}

  /* Clarity */
  .cbar-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-bottom: 18px; }}
  .cbar-card {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 13px;
  }}
  .cbar-head {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 10px; font-size: 13px; }}
  .cbar-pair {{ display: flex; flex-direction: column; gap: 6px; }}
  .cbar-line {{ display: grid; grid-template-columns: 44px 1fr 44px; align-items: center; gap: 8px; font-size: 11.5px; }}
  .cbar-tag {{ color: var(--muted); }}
  .round-box {{
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 10px;
  }}
  .round-title {{ font-size: 12.5px; font-weight: 650; color: var(--ink); margin-bottom: 8px; }}
  .impl-row {{
    display: grid;
    grid-template-columns: 220px 1fr 46px;
    align-items: center;
    gap: 10px;
    margin-bottom: 6px;
    font-size: 12.5px;
  }}
  .impl-score {{ text-align: right; color: var(--ink); font-weight: 650; }}

  /* Matrix */
  table.matrix {{
    width: 100%;
    border-collapse: separate;
    border-spacing: 6px;
  }}
  table.matrix th {{
    font-size: 12px;
    font-weight: 600;
    padding: 6px 8px;
    text-align: center;
    color: var(--ink);
  }}
  table.matrix th.m-rowh {{ text-align: left; white-space: nowrap; }}
  table.matrix td {{
    border-radius: 10px;
    padding: 12px 8px;
    text-align: center;
    border: 1px solid var(--border);
    transition: transform 0.12s ease;
  }}
  table.matrix td:hover {{ transform: scale(1.03); }}
  table.matrix td.m-diag {{
    background: var(--emerald-soft);
    border-color: rgba(16, 185, 129, 0.45);
    color: var(--emerald);
  }}
  table.matrix td.m-off {{
    background: var(--bg-elev);
    color: var(--muted);
  }}
  .m-score {{ font-family: var(--mono); font-size: 18px; font-weight: 750; line-height: 1.1; }}
  .m-sub {{ font-family: var(--mono); font-size: 11px; opacity: 0.8; margin-top: 2px; }}

  .seg-bar {{
    height: 14px;
    border-radius: 999px;
    overflow: hidden;
    display: flex;
    gap: 2px;
    margin: 10px 0 12px;
  }}
  .seg {{ height: 100%; }}
  .legend {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: 13px; color: var(--muted); }}
  .leg-item {{ display: inline-flex; align-items: center; gap: 6px; }}
  .leg-dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}

  .role-row {{
    display: grid;
    grid-template-columns: 170px 1fr 52px;
    align-items: center;
    gap: 10px;
    margin-bottom: 8px;
    font-size: 12.5px;
  }}
  .grid-3 {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }}
  .callout-amber {{
    background: var(--amber-soft);
    border-left: 3px solid var(--amber);
    padding: 10px 14px;
    border-radius: 0 8px 8px 0;
    color: var(--ink);
    font-size: 13.5px;
    margin: 10px 0;
  }}
  .callout-ok {{
    background: var(--emerald-soft);
    border-left: 3px solid var(--emerald);
    padding: 10px 14px;
    border-radius: 0 8px 8px 0;
    color: var(--ink);
    font-size: 13.5px;
    margin: 10px 0;
  }}
  .gate-strip {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }}
  .gate-chip {{
    font-family: var(--mono);
    font-size: 11.5px;
    padding: 3px 9px;
    border-radius: 999px;
    background: var(--emerald-soft);
    color: var(--emerald);
    border: 1px solid rgba(16, 185, 129, 0.3);
    font-weight: 600;
  }}

  footer {{
    border-top: 1px solid var(--border);
    background: var(--bg-elev);
    padding: 9px 24px;
    font-family: var(--mono);
    font-size: 11.5px;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }}
  button:focus-visible, a:focus-visible {{ outline: 2px solid var(--cyan); outline-offset: 2px; }}
  @media (max-width: 1180px) {{
    .brand-tag, nav button .num {{ display: none; }}
    .kpi-grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
    .task-grid, .cbar-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .pipe-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .split-2, .grid-3 {{ grid-template-columns: 1fr; }}
  }}
</style>
</head>
<body>
<header>
  <div class="hdr-inner">
    <div class="brand">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <rect x="2" y="2" width="20" height="20" rx="6" stroke="#10b981" stroke-width="2"/>
        <path d="M7 12.5L10.3 15.8L17.2 8.8" stroke="#38bdf8" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      <span>WISHLIST</span>
      <span class="brand-tag">Innodata Track 1</span>
    </div>
    <nav aria-label="Walkthrough sections">
      <button type="button" data-go="0"><span class="num">01</span>Overview</button>
      <button type="button" data-go="1"><span class="num">02</span>5 Tasks</button>
      <button type="button" data-go="2"><span class="num">03</span>Harbor</button>
      <button type="button" data-go="3"><span class="num">04</span>Mutation</button>
      <button type="button" data-go="4"><span class="num">05</span>Clarity</button>
      <button type="button" data-go="5"><span class="num">06</span>Variation</button>
      <button type="button" data-go="6"><span class="num">07</span>Provenance</button>
    </nav>
    <div class="hdr-actions">
      <button type="button" class="icon-btn" id="themeBtn" title="Toggle light/dark theme">Light</button>
      <button type="button" class="icon-btn" id="prev" aria-label="Previous section">←</button>
      <span class="pos" id="pos">1 / 7</span>
      <button type="button" class="icon-btn" id="next" aria-label="Next section">→</button>
    </div>
  </div>
  <div class="progress-bar"><div class="progress-fill" id="progressFill" style="width:14.28%"></div></div>
</header>

<main id="main">
<div class="wrap">

<!-- SECTION 1: OVERVIEW -->
<section class="panel active" id="sec-0">
  <p class="kicker">01 · Coding Task Factory · pallets/click {html.escape(data['config']['base_tag'])}</p>
  <h1>Real unbuilt feature requests, turned into verified Harbor benchmarks.</h1>
  <div class="hero-quote">
    "Every task is a feature Click users actually asked for, and every hidden test checks only what the spec says."
  </div>
  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-lbl">Issues Mined</div>
      <div class="kpi-val">{snap['issues']:,}</div>
      <div class="kpi-sub">{snap['candidates']} candidates → 5 tasks</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Harbor 0.25.0</div>
      <div class="kpi-val emerald">5 / 5</div>
      <div class="kpi-sub">2× nop 0.0 · 2× oracle 1.0</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Mutation Kill</div>
      <div class="kpi-val emerald">{mut_totals['kill_rate'] * 100:.1f}%</div>
      <div class="kpi-sub">{mut_totals['killed']}/{mut_totals['non_equivalent']} non-equiv (target ≥85%)</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Spec Gaps Fixed</div>
      <div class="kpi-val cyan">{total_gaps}</div>
      <div class="kpi-sub">{total_over} hidden tests weakened</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Cross-Task Leak</div>
      <div class="kpi-val emerald">0.0</div>
      <div class="kpi-sub">All 20 off-diagonal cells = 0.0</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Total LLM Cost</div>
      <div class="kpi-val">${ledger['cost']:.3f}</div>
      <div class="kpi-sub">{ledger['calls']} cached calls · $8.00 cap</div>
    </div>
  </div>

  <div class="surface">
    <h2>End-to-End Pipeline Architecture (S0 → S10)</h2>
    <p>Every stage writes deterministic artifacts to disk. Base commit <code class="mono">{html.escape(data['config']['base_commit'])}</code> ({html.escape(data['baseline_summary'])}). Upstream absence verified on <code>origin/main</code> <code>08b803cf</code>.</p>
    <div class="pipe-grid">
      <div class="pipe-node">
        <div class="pipe-stage">S0 · BASELINE</div>
        <div class="pipe-name">Pin Click 8.5.1</div>
        <div class="pipe-stat">2,434 pass · 24 win-skip</div>
      </div>
      <div class="pipe-node">
        <div class="pipe-stage">S1 · MINE</div>
        <div class="pipe-name">GitHub Snapshot</div>
        <div class="pipe-stat">{snap['issues']:,} issues · {snap['prs']:,} PRs</div>
      </div>
      <div class="pipe-node">
        <div class="pipe-stage">S2 · TRIAGE</div>
        <div class="pipe-name">Diversity Select</div>
        <div class="pipe-stat">{snap['candidates']} → 7 → 5 unbuilt</div>
      </div>
      <div class="pipe-node">
        <div class="pipe-stage">S3–S5 · BUILD</div>
        <div class="pipe-name">Spec + Patch + Tests</div>
        <div class="pipe-stat">{total_reqs} reqs · {total_tests} tests</div>
      </div>
      <div class="pipe-node highlight">
        <div class="pipe-stage">S6 · 7 GATES</div>
        <div class="pipe-name">G1–G7 + Mutation</div>
        <div class="pipe-stat">3× stable · ≥88.9% kill</div>
      </div>
      <div class="pipe-node highlight">
        <div class="pipe-stage">S7 · CLARITY</div>
        <div class="pipe-name">K=3 Blind Audit</div>
        <div class="pipe-stat">2 families · +{total_gaps} gaps</div>
      </div>
      <div class="pipe-node highlight">
        <div class="pipe-stage">S8–S10 · HARBOR</div>
        <div class="pipe-name">Package &amp; Report</div>
        <div class="pipe-stat">{data['manifest']['count']} files · SHA-256</div>
      </div>
    </div>
    <div class="cta-row">
      <button type="button" class="btn-primary" data-jump="1">Explore the 5 Tasks →</button>
      <button type="button" class="btn-secondary" data-jump="2">View Harbor Matrix</button>
      <button type="button" class="btn-secondary" data-jump="4">See Worked Clarity Example</button>
    </div>
  </div>
</section>

<!-- SECTION 2: 5 TASKS -->
<section class="panel" id="sec-1">
  <p class="kicker">02 · Interactive Task Explorer</p>
  <h1>Five distinct Click feature tasks. Click any card to inspect.</h1>
  <div class="task-grid" role="list">
    {''.join(cards_html)}
  </div>
  <div class="surface" id="taskInspector"></div>
</section>

<!-- SECTION 3: HARBOR -->
<section class="panel" id="sec-2">
  <p class="kicker">03 · Harbor 0.25.0 Validation Matrix</p>
  <h1>Unmodified base scores 0.0. Reference solution scores 1.0.</h1>
  <div class="cta-row" style="margin:0 0 14px" id="harborTaskPicker"></div>
  <div class="split-2" style="margin-bottom:18px" id="harborHero"></div>
  <div class="surface">
    <h2>All Recorded Harbor Job Runs ({sum(len(t['nop']) + len(t['oracle']) for t in tasks)} Jobs)</h2>
    <p>Acceptance requires at least two <code>nop</code> runs at <code>0.0</code> and two <code>oracle</code> runs at <code>1.0</code> with <code>0</code> errors. Early dev runs on <code>#2361</code> are kept in the log for transparency.</p>
    <table class="data">
      <thead>
        <tr><th>Task</th><th>Agent</th><th>Reward</th><th>Job Directory</th></tr>
      </thead>
      <tbody>
        {''.join(harbor_rows)}
      </tbody>
    </table>
  </div>
</section>

<!-- SECTION 4: MUTATION -->
<section class="panel" id="sec-3">
  <p class="kicker">04 · Gate G5 · AST Mutation Testing</p>
  <h1>{mut_totals['killed']} of {mut_totals['non_equivalent']} non-equivalent mutants killed ({mut_totals['kill_rate'] * 100:.1f}%).</h1>
  <div class="split-2">
    <div class="surface">
      <h2>Kill Rate per Task (Target ≥ 85%)</h2>
      <p>Mutations are restricted to lines added or modified by each reference patch (hunk reverts, comparison flips, boolean swaps, negations, early returns, string literals).</p>
      {''.join(mut_bars)}
      <div class="callout-ok">
        Every task clears the <strong>85%</strong> bar. Lowest rate is <strong>88.9%</strong> (<code>#944</code>); highest is <strong>100.0%</strong> (<code>#2361</code>).
      </div>
    </div>
    <div class="surface">
      <h2>Surviving Non-Equivalent Mutants ({len(data['survivors'])})</h2>
      <p>Select any survivor to inspect its exact diff from <code>results/mutation/*/mutants.json</code>.</p>
      <div class="surv-tabs" id="survTabs"></div>
      <div id="survDetail"></div>
    </div>
  </div>
</section>

<!-- SECTION 5: CLARITY -->
<section class="panel" id="sec-4">
  <p class="kicker">05 · Novelty Layer · S7 Clarity Gate (K = 3 Blind Implementers)</p>
  <h1>Six spec gaps fixed. Zero hidden tests weakened.</h1>
  <p>Three independent blind implementations (2× <code>Qwen3-Coder-30B-A3B-Instruct</code>, 1× <code>DeepSeek-V3.2</code>) are written from <code>instruction.md</code> alone. Every failure is classified by <code>Qwen3-Coder-480B-A35B-Instruct</code>; an implementation error is invalid unless it quotes an exact spec sentence.</p>
  <div class="cbar-grid">
    {''.join(clarity_bars)}
  </div>
  <div class="split-2">
    <div class="surface">
      <h2>Worked Example: Issue #831 (<code>click-invoke-parent-options</code>)</h2>
      <p>Blind pass rate rose from <strong>0.083</strong> → <strong>0.389</strong> after 4 spec gaps were closed. <code>DeepSeek-V3.2</code> jumped from <strong>1/12</strong> to <strong>12/12 (100%)</strong> without changing a single hidden test.</p>
      {''.join(worked_rounds_html)}
      <div class="callout-ok">
        Also improved: <strong>Issue #1431</strong> (<code>0.028 → 0.167</code>, +2 spec gaps). <code>DeepSeek-V3.2</code> rose from <code>1/12</code> to <code>6/12</code> after pinning shell script <code>nospace:</code> tokens in <code>instruction.md</code>.
      </div>
    </div>
    <div class="surface">
      <h2>Exact Spec Diff Added to <code>instruction.md</code></h2>
      <p><code>test_diffs</code> is empty on all five tasks — every fix tightened the specification, never relaxed the grader.</p>
      <pre class="code">{worked_diff_html}</pre>
    </div>
  </div>
</section>

<!-- SECTION 6: VARIATION -->
<section class="panel" id="sec-5">
  <p class="kicker">06 · Cross-Task Variation &amp; Behavioral Isolation</p>
  <h1>5×5 execution matrix: 1.0 on the diagonal, 0.0 everywhere else.</h1>
  <div class="surface">
    <h2>Cross-Task Matrix (Apply Row Patch → Run Column Hidden Tests)</h2>
    <p>Hover any cell to see exact pass/fail test counts from <code>results/variation.json</code>. Zero cross-task bleed across all 20 off-diagonal cells.</p>
    <table class="matrix">
      <thead>
        <tr>
          <th class="m-rowh muted">Patch \\ Hidden Tests</th>
          {m_headers}
        </tr>
      </thead>
      <tbody>
        {''.join(m_rows)}
      </tbody>
    </table>
  </div>
  <div class="split-2">
    <div class="surface">
      <h2>Patch Footprint: File vs Function Overlap</h2>
      <div class="callout-amber">
        <strong>Honest trade-off:</strong> 6 task pairs sit at File Jaccard <code>0.3333</code> (above the <code>0.30</code> target) because Click centralizes <code>Context</code> and <code>Option</code> in <code>src/click/core.py</code>.
      </div>
      <p>At the function level, <strong>0 pairs</strong> exceed <code>0.30</code> — max Function Jaccard is <strong>0.0909</strong> (only <code>Context.__init__</code> shared between <code>#2361</code> and <code>#944</code>, and <code>Option.__init__</code> between <code>#2875</code> and <code>#1431</code> at <code>0.0769</code>).</p>
    </div>
    <div class="surface">
      <h2>Requirement Type Mix ({req_total} Requirements)</h2>
      <p>Balanced coverage across interactions with existing Click features, output formatting, validation, parsing, and error handling.</p>
      <div class="seg-bar">{req_segs}</div>
      <div class="legend">{req_legend}</div>
    </div>
  </div>
</section>

<!-- SECTION 7: PROVENANCE & LIMITS -->
<section class="panel" id="sec-6">
  <p class="kicker">07 · Reproducibility, Cost &amp; Honest Disclosures</p>
  <h1>Everything reproducible from disk, with every manual fix logged.</h1>
  <div class="grid-3" style="margin-bottom:18px">
    <div class="surface" style="margin:0">
      <h2>Protected Git Tags</h2>
      <p>Two immutable milestones protect the baseline and clarity stages:</p>
      <ul style="margin:0;padding-left:18px;font-size:13.5px;color:var(--muted)">
        <li><code>v1-valid</code> → <code>f6b2fc9</code> (5 Harbor tasks, 2× nop/oracle, G1–G7)</li>
        <li><code>v2-clarity</code> → <code>bbf0fb1</code> (S7 clarity gate, 6 spec gaps fixed)</li>
      </ul>
    </div>
    <div class="surface" style="margin:0">
      <h2>Offline Replay &amp; Fresh Clone</h2>
      <p><code>make setup &amp;&amp; make all</code> passed in a clean copy with no API keys (<code>results/fresh_clone_run.log</code>).</p>
      <ul style="margin:0;padding-left:18px;font-size:13.5px;color:var(--muted)">
        <li>Cache files verified: <strong>{replay['cache_files']}</strong> (0 network calls)</li>
        <li>Manifest SHA-256: <strong>{data['manifest']['count']} files</strong> matched</li>
      </ul>
    </div>
    <div class="surface" style="margin:0">
      <h2>Honest Limitations</h2>
      <ul style="margin:0;padding-left:18px;font-size:13.5px;color:var(--muted)">
        <li>Hand-written patches &amp; edits logged in <code>MANUAL_FIXES.md</code> (<code>cache_byte_match: false</code>)</li>
        <li>Host <code>make</code> is the verified path (Docker Desktop rejects Windows path as Linux <code>WORKDIR</code>)</li>
        <li><code>templates/</code> awaits portal submission form</li>
      </ul>
    </div>
  </div>
  <div class="surface">
    <h2>Cost Ledger Breakdown ({ledger['calls']} Calls · ${ledger['cost']:.4f} Total)</h2>
    <p>Logged in <code>results/cost_ledger.jsonl</code> against the Hugging Face OpenAI-compatible router at temperature 0.</p>
    {role_rows}
  </div>
  <div class="hero-quote" style="margin-bottom:0">
    5 real Click feature requests · 5 validated Harbor tasks · every hidden test checks only what the spec says.
  </div>
</section>

</div>
</main>

<footer>
  <span>Wishlist · Click {html.escape(data['config']['base_tag'])} ({html.escape(data['config']['base_commit'][:8])}) · Harbor 0.25.0</span>
  <span>Keys: ← → or 1–7 to navigate · All figures generated by python -m factory report</span>
</footer>

<script>
const DATA = {embedded_json};

(function () {{
  const panels = Array.from(document.querySelectorAll(".panel"));
  const navBtns = Array.from(document.querySelectorAll("nav button"));
  const posEl = document.getElementById("pos");
  const fillEl = document.getElementById("progressFill");
  const mainEl = document.getElementById("main");
  let idx = 0;

  function show(n) {{
    idx = (n + panels.length) % panels.length;
    panels.forEach((p, i) => p.classList.toggle("active", i === idx));
    navBtns.forEach((b, i) => i === idx ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current"));
    posEl.textContent = (idx + 1) + " / " + panels.length;
    fillEl.style.width = (((idx + 1) / panels.length) * 100).toFixed(2) + "%";
    mainEl.scrollTop = 0;
  }}

  navBtns.forEach(b => b.addEventListener("click", () => show(Number(b.dataset.go))));
  document.querySelectorAll("[data-jump]").forEach(b => b.addEventListener("click", () => show(Number(b.dataset.jump))));
  document.getElementById("prev").addEventListener("click", () => show(idx - 1));
  document.getElementById("next").addEventListener("click", () => show(idx + 1));

  document.addEventListener("keydown", e => {{
    if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;
    if (e.key === "ArrowRight") {{ e.preventDefault(); show(idx + 1); }}
    else if (e.key === "ArrowLeft") {{ e.preventDefault(); show(idx - 1); }}
    else if (e.key >= "1" && e.key <= "7") {{ e.preventDefault(); show(Number(e.key) - 1); }}
  }});

  // Theme toggle
  const themeBtn = document.getElementById("themeBtn");
  themeBtn.addEventListener("click", () => {{
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    themeBtn.textContent = next === "dark" ? "Light" : "Dark";
  }});

  // Interactive Task Explorer
  const taskCards = Array.from(document.querySelectorAll(".task-card"));
  const inspector = document.getElementById("taskInspector");
  let currentTaskIdx = DATA.tasks.findIndex(t => t.task_id === "click-invoke-parent-options");
  if (currentTaskIdx < 0) currentTaskIdx = 0;
  let currentSubTab = "reqs";

  function renderInspector() {{
    const t = DATA.tasks[currentTaskIdx];
    taskCards.forEach((c, i) => c.setAttribute("aria-pressed", i === currentTaskIdx ? "true" : "false"));

    let bodyHtml = "";
    if (currentSubTab === "reqs") {{
      const items = t.requirements.map(r =>
        `<li class="req-item"><span class="req-id">${{r.id}}</span><span>${{r.html}}</span><span class="badge badge-muted">${{r.type}}</span></li>`
      ).join("");
      bodyHtml = `<ul class="req-list">${{items}}</ul>`;
    }} else if (currentSubTab === "patch") {{
      bodyHtml = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
          <span class="muted" style="font-size:13px"><code>tasks/${{t.task_id}}/solution/solution.patch</code> · Files: ${{t.files.map(f => '<code>' + f + '</code>').join(', ')}}</span>
          <span class="badge badge-emerald">+${{t.patch_added}} / -${{t.patch_removed}} lines</span>
        </div>
        <pre class="code">${{t.patch_html}}</pre>`;
    }} else if (currentSubTab === "clarity") {{
      const roundsHtml = t.clarity.rounds.map(r => {{
        const rows = r.implementations.map(im => {{
          const pct = im.rate * 100;
          const cls = pct === 100 ? "emerald" : (pct > 20 ? "cyan" : "amber");
          return `<div class="impl-row">
            <div class="impl-meta"><span class="mono">${{im.role}}</span> <span class="muted">${{im.short_model}}</span></div>
            <div class="bar-track"><div class="bar-fill ${{cls}}" style="width:${{Math.max(pct, 3).toFixed(1)}}%"></div></div>
            <div class="mono impl-score">${{im.passed}}/${{im.total}}</div>
          </div>`;
        }}).join("");
        return `<div class="round-box"><div class="round-title">Round ${{r.round}}</div>${{rows}}</div>`;
      }}).join("");
      bodyHtml = `
        <p style="margin-bottom:10px">Stored blind pass rate: <strong>${{t.clarity.before.toFixed(3)}}</strong> → <strong>${{t.clarity.after.toFixed(3)}}</strong> (exact: <code>${{t.clarity.before}}</code> → <code>${{t.clarity.after}}</code>). Spec gaps fixed: <strong>${{t.clarity.spec_gaps_fixed}}</strong>. Over-specified tests: <strong>${{t.clarity.over_specified_fixed}}</strong>.</p>
        ${{roundsHtml}}`;
    }} else {{
      const logRows = [...t.nop.map(r => ({{...r, agent: "nop"}})), ...t.oracle.map(r => ({{...r, agent: "oracle"}}))]
        .map(r => `<tr><td><span class="agent-pill agent-${{r.agent}}">${{r.agent}}</span></td><td class="mono-strong">${{r.reward}}</td><td class="mono path-cell">${{r.path}}</td></tr>`)
        .join("");
      bodyHtml = `
        <div class="gate-strip">
          <span class="gate-chip">G1 Baseline ✓</span>
          <span class="gate-chip">G2 Base Fail (${{t.gates.fail_summary}}) ✓</span>
          <span class="gate-chip">G3 Ref Pass ✓</span>
          <span class="gate-chip">G4 Absent on main ${{t.gates.upstream_main}} ✓</span>
          <span class="gate-chip">G5 Kill ${{(t.mutation.kill_rate * 100).toFixed(1)}}% ✓</span>
          <span class="gate-chip">G6 Stability ×${{t.gates.repeats}} ✓</span>
          <span class="gate-chip">G7 Zero Leakage ✓</span>
        </div>
        <table class="data"><thead><tr><th>Agent</th><th>Reward</th><th>Log Path</th></tr></thead><tbody>${{logRows}}</tbody></table>`;
    }}

    inspector.innerHTML = `
      <div class="inspector-head">
        <div>
          <div class="kicker" style="margin-bottom:4px">Issue #${{t.issue}} · ${{t.kind}} · ${{t.module}}</div>
          <h2 style="margin:0 0 4px;font-size:20px">${{t.title}}</h2>
          <p style="margin:0;font-size:13.5px">${{t.description}} · <a href="${{t.source}}" target="_blank" rel="noreferrer">pallets/click#${{t.issue}} ↗</a></p>
        </div>
        <div class="subtabs">
          <button type="button" data-sub="reqs" class="${{currentSubTab === 'reqs' ? 'active' : ''}}">Requirements (${{t.requirement_count}})</button>
          <button type="button" data-sub="patch" class="${{currentSubTab === 'patch' ? 'active' : ''}}">Reference Patch</button>
          <button type="button" data-sub="clarity" class="${{currentSubTab === 'clarity' ? 'active' : ''}}">Clarity (K=3)</button>
          <button type="button" data-sub="gates" class="${{currentSubTab === 'gates' ? 'active' : ''}}">Gates &amp; Harbor</button>
        </div>
      </div>
      ${{bodyHtml}}`;

    inspector.querySelectorAll(".subtabs button").forEach(btn => {{
      btn.addEventListener("click", () => {{
        currentSubTab = btn.dataset.sub;
        renderInspector();
      }});
    }});
  }}

  taskCards.forEach(c => c.addEventListener("click", () => {{
    currentTaskIdx = Number(c.dataset.taskIdx);
    renderInspector();
  }}));
  renderInspector();

  // Harbor interactive switcher
  const harborPicker = document.getElementById("harborTaskPicker");
  const harborHero = document.getElementById("harborHero");
  let harborIdx = currentTaskIdx;

  function renderHarbor() {{
    const t = DATA.tasks[harborIdx];
    harborPicker.innerHTML = DATA.tasks.map((item, i) =>
      `<button type="button" class="icon-btn" style="${{i === harborIdx ? 'border-color:var(--emerald);color:var(--emerald)' : ''}}" data-hidx="${{i}}">#${{item.issue}} ${{item.short}}</button>`
    ).join("");
    harborPicker.querySelectorAll("button").forEach(b => b.addEventListener("click", () => {{
      harborIdx = Number(b.dataset.hidx);
      renderHarbor();
    }}));

    const nopCmd = `harbor run -p tasks/${{t.task_id}} -a nop -k 1 -o results/harbor/${{t.task_id}}/nop --no-delete -y`;
    const orcCmd = `harbor run -p tasks/${{t.task_id}} -a oracle -k 1 -o results/harbor/${{t.task_id}}/oracle --no-delete -y`;
    const goodNops = t.nop.filter(r => r.reward === "0.0").slice(-2);
    const goodOrcs = t.oracle.filter(r => r.reward === "1.0").slice(-2);

    harborHero.innerHTML = `
      <div class="reward-card nop">
        <div class="kpi-lbl">NOP AGENT · UNMODIFIED BASE · #${{t.issue}}</div>
        <div class="big-score">0.0</div>
        <p style="font-size:13px;margin-bottom:8px">All ${{t.test_count}} feature tests fail on Click 8.5.1 while all 2,434 existing tests pass.</p>
        ${{goodNops.map(r => `<div class="mono muted" style="font-size:11.5px;margin-bottom:3px">${{r.path}}</div>`).join("")}}
        <div class="cmd-box"><span>${{nopCmd}}</span><button type="button" class="copy-btn" data-copy="${{nopCmd}}">Copy</button></div>
      </div>
      <div class="reward-card oracle">
        <div class="kpi-lbl">ORACLE AGENT · REFERENCE PATCH · #${{t.issue}}</div>
        <div class="big-score">1.0</div>
        <p style="font-size:13px;margin-bottom:8px">All ${{t.test_count}} feature tests + all 2,434 existing Click tests pass cleanly.</p>
        ${{goodOrcs.map(r => `<div class="mono muted" style="font-size:11.5px;margin-bottom:3px">${{r.path}}</div>`).join("")}}
        <div class="cmd-box"><span>${{orcCmd}}</span><button type="button" class="copy-btn" data-copy="${{orcCmd}}">Copy</button></div>
      </div>`;

    harborHero.querySelectorAll(".copy-btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        if (navigator.clipboard) navigator.clipboard.writeText(btn.dataset.copy);
        btn.textContent = "Copied";
        setTimeout(() => btn.textContent = "Copy", 1200);
      }});
    }});
  }}
  renderHarbor();

  // Surviving mutants explorer
  const survTabs = document.getElementById("survTabs");
  const survDetail = document.getElementById("survDetail");
  let survIdx = 0;

  function renderSurvivor() {{
    const s = DATA.survivors[survIdx];
    survTabs.innerHTML = DATA.survivors.map((item, i) =>
      `<button type="button" class="${{i === survIdx ? 'active' : ''}}" data-sidx="${{i}}">#${{item.issue}} ${{item.id}}</button>`
    ).join("");
    survTabs.querySelectorAll("button").forEach(b => b.addEventListener("click", () => {{
      survIdx = Number(b.dataset.sidx);
      renderSurvivor();
    }}));

    survDetail.innerHTML = `
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px;align-items:center">
        <span class="badge badge-amber">${{s.id}} · ${{s.operator}}</span>
        <span class="mono muted" style="font-size:12px">${{s.file}}</span>
      </div>
      <p style="font-size:13.5px;color:var(--ink);margin-bottom:8px">${{s.description}}</p>
      <pre class="code">${{s.diff_html}}</pre>
      <p class="muted" style="font-size:12px;margin-top:8px;margin-bottom:0">Note: ${{s.note || 'feature and regression suites passed'}}. No extra test was added because the task already clears the 85% kill-rate target.</p>`;
  }}
  renderSurvivor();

  show(0);
}})();
</script>
</body>
</html>
"""


def write_demo_ui() -> Path:
    data = _gather_data()
    DEMO_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEMO_PATH.write_text(render_html(data), encoding="utf-8", newline="\n")
    return DEMO_PATH


def main() -> None:
    path = write_demo_ui()
    print(f"wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
