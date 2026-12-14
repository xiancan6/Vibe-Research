# -*- coding: utf-8 -*-
"""
五策略模拟账户 —— 全部阈值集中在这里。

只做模拟记账：不连券商、不下真实订单。改阈值只改本文件即可。
费用默认值是常见口径；如与原有程序 config.py 的费用不同，请把下面「费用」一节改成与原程序一致。
"""
import os

# ============================================================
# 路径
# ============================================================
BASE_DIR = os.environ.get("A5_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")            # 行情/财报缓存
STATE_DIR = os.path.join(BASE_DIR, "accounts")       # 各策略账户状态（JSON）
REPORT_DIR = os.path.join(BASE_DIR, "reports")       # 回测报告、日报
LOG_DIR = os.path.join(BASE_DIR, "logs")

# ============================================================
# 账户与费用（沿用现有口径，如不同请改成原 config.py 的数值）
# ============================================================
INITIAL_CASH = 100_000.0          # 每个策略一个 10 万元模拟账户
LOT_SIZE = 100                    # 一手 100 股，不足一手跳过
COMMISSION_RATE = 0.00025         # 佣金 万2.5（买卖双向）
COMMISSION_MIN = 5.0              # 佣金最低 5 元
STAMP_DUTY_RATE = 0.0005          # 印花税 0.05%（仅卖出）
TRANSFER_FEE_RATE = 0.00001       # 过户费 0.001%（买卖双向）

BENCHMARK = "000300"              # 沪深300

# ============================================================
# 通用股票池过滤
# ============================================================
EXCLUDE_ST = True                 # 排除 ST / *ST（按当前名称判断）
EXCLUDE_BJ = True                 # 排除北交所
MIN_LISTED_DAYS = 365             # 上市满 1 年（自然日）
MIN_LISTED_TRADING_DAYS_SHORT = 60  # 短线策略（策略1尾盘）放宽到上市满 60 个交易日

# 涨跌停幅度（ST 已排除）
LIMIT_MAIN = 0.10                 # 沪深主板
LIMIT_GEM_STAR = 0.20             # 创业板 300/301、科创板 688/689

# 中长线（策略3/4/5）用指数成分股做股票池，加快速度；短线（策略1/2）扫全市场
MID_LONG_UNIVERSE_INDEXES = ["000300", "000905", "000852"]   # 沪深300+中证500+中证1000
SHORT_UNIVERSE = "all"            # "all"=全市场；也可改成 "index" 用上面的成分股

# 行情：前复权日线（信号与成交都用前复权价，近似处理分红除权）
PRICE_ADJUST = "qfq"
HIST_SOURCE = "auto"              # auto=东方财富优先、限流时自动改用腾讯；也可固定 "em" 或 "tx"
HISTORY_CALENDAR_DAYS = 560       # 每只股票至少回看这么多自然日（够算 250 日线+12个月涨幅）
DOWNLOAD_THREADS = 8              # 下载并发
DOWNLOAD_RETRY = 3
DOWNLOAD_SLEEP = 0.05             # 每次请求后的间隔（秒），被限流时调大
FIN_CACHE_DAYS = 7                # 财报缓存几天后刷新
FIN_PERIODS = 20                  # 财报只取最近 20 个报告期（5 年），够算 3 年 EPS 增长和单季同比
FIN_THREADS = 12                  # 财报下载并发

# ============================================================
# 策略 1：尾盘选股法（短线）
# ============================================================
S1 = dict(
    name="尾盘选股法",
    max_positions=3,              # 超 3 只按量比取前 3
    pct_chg_min=1.5,              # 当日涨幅下限 %
    pct_chg_max=5.0,              # 当日涨幅上限 %
    vol_ratio_min=1.2,            # 量比 = 当日量 ÷ 前5日均量
    vol_ratio_days=5,
    turnover_min=3.0,             # 换手率下限 %
    turnover_max=15.0,            # 换手率上限 %
    float_mv_max=200e8,           # 流通市值 ≤ 200 亿
    limit_up_lookback=20,         # 近 20 日有过涨停
    ma_short=5, ma_mid=10, ma_long=20,  # 收盘在 5/10/20 日线上且 5>10>20
    bias5_max=5.0,                # 5 日乖离 < 5%
    take_profit=0.03,             # 次日最高 ≥ 买价×1.03 按 +3% 卖
    close_sell_day=1,             # 买入后第几个交易日收盘卖（"否则次日收盘卖"）
    max_hold_days=3,              # 最长 3 天（收盘卖不出/跌停顺延时的上限）
)

# ============================================================
# 策略 2：Qullamaggie 突破
# ============================================================
S2 = dict(
    name="Qullamaggie突破",
    max_positions=5,              # 超 5 只按 3 个月涨幅取
    momentum_windows=(22, 67, 126),
    momentum_min=0.30,            # 任一窗口涨幅 ≥ 30%
    adr_days=20,
    adr_min=0.04,                 # ADR ≥ 4%（近20日 高÷低−1 均值）
    amount_days=20,
    amount_min=2e8,               # 20 日均成交额 ≥ 2 亿
    base_min_days=10,             # 横盘区间 10–40 日
    base_max_days=40,
    base_range_max=0.20,          # 区间振幅 ≤ 20%
    base_ma_days=20,
    base_ma_floor=0.95,           # 区间内收盘不低于 20 日线的 95%
    vol_avg_days=50,
    breakout_vol_mult=1.5,        # 突破日量 ≥ 50 日均量 1.5 倍
    rank_days=63,                 # 3 个月涨幅排序
    max_gap_up=0.05,              # 次日高开 > 5% 放弃
    max_loss_cap=0.08,            # 单笔亏损不超 1 个 ADR，上限 8%
    partial_day_start=3,          # 第 3–5 天盈利卖一半
    partial_day_end=5,
    partial_fraction=0.5,
    trail_adr_threshold=0.06,     # 剩余仓位：ADR ≥ 6% 用 10 日线，否则 20 日线
    trail_ma_fast=10,
    trail_ma_slow=20,
)

# ============================================================
# 策略 3：Minervini 趋势模板
# ============================================================
S3 = dict(
    name="Minervini趋势模板",
    max_positions=5,              # 最多 5 只，按 RS 取
    ma50=50, ma150=150, ma200=200,
    ma200_rising_lookback=20,     # 200 日线高于 20 日前
    low250_above=0.30,            # 高于 250 日最低 ≥ 30%
    high250_within=0.25,          # 距 250 日最高 ≤ 25%
    rs_min=70,                    # 相对强度排名 ≥ 70
    breakout_days=20,             # 收盘突破近 20 日最高收盘
    vol_avg_days=50,
    breakout_vol_mult=1.5,
    stop_loss=0.07,               # 止损 −7%
    breakeven_trigger=0.20,       # 盈利 20% 后止损上移到买价（按收盘判断）
)

# 相对强度（策略3/4 共用）：0.4×3月 + 0.2×6月 + 0.2×9月 + 0.2×12月，换算 1–99
RS_WEIGHTS = ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))

# ============================================================
# 策略 4：CAN SLIM
# ============================================================
S4 = dict(
    name="CAN SLIM",
    max_positions=5,              # 最多 5 只，按 RS 取
    q_eps_yoy_min=0.25,           # 单季扣非 EPS 同比 ≥ 25%
    q_rev_yoy_min=0.25,           # 单季营收同比 ≥ 25%，或连续 3 季加速
    rev_accel_quarters=3,
    annual_years=3,               # 近 3 年 EPS 逐年增长
    annual_cagr_min=0.25,         # 复合增速 ≥ 25%
    roe_min=0.17,                 # ROE ≥ 17%
    high52_within=0.15,           # 距 52 周高 ≤ 15%
    high52_days=250,
    breakout_days=20,             # 收盘创 20 日新高
    vol_avg_days=50,
    breakout_vol_mult=1.5,
    rs_min=80,                    # RS ≥ 80
    market_ma_days=50,            # 沪深300 在 50 日线上才开仓
    stop_loss=0.075,              # 止损 −7.5%
    take_profit=0.20,             # 止盈 +20%
    stall_days=65,                # 13 周（65 个交易日）
    stall_min_gain=0.05,          # 13 周涨幅 < 5% 卖
    eps_slowdown_quarters=2,      # EPS 增速连续两季放缓卖
)

# ============================================================
# 策略 5：神奇公式
# ============================================================
S5 = dict(
    name="神奇公式",
    top_n=20,                     # 两项排名相加取前 20 只等权
    min_total_mv=50e8,            # 总市值 ≥ 50 亿
    hold_trading_days=244,        # 持有一年（约 244 个交易日）换仓
    # 排除行业（按东财行业名称关键字匹配）
    exclude_industry_keywords=("银行", "证券", "保险", "多元金融", "非银金融", "金融",
                               "电力", "燃气", "水务", "公用事业", "供热", "热力"),
    use_ttm=True,                 # EBIT 用近四季（TTM），False 则用最近年报
    backfill=True,                # 一手超过单只额度（10万÷20=5000元）买不起时，按排名顺延补足 20 只
)

# ============================================================
# 财报字段（东方财富 F10 报表原始字段名；如接口改名在这里调整）
# ============================================================
FIN_FIELDS = dict(
    notice_date=("NOTICE_DATE", "UPDATE_DATE"),
    report_date=("REPORT_DATE",),
    revenue=("TOTAL_OPERATE_INCOME", "OPERATE_INCOME"),
    deduct_np=("DEDUCT_PARENT_NETPROFIT", "DEDUCT_NETPROFIT"),
    parent_np=("PARENT_NETPROFIT", "NETPROFIT"),
    total_profit=("TOTAL_PROFIT",),
    finance_expense=("FINANCE_EXPENSE", "FINANCE_EXPE"),
    basic_eps=("BASIC_EPS",),
    monetary_funds=("MONETARYFUNDS",),
    fixed_asset=("FIXED_ASSET",),
    current_assets=("TOTAL_CURRENT_ASSETS",),
    current_liab=("TOTAL_CURRENT_LIAB",),
    short_loan=("SHORT_LOAN",),
    long_loan=("LONG_LOAN",),
    bonds_payable=("BOND_PAYABLE", "BONDS_PAYABLE"),
    noncurrent_1y=("NONCURRENT_LIAB_1YEAR",),
    share_capital=("SHARE_CAPITAL",),
    parent_equity=("TOTAL_PARENT_EQUITY", "TOTAL_EQUITY"),
)

# ============================================================
# 运行
# ============================================================
STRATEGY_IDS = ["s1", "s2", "s3", "s4", "s5"]

# 回测：上周 5 个策略；中长线 3/4/5 再跑 6 个月
BACKTESTS = [
    dict(tag="上周", start="2026-12-07", end="2026-12-11", sids=["s1", "s2", "s3", "s4", "s5"]),
    dict(tag="近6个月", start="2026-06-12", end="2026-12-11", sids=["s3", "s4", "s5"]),
]

# 每日模拟账户从这一天开始记账（12-14 收盘第一次选股，补跑即从这天算起）
LIVE_START_DATE = "2026-12-14"
DAILY_RUN_AFTER = "15:30"         # 当天 15:30 之后才把当天算作已收盘
