"""Resolve external player names (e.g. ESPN "Carlos Alcaraz", country "ESP") to player ids."""
from __future__ import annotations

from collections import defaultdict

import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ace.db import schema
from ace.db.session import get_engine, read_sql
from ace.processing.entity import norm, parse_abbrev


class PlayerResolver:
    def __init__(self):
        p = read_sql("""SELECT p.id, p.tour, p.full_name, p.first_name, p.last_name, p.ioc,
                               (s.player_id IS NOT NULL) AS active
                        FROM players p LEFT JOIN player_state s ON s.player_id = p.id""")
        a = read_sql("SELECT player_id, provider, external_id, alias FROM player_aliases")
        self.alias = {(r.provider, r.external_id): int(r.player_id) for r in a.itertuples()}
        self.by_full: dict = defaultdict(list)
        self.by_key: dict = defaultdict(list)
        self.info = p.set_index("id")
        for r in p.itertuples():
            self.by_full[(r.tour, norm(r.full_name))].append(r.id)
            if r.first_name and r.last_name:
                self.by_key[(r.tour, norm(r.last_name) + "|" + norm(r.first_name)[:1])].append(r.id)
            elif r.full_name and str(r.full_name).endswith("."):
                self.by_key[(r.tour, "|".join(parse_abbrev(r.full_name)))].append(r.id)
        self.pending: list[dict] = []

    def _pick(self, ids: list[int], country: str | None) -> int | None:
        if not ids:
            return None
        df = self.info.loc[ids]
        act = df[df["active"]]
        if len(act):
            df = act
        if country and len(df) > 1:
            same = df[df["ioc"] == country]
            if len(same):
                df = same
        return int(df.index[0]) if len(df) == 1 else None

    def resolve(self, tour: str, name: str | None, country: str | None, provider: str,
                external_id: str | None) -> int | None:
        if not name:
            return None
        key = (provider, f"{tour}:{external_id}")
        if external_id and key in self.alias:
            return self.alias[key]
        pid = self._pick(self.by_full.get((tour, norm(name)), []), country)
        method = "full_name"
        if pid is None:  # surname-first ordering ("Zhang Shuai" vs "Shuai Zhang")
            toks = name.split()
            if len(toks) == 2:
                pid = self._pick(self.by_full.get((tour, norm(toks[1] + toks[0])), []), country)
                method = "full_name_reversed"
        if pid is None:
            toks = name.replace("-", " ").split()
            if len(toks) >= 2:
                cands = []
                for i in range(1, len(toks)):  # try every first/last split
                    first, last = " ".join(toks[:i]), " ".join(toks[i:])
                    cands += self.by_key.get((tour, norm(last) + "|" + norm(first)[:1]), [])
                pid = self._pick(list(dict.fromkeys(cands)), country)
                method = "surname_initial_country"
        if pid is not None and external_id:
            self.alias[key] = pid
            self.pending.append({"player_id": pid, "provider": provider, "external_id": f"{tour}:{external_id}",
                                 "alias": name, "confidence": {"full_name": 0.95, "full_name_reversed": 0.9}.get(method, 0.8),
                                 "method": method})
        return pid

    def flush(self) -> None:
        if not self.pending:
            return
        eng = get_engine()
        with eng.begin() as conn:
            for row in self.pending:
                stmt = pg_insert(schema.player_aliases).values(**row).on_conflict_do_nothing(
                    constraint="uq_alias_provider_ext")
                conn.execute(stmt)
        self.pending = []
