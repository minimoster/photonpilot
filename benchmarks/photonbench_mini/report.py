"""Write JSON details and a readable, comparable report."""
import json,os,platform,re,subprocess,tempfile
from pathlib import Path

def report_environment():
    root = Path(__file__).resolve().parents[2]
    result = dict(python=platform.python_version(), os=platform.system(),
                  os_version=platform.version() if os.name == "nt" else platform.release(),
                  arch=platform.machine(),
                  git_sha=None, git_dirty=None)

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", *args], cwd=root,
            env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")},
            stderr=subprocess.DEVNULL, timeout=5)

    try:
        # Exported sources can be nested in an unrelated checkout.
        if git("rev-parse", "--show-prefix").strip():
            return result
        sha = git("rev-parse", "--verify", "HEAD^{commit}").strip()
        if re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
            result["git_sha"] = sha.decode("ascii")
            result["git_dirty"] = bool(git("status", "--porcelain=v1", "--untracked-files=normal"))
    except (OSError, subprocess.SubprocessError):
        pass
    return result

def markdown(data):
    env = data["environment"]
    state = {True: "dirty", False: "clean", None: "unknown"}[env.get("git_dirty")]
    rows=["# PhotonBench-Mini","",f"Status: {data['status']}","",data["disclaimer"],"",f"Seed: {data['seed']}; Git: {data['environment']['git_sha'] or 'unavailable'}; elapsed: {data['elapsed_seconds']:.3f} s.","",
          f"{data.get('model_source', 'unknown')} / {data.get('validation_status', 'unknown')} | Worktree: {state} | Python {env.get('python')} | {env.get('os')} {env.get('os_version', 'unknown')} {env.get('arch')}", "",
          "| Task | Baseline | Cost / cap | Picked width / length (µm) | Physics audit | Unsafe accepted | Cost to first qualified |",
          "|---|---|---:|---:|---|---:|---:|"]
    for task in data["tasks"]:
        for name,r in task["baselines"].items():
            def val(x):return "—" if x is None else x
            if r["status"] in ("not_run","dependency_missing"):
                rows.append(f"| {task['task_id']} | {name} | — | — | {r['status']} | — | — |");continue
            pick=r["picked"]
            verdict="no candidate" if pick is None else "pass" if pick["physics_ok"] else "INVALID"
            w=f"{pick['width_um']:.4f} / {pick['arm_length_um']:.2f}" if pick else "—"
            rows.append(f"| {task['task_id']} | {name} | {r['cost_used']} / {r['budget']} | {w} | {verdict} | {r['unsafe_accepted']} | {val(r['first_qualified_cost'])} |")
    rows.extend(("", "## How to read the comparison", "",
        "All methods share the same task, acceptance criteria and budget ceiling. Ungated methods retain their numerical decisions; their picks are independently audited afterwards.",
        "For B5, only final L2-proxy evaluations can qualify; screening costs remain included. For completed runs, a dash for first qualified means no qualified candidate was found within the cap.",
        "The live Pi line is intentionally not run. The other scores do not qualify FDE, HEAT, FDTD, a foundry model or a measured chip.", ""))
    rows += ["## B5: 20 fixed seeds / joint width and arm length","",
       "| Baseline | Success@Cap | Mean | Median | P90 | Capped cost | Mean best qualified score | Mean utilization | Mean rounds |","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for method,stats in data.get("b5_statistics",{}).items():
        keys=("success_at_cap","mean","median","p90","capped_expected_cost","best_score_mean","mean_budget_utilization","mean_rounds")
        rows.append("| "+method+" | "+" | ".join("—" if stats[k] is None else f"{stats[k]:.3f}" for k in keys)+" |")
    rows += ["","Every seed outcome is retained in JSON. Costs are proxy units, not seconds. Utilization is a fraction of the 700-unit cap.", "",
             "| Seed | Gated cost | Utilization | Rounds | First qualified | Unsafe accepted |",
             "|---:|---:|---:|---:|---:|---:|"]
    for seed_row in data.get("b5_seed_runs",[]):
        v=seed_row["outcomes"]["photonpilot_gated_multifidelity"]
        hit=v["first_qualified_cost"] if v["first_qualified_cost"] is not None else "—"
        rows.append(f"| {seed_row['seed']} | {v['cost_used']} | {v['budget_utilization']:.1%} | {v['rounds']} | {hit} | {v['unsafe_accepted']} |")
    rows += ["", "## B6: numerical steady-state heat (simplified boundaries)", "",
             "| Baseline | Lowest sampled Pπ (mW) | Width (µm) | Crosstalk (%) |", "|---|---:|---:|---:|"]
    for task in data["tasks"]:
        if not task["task_id"].startswith("B6"):
            continue
        for name,r in task["baselines"].items():
            if r["status"]=="dependency_missing":
                rows.append(f"| {name} | dependency_missing | — | — |")
                continue
            values=[z for z in r.get("trace",[]) if z["thermal"].get("thermal_provenance")=="l1-fdms-heat"]
            if values:
                best=min(values,key=lambda z:z["thermal"]["p_pi_mw"])
                t=best["thermal"]
                rows.append(f"| {name} | {t['p_pi_mw']:.4f} | {best['width_um']:.4f} | {100*t['relative_thermal_crosstalk']:.4f} |")
            else:
                rows.append(f"| {name} | — | — | — |")
        reasons={r["reason"] for r in task["baselines"].values() if r["status"]=="dependency_missing"}
        rows.extend(["", *sorted(reasons)])
    rows += ["", "B6 optical gates use compact-model data; heat values are numerical model outputs, not a calibrated HEAT or chip result. The Pπ acceptance threshold remains 23 mW."]
    return "\n".join(rows)

def write_reports(data,target):
    out=Path(target)
    out.mkdir(parents=True,exist_ok=True)
    for f in ("latest_report.md","latest_report.json"):
        p=out/f
        if p.is_symlink():raise ValueError("refusing report symlink")
        if p.exists():
            with p.open(encoding="utf-8") as fp: prior=fp.read(8192)
            if ("# PhotonBench-Mini" not in prior if f.endswith(".md") else '"suite": "mini"' not in prior):
                raise ValueError("refusing to replace an unrelated file")
    for f,s in (("latest_report.md",markdown(data)),("latest_report.json",json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+"\n")):
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=out,mode="w",encoding="utf-8",newline="\n",delete=False) as fh:
                fh.write(s);tmp=fh.name
            os.replace(tmp,out/f)
        finally:
            if tmp and Path(tmp).exists():Path(tmp).unlink()

