"""Autonomous research agent.

Workflow for every question: (1) map the question to one or more registered studies
(hypothesis templates), (2) select data (walk-forward predictions + point-in-time
features), (3) run the analysis with significance tests and baselines, (4) record a
structured finding (hypothesis, method, result, conclusion, recommendation,
limitations) in `research_findings`.

`run_all()` executes the full study programme for both tours (scheduled after each
retrain). `ask(question)` routes a free-text question by keyword; unknown questions
are answered honestly with the list of supported studies rather than an invented
analysis.
"""
from __future__ import annotations

from sqlalchemy import insert

from ace.config import get_logger
from ace.db import schema
from ace.db.session import get_engine, jsonable, log_event
from ace.research.external_studies import EXTERNAL_STUDIES
from ace.research.studies import STUDIES as _CORE_STUDIES, Finding

STUDIES = {**_CORE_STUDIES, **EXTERNAL_STUDIES}

log = get_logger(__name__)
PER_TOUR = {"tour_calibration", "news_injury_reports"}


def _store(f: Finding) -> None:
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(insert(schema.research_findings).values(
            study=f.study + (f":{f.tour}" if f.tour else ""), question=f.question, hypothesis=f.hypothesis,
            method=f.method, result=jsonable({**f.result, "tags": f.tags, "tour": f.tour}),
            conclusion=f.conclusion, significant=f.significant, recommendation=f.recommendation,
            limitations=f.limitations))


def run_study(name: str, tour: str | None = None, store: bool = True) -> list[Finding]:
    fn, _ = STUDIES[name]
    out = []
    tours = [None] if name in PER_TOUR else ([tour] if tour else ["atp", "wta"])
    for t in tours:
        try:
            f = fn() if t is None else fn(t)
        except Exception as e:  # a failing study must not stop the programme
            log.exception("study %s/%s failed", name, t)
            f = Finding(name, name, "", "", {"error": str(e)}, f"Study failed: {e}", None, "", "", t, ["error"])
        out.append(f)
        if store:
            _store(f)
    return out


def run_all(store: bool = True) -> list[Finding]:
    res = []
    for name in STUDIES:
        log.info("research: %s", name)
        res += run_study(name, store=store)
    log_event("research", "run_all", {"findings": len(res)})
    return res


def route(question: str) -> list[str]:
    q = question.lower()
    hits = [name for name, (_, kws) in STUDIES.items() if any(k in q for k in kws)]
    return hits


def ask(question: str, tour: str | None = None) -> dict:
    names = route(question)
    if not names:
        return {"question": question, "answered": False,
                "message": "No registered study matches this question yet. Supported studies: " + ", ".join(STUDIES),
                "findings": []}
    findings = []
    for n in names[:3]:
        findings += [f.dict() for f in run_study(n, tour)]
    return {"question": question, "answered": True, "studies": names[:3], "findings": jsonable(findings)}
