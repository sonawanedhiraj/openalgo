# ruff: noqa  -- one-off research script, kept as run
import pandas as pd

Q = "C:/workspace/ai-trade-agent/research_db/r105/"
pd.concat(
    [pd.read_csv(f"{Q}out_{r}/r104_need_fetch.csv") for r in ["ALL", *"ABCDE"]]
).drop_duplicates().to_csv(Q + "need_union.csv", index=False)
