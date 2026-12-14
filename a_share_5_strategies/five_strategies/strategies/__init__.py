# -*- coding: utf-8 -*-
from .s1_tail import TailStrategy
from .s2_qulla import QullaStrategy
from .s3_minervini import MinerviniStrategy
from .s4_canslim import CanslimStrategy
from .s5_magic import MagicStrategy

SHORT_IDS = ("s1", "s2")
MID_IDS = ("s3", "s4", "s5")
FUND_IDS = ("s4", "s5")


def build(sid, mid_universe, fundamentals=None, industry=None, short_universe=None):
    if sid == "s1":
        return TailStrategy(short_universe)
    if sid == "s2":
        return QullaStrategy(short_universe)
    if sid == "s3":
        return MinerviniStrategy(mid_universe)
    if sid == "s4":
        return CanslimStrategy(fundamentals or {}, mid_universe)
    if sid == "s5":
        return MagicStrategy(fundamentals or {}, industry, mid_universe)
    raise ValueError(sid)
