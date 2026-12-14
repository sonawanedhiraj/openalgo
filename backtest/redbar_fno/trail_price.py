# ruff: noqa  -- one-off research script, kept as run
"""Price trail variants (trail_variants.csv) on the ITM1 put, same filters as exit_variants_price.py
(quality + max 5/day, NIFTY-oversold skip, Rs50k monthly stop, 1% slippage/leg). Writes trail_monthly_2026.csv."""

import math

import numpy as np
import pandas as pd
from exit_variants_price import bs_put, mstop  # noqa
