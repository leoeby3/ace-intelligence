"""Plain-markdown status report of the running bot (docs/STATUS.md), readable on a phone in GitHub."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from ace.db.session import read_sql


def _pct(x) -> str:
    return "—" if x is None or pd.isna(x) else f"{100 * x:.1f}%"


def _table(rows: list[list], head: list[str]) -> str:
    if not rows:
        return "_none yet_\n"
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def build() -> str:
    from ace.learning.evaluate import live_report
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = [f"# ACE bot status\n\n_Updated automatically {now}. Research and forecasting only — no betting._\n"]

    asof = read_sql("SELECT tour, max(match_date) AS d, count(*) AS n FROM matches GROUP BY tour ORDER BY tour")
    md.append("## Data\n" + _table([[r.tour.upper(), r.d, f"{r.n:,}"] for r in asof.itertuples()],
                                   ["Tour", "Results up to", "Matches"]))

    mv = read_sql("""SELECT id, tour, created_at, metrics FROM model_versions WHERE status='champion'
                     ORDER BY tour""")
    rows = []
    for r in mv.itertuples():
        lb = (r.metrics or {}).get("leaderboard") or []
        ens = next((x for x in lb if x.get("model") == "ensemble"), lb[0] if lb else {})
        rows.append([r.tour.upper(), f"v{r.id}", str(r.created_at)[:10], ens.get("model", "—"),
                     _pct(ens.get("accuracy")), f"{ens.get('log_loss', float('nan')):.4f}"])
    md.append("## Champion models (walk-forward backtest)\n" +
              _table(rows, ["Tour", "Version", "Trained", "Model", "Accuracy", "Log loss"]))

    rep = live_report()
    if rep.get("n") == 0:
        md.append("## Live track record\n_No graded live forecasts yet._\n")
    else:
        o = rep["overall"]
        rows = [["All", o["n"], _pct(o["accuracy"]), f"{o['log_loss']:.4f}"]]
        rows += [[t.upper(), m["n"], _pct(m["accuracy"]), f"{m['log_loss']:.4f}"] for t, m in rep["by_tour"].items()]
        md.append("## Live track record (forecasts frozen before the match)\n" +
                  _table(rows, ["", "Graded", "Accuracy", "Log loss"]))

    from ace.learning.live_gate import MIN_LIVE_N, report
    comp = report()
    md.append(f"## Model competition (live, same matches; a challenger replaces the champion only after "
              f"≥{MIN_LIVE_N} matches and a clear, significant win)\n" + _table(
        [[r["tour"].upper(), f"v{r['champion_id']}", f"v{r['shadow_id']}", r["n"], _pct(r["champion_acc"]),
          _pct(r["shadow_acc"]), f"{r['diff']:+.4f}"] for r in comp],
        ["Tour", "Champion", "Challenger", "Shared graded", "Champion acc.", "Challenger acc.",
         "Log-loss diff (− = challenger better)"]))
    for t, dr in (rep.get("drift") or {}).items():
        msg = (f"live log loss {dr['live_log_loss']:.4f} vs backtest {dr['expected_log_loss']:.4f} "
               f"(n={dr['n']}, p={dr['p_value_worse']:.3f})" if "live_log_loss" in dr else f"n={dr['n']}")
        md.append(f"**Drift check {t.upper()}:** {dr['status'].upper()} — {msg}\n")
    gates = read_sql("""SELECT at, coalesce(detail->>'note', 'v' || (detail->>'version_id') || ' ' || (detail->>'tour') || ': ' ||
                        CASE WHEN (detail->>'promoted')::boolean THEN 'promoted — ' ELSE 'kept as challenger — ' END ||
                        (detail->>'reason')) AS note FROM update_log WHERE component='registry'
                        AND event IN ('live_gate', 'rollback', 'registered') ORDER BY at DESC LIMIT 6""")
    if len(gates):
        md.append("## Recent model changes\n" + "\n".join(f"- {str(r.at)[:16]}: {r.note or 'registered new version'}"
                                                          for r in gates.itertuples()) + "\n")

    up = read_sql("""SELECT u.start_time_utc, p.tour, u.tournament, p.p1_name, p.p2_name, p.prob_p1, p.confidence
                     FROM predictions p JOIN upcoming_matches u ON u.id = p.upcoming_id
                     WHERE p.outcome IS NULL AND u.start_time_utc >= now() - interval '6 hours'
                     ORDER BY u.start_time_utc LIMIT 25""")
    rows = []
    for r in up.itertuples():
        fav, dog, p = (r.p1_name, r.p2_name, r.prob_p1) if r.prob_p1 >= 0.5 else (r.p2_name, r.p1_name, 1 - r.prob_p1)
        rows.append([str(r.start_time_utc)[:16], r.tour.upper(), r.tournament, f"**{fav}** vs {dog}", _pct(p),
                     r.confidence])
    md.append("## Upcoming forecasts\n" + _table(rows, ["Start (UTC)", "Tour", "Event", "Pick", "Prob.", "Confidence"]))

    rec = read_sql("""SELECT p.p1_name, p.p2_name, p.prob_p1, p.outcome, p.graded_at FROM predictions p
                      WHERE p.outcome IS NOT NULL ORDER BY p.graded_at DESC LIMIT 15""")
    rows = []
    for r in rec.itertuples():
        pick = r.p1_name if r.prob_p1 >= 0.5 else r.p2_name
        ok = (r.prob_p1 >= 0.5) == (r.outcome == 1)
        rows.append([str(r.graded_at)[:10], f"{r.p1_name} vs {r.p2_name}", pick, _pct(max(r.prob_p1, 1 - r.prob_p1)),
                     "✅" if ok else "❌"])
    md.append("## Recently graded\n" + _table(rows, ["Graded", "Match", "Pick", "Prob.", "Result"]))

    inj = read_sql("""SELECT e.event_date, pl.full_name, e.event_type, e.detail FROM player_events e
                      JOIN players pl ON pl.id = e.player_id
                      WHERE e.source IN ('espn','bbc') ORDER BY e.event_date DESC, e.id DESC LIMIT 10""")
    md.append("## Latest injury / withdrawal reports (news)\n" + _table(
        [[r.event_date, r.full_name, r.event_type.replace("news_", ""), (r.detail or "")[:110]] for r in inj.itertuples()],
        ["Date", "Player", "Type", "Report"]))

    rf = read_sql("""SELECT DISTINCT ON (study) study, created_at, significant, conclusion FROM research_findings
                     ORDER BY study, created_at DESC""")
    rf = rf.sort_values("created_at", ascending=False).head(12)
    md.append("## Research findings (latest per study)\n" + _table(
        [[r.study, str(r.created_at)[:10], {True: "yes", False: "no"}.get(r.significant, "—"), (r.conclusion or "")[:160]]
         for r in rf.itertuples()], ["Study", "Run", "Significant", "Conclusion"]))

    jobs = read_sql("""SELECT DISTINCT ON (detail->>'job') detail->>'job' AS job, event, at FROM update_log
                       WHERE component='crawler' ORDER BY detail->>'job', at DESC""")
    md.append("## Collectors\n" + _table([[r.job, r.event.replace("job_", ""), str(r.at)[:16]] for r in jobs.itertuples()],
                                         ["Job", "Last result", "At (UTC)"]))
    return "\n".join(md)
