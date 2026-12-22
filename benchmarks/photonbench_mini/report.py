"""Write JSON details and a readable, comparable report."""
import json,os,tempfile
from pathlib import Path

def markdown(data):
    rows=["# PhotonBench-Mini","",data["disclaimer"],"",f"Seed: {data['seed']}; Git: {data['environment']['git_sha'] or 'unavailable'}; elapsed: {data['elapsed_seconds']:.3f} s.","",
          "| Task | Baseline | Cost / cap | Picked width (µm) | Physics audit | Unsafe accepted | Cost to first qualified |",
          "|---|---|---:|---:|---|---:|---:|"]
    for task in data["tasks"]:
        for name,r in task["baselines"].items():
            def val(x):return "—" if x is None else x
            if r["status"]=="not_run":
                rows.append(f"| {task['task_id']} | {name} | — | — | not_run | — | — |");continue
            pick=r["picked"]
            verdict="no candidate" if pick is None else "pass" if pick["physics_ok"] else "INVALID"
            w=f"{pick['width_um']:.4f}" if pick else "—"
            rows.append(f"| {task['task_id']} | {name} | {r['cost_used']} / {r['budget']} | {w} | {verdict} | {r['unsafe_accepted']} | {val(r['first_qualified_cost'])} |")
    rows.extend(("", "## How to read the comparison", "",
        "All methods share the same task, acceptance criteria and budget ceiling. Ungated methods retain their numerical decisions; their picks are independently audited afterwards.",
        "For B5, only final L2-proxy evaluations can qualify; screening costs remain included. A dash for first qualified means no qualified candidate was found within the cap, not a zero cost.",
        "The live Pi line is intentionally not run. The other scores do not qualify FDE, HEAT, FDTD, a foundry model or a measured chip.", ""))
    rows += ["## B5: 20 fixed seeds / joint width and arm length","",
       "| Baseline | Success@Cap | Mean | Median | P90 | Capped cost | Mean best qualified score |","|---|---:|---:|---:|---:|---:|---:|"]
    for method,stats in data.get("b5_statistics",{}).items():
        keys=("success_at_cap","mean","median","p90","capped_expected_cost","best_score_mean")
        rows.append("| "+method+" | "+" | ".join("—" if stats[k] is None else f"{stats[k]:.3f}" for k in keys)+" |")
    rows += ["","Every seed outcome is retained in JSON. Costs are proxy units, not seconds."]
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

