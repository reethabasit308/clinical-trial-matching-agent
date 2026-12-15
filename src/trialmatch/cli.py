"""trialmatch command line."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import evaluate, graph, synth
from .criteria import compile_trial
from .retrieve import Index, load_trials


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="trialmatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("compile", help="show every trial's compiled criteria")
    m = sub.add_parser("match", help="match one synthetic patient and stop at the coordinator step")
    m.add_argument("patient", help="index into the synthetic cohort, e.g. 2")
    ev = sub.add_parser("eval")
    ev.add_argument("--baseline", type=Path, default=Path("evals/baseline.json"))
    ev.add_argument("--write-baseline", action="store_true")
    sv = sub.add_parser("serve")
    sv.add_argument("--port", type=int, default=8780)
    a = p.parse_args(argv)

    if a.cmd == "compile":
        for nct, t in load_trials().items():
            print(f"\n{nct}  {t['title']}")
            for c in compile_trial(t).criteria:
                print(f"  {c.section:<9} {c.kind:<10} {c.subject or '':<36} {c.op or '':<8} {c.low} {c.high} {c.unit or ''} "
                      f"window={c.window_days} min_days={c.min_duration_days}   | {c.text}")
    elif a.cmd == "match":
        facts = synth.patients()[int(a.patient)]
        app = graph.build(Index(load_trials()))
        out = app.invoke({"chart": synth.chart(facts), "today": synth.TODAY.isoformat()}, {"configurable": {"thread_id": "cli"}})
        for x in sorted(out.get("assessments", []), key=lambda x: x["score"], reverse=True):
            print(f"{x['nct_id']} {x['decision']:<13} blocking={x['blocking']} verify={x['to_verify']}")
    elif a.cmd == "eval":
        r = evaluate.run()
        print(json.dumps({k: v for k, v in r.items() if k != "errors"}, indent=2))
        if a.write_baseline:
            a.baseline.write_text(json.dumps({k: v for k, v in r.items() if isinstance(v, float)}, indent=2) + "\n")
        elif a.baseline.exists():
            problems = evaluate.regression(r, a.baseline)
            if problems:
                raise SystemExit("regression:\n" + "\n".join(problems))
    elif a.cmd == "serve":
        import uvicorn

        uvicorn.run("trialmatch.api:app", host="0.0.0.0", port=a.port)


if __name__ == "__main__":
    main()
