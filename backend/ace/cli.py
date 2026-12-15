"""ACE Intelligence command line.

  ace init-db                 create tables
  ace ingest [--offline]      fetch providers + rebuild canonical tables
  ace features                run the point-in-time feature engine (both tours)
  ace backtest                walk-forward backtest of all models + ensemble
  ace train                   fit production bundles, register (champion/challenger)
  ace discover                discover upcoming matches (ESPN) + resolve players/context
  ace predict                 predict all discovered upcoming matches
  ace grade                   grade finished predictions, print live report
  ace research [--study X]    run the research programme (or one study)
  ace ask "question"          route a research question to studies
  ace rollback --tour atp     re-promote the previous champion
  ace daily                   discover + grade + predict           (run every few hours)
  ace retrain                 ingest + features + backtest + train + research (weekly)
  ace serve                   run the API on :8000
  ace crawl [--once] [--job J]  external-data collector: news, fixtures, weather, venues, availability
  ace status [--out PATH]     write a markdown status report (default docs/STATUS.md)
"""
from __future__ import annotations

import argparse
import json
import sys

from ace.config import get_logger

log = get_logger("ace")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ace", description="ACE Intelligence")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    p = sub.add_parser("ingest")
    p.add_argument("--offline", action="store_true", help="use cached raw files only")
    sub.add_parser("features")
    sub.add_parser("backtest")
    sub.add_parser("train")
    p = sub.add_parser("discover")
    p.add_argument("--days-ahead", type=int, default=10)
    sub.add_parser("predict")
    sub.add_parser("grade")
    p = sub.add_parser("research")
    p.add_argument("--study")
    p.add_argument("--tour")
    p = sub.add_parser("ask")
    p.add_argument("question")
    p = sub.add_parser("rollback")
    p.add_argument("--tour", required=True)
    sub.add_parser("daily")
    p = sub.add_parser("retrain")
    p.add_argument("--offline", action="store_true")
    p = sub.add_parser("crawl")
    p.add_argument("--once", action="store_true", help="run the jobs that are due, then exit")
    p.add_argument("--job", action="append", help="limit to a job (repeatable); implies running it now")
    p = sub.add_parser("status")
    p.add_argument("--out", default="../docs/STATUS.md")
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args(argv)

    if a.cmd == "init-db":
        from ace.db.session import init_db
        init_db()
    elif a.cmd == "ingest":
        from ace.ingest.pipeline import run
        res = run(offline=a.offline)
        print(json.dumps(res.quality, indent=1, default=str))
    elif a.cmd == "crawl":
        from ace.external.crawler import run_due, run_forever
        if a.once or a.job:
            print(json.dumps(run_due(only=a.job, force=bool(a.job)), indent=1, default=str))
        else:
            run_forever()
    elif a.cmd == "features":
        from ace.features.dataset import build_features
        build_features()
    elif a.cmd == "backtest":
        _backtest()
    elif a.cmd == "train":
        _train()
    elif a.cmd == "discover":
        from ace.ingest.espn import discover
        print(f"upserted {discover(days_ahead=a.days_ahead)} fixtures")
    elif a.cmd == "predict":
        from ace.predict.service import predict_upcoming
        print(f"{predict_upcoming()} new predictions")
    elif a.cmd == "grade":
        from ace.learning.evaluate import grade, live_report
        print(f"graded {grade()}")
        print(json.dumps(live_report(), indent=1, default=str)[:4000])
    elif a.cmd == "research":
        from ace.research.agent import run_all, run_study
        fs = run_study(a.study, a.tour) if a.study else run_all()
        for f in fs:
            print(f"[{f.study}/{f.tour}] {f.conclusion}")
    elif a.cmd == "ask":
        from ace.research.agent import ask
        print(json.dumps(ask(a.question), indent=1, default=str)[:6000])
    elif a.cmd == "rollback":
        from ace.learning.registry import rollback
        print(f"champion is now version {rollback(a.tour)}")
    elif a.cmd == "daily":
        _daily()
    elif a.cmd == "retrain":
        from ace.features.dataset import build_features
        from ace.ingest.pipeline import run
        run(offline=a.offline)
        build_features()
        _refresh_external()
        _backtest()
        _train()
        from ace.research.agent import run_all
        run_all()
        _daily()
    elif a.cmd == "status":
        from pathlib import Path
        from ace.learning.status import build
        Path(a.out).write_text(build())
        print(f"wrote {a.out}")
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("ace.api.app:app", host=a.host, port=a.port)
    return 0


def _refresh_external():
    """Re-derive venues, availability history and conditions from the new results, and drop cached feature files."""
    from ace.external.crawler import run_due
    from ace.features.dataset import artifact_dir
    print(json.dumps(run_due(only=["venues", "availability"], force=True), default=str)[:2000])
    for f in ["external_per_player.parquet", "external_atp.parquet", "external_wta.parquet"]:
        (artifact_dir() / f).unlink(missing_ok=True)


def _backtest():
    from ace.backtest.walkforward import run
    s = run()
    for t in ("atp", "wta"):
        if t in s:
            for r in s[t]["leaderboard"]:
                print(f"{t} {r['model']:15s} n={r['n']} acc={r['accuracy']:.4f} ll={r['log_loss']:.4f} brier={r['brier']:.4f}")


def _train():
    import json as _j
    from ace.features.dataset import artifact_dir
    from ace.learning.registry import train_bundle
    summ = _j.loads((artifact_dir() / "backtest_summary.json").read_text())
    for t in ("atp", "wta"):
        print(t, train_bundle(t, summ))


def _daily():
    from ace.ingest.espn import discover
    from ace.learning.evaluate import grade
    from ace.predict.service import predict_upcoming
    n = discover()
    g = grade()
    p = predict_upcoming()
    print(f"fixtures={n} graded={g} new_predictions={p}")


if __name__ == "__main__":
    sys.exit(main())
