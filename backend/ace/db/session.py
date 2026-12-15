"""Engine management and fast bulk I/O helpers."""
from __future__ import annotations

import io
import json
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Engine, create_engine, insert, text

from ace.config import settings
from ace.db import schema


@lru_cache(maxsize=4)
def get_engine(url: str | None = None) -> Engine:
    return create_engine(url or settings.database_url, pool_pre_ping=True, future=True)


def init_db(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    schema.metadata.create_all(engine)


def log_event(component: str, event: str, detail: dict[str, Any] | None = None,
              engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    with engine.begin() as conn:
        conn.execute(insert(schema.update_log).values(
            component=component, event=event, detail=_jsonable(detail or {})))


def _jsonable(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=_default))


def _default(o: Any) -> Any:
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def jsonable(obj: Any) -> Any:
    """Convert numpy / pandas values (incl. NaN -> None) to JSON-safe Python."""
    return _clean(_jsonable(obj))


def _clean(o: Any) -> Any:
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def copy_dataframe(df: pd.DataFrame, table: str, engine: Engine | None = None,
                   truncate: bool = False) -> int:
    """Bulk-load a DataFrame into an existing table using PostgreSQL COPY."""
    engine = engine or get_engine()
    if df.empty:
        return 0
    df = _coerce_types(df, table)
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    cols = ",".join(f'"{c}"' for c in df.columns)
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            if truncate:
                cur.execute(f'TRUNCATE "{table}" CASCADE')
            with cur.copy(f'COPY "{table}" ({cols}) FROM STDIN WITH (FORMAT csv, NULL \'\\N\')') as cp:
                while chunk := buf.read(1 << 20):
                    cp.write(chunk)
        raw.commit()
    finally:
        raw.close()
    return len(df)


def _coerce_types(df: pd.DataFrame, table: str) -> pd.DataFrame:
    """Cast columns to the target table's types so COPY accepts them (e.g. 32.0 -> 32)."""
    from sqlalchemy import BigInteger, Boolean, Integer
    t = schema.metadata.tables.get(table)
    if t is None:
        return df
    df = df.copy()
    for col in t.columns:
        if col.name not in df.columns:
            continue
        if isinstance(col.type, (Integer, BigInteger)):
            df[col.name] = pd.to_numeric(df[col.name], errors="coerce").round().astype("Int64")
        elif isinstance(col.type, Boolean):
            df[col.name] = df[col.name].map({True: "t", False: "f", 1: "t", 0: "f"})
    return df


def read_sql(query: str, params: dict[str, Any] | None = None,
             engine: Engine | None = None) -> pd.DataFrame:
    engine = engine or get_engine()
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn, params=params)
