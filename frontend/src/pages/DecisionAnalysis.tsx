import { useEffect, useState, useCallback } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { GlassCard } from "@/components/ui/GlassCard";
import { api } from "@/lib/api";
import { Activity, AlertTriangle, Brain, ChevronDown, ChevronRight, Database, RefreshCw, Shield, TrendingUp, Wallet, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

interface DecisionData {
  code: string; name: string; action: string; score: number;
  strategy_version: string; is_owned: boolean;
  factors: FactorData[]; risks: string[];
  invalidation_conditions: string[]; missing_data: string[];
  hard_exclusions: string[]; data_timestamp: string;
  portfolio_synced_at: string;
}

interface FactorData {
  factor_name: string; score: number; max_score: number; status: string;
  evidence: { factor: string; status: string; value: string; source: string }[];
  detail: string; missing_data: string[];
}

function ActionBadge({ action }: { action: string }) {
  const colors: Record<string, string> = {
    BUY_CANDIDATE: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
    HOLD: "bg-blue-500/20 text-blue-400 border-blue-500/30",
    REDUCE: "bg-amber-500/20 text-amber-400 border-amber-500/30",
    SELL: "bg-red-500/20 text-red-400 border-red-500/30",
    AVOID: "bg-zinc-500/20 text-zinc-400 border-zinc-500/30",
    NO_DECISION: "bg-purple-500/20 text-purple-400 border-purple-500/30",
  };
  const labels: Record<string, string> = {
    BUY_CANDIDATE: "买入候选", HOLD: "持有", REDUCE: "减仓关注",
    SELL: "考虑卖出", AVOID: "暂时回避", NO_DECISION: "无法判断",
  };
  return (
    <span className={cn("rounded-md border px-2.5 py-0.5 text-xs font-semibold", colors[action] || "bg-zinc-500/20 text-zinc-400")}>
      {labels[action] || action}
    </span>
  );
}

function FactorBadge({ status }: { status: string }) {
  const colors: Record<string, string> = {
    PASS: "text-emerald-400 bg-emerald-500/10",
    FAIL: "text-red-400 bg-red-500/10",
    WARN: "text-amber-400 bg-amber-500/10",
    SKIP: "text-zinc-400 bg-zinc-500/10",
  };
  return <span className={cn("rounded px-1.5 py-0.5 text-[11px] font-medium", colors[status] || "text-zinc-400 bg-zinc-500/10")}>{status}</span>;
}

function ScoreGauge({ score, max = 100 }: { score: number; max?: number }) {
  const pct = Math.min(100, Math.max(0, (score / max) * 100));
  const color = pct >= 75 ? "bg-emerald-500" : pct >= 60 ? "bg-blue-500" : pct >= 40 ? "bg-amber-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-20 overflow-hidden rounded-full bg-zinc-700">
        <div className={cn("h-full rounded-full transition-all", color)} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-sm font-bold tabular-nums">{score}</span>
    </div>
  );
}

function FactorCard({ factor }: { factor: FactorData }) {
  const [open, setOpen] = useState(false);
  return (
    <GlassCard className="text-sm">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between">
        <div className="flex items-center gap-2">
          <FactorBadge status={factor.status} />
          <span className="font-medium">{factor.factor_name}</span>
          <span className="text-xs text-muted-foreground">{factor.score}/{factor.max_score}分</span>
        </div>
        {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
      </button>
      {open && (
        <div className="mt-3 space-y-1.5 border-t border-border/40 pt-3">
          {factor.evidence.map((ev, i) => (
            <div key={i} className="flex items-start gap-2 text-xs">
              <FactorBadge status={ev.status} />
              <span className="flex-1 text-muted-foreground">{ev.value}</span>
              <span className="shrink-0 text-[10px] text-muted-foreground/50">{ev.source}</span>
            </div>
          ))}
          {factor.missing_data.length > 0 && (
            <div className="mt-2 text-xs text-amber-400/80">缺失数据: {factor.missing_data.join("、")}</div>
          )}
        </div>
      )}
    </GlassCard>
  );
}

function DecisionCard({ decision }: { decision: DecisionData }) {
  const [expanded, setExpanded] = useState(false);
  const borderColor = decision.action === "SELL" ? "border-l-red-500" :
    decision.action === "BUY_CANDIDATE" ? "border-l-emerald-500" :
    decision.action === "HOLD" ? "border-l-blue-500" :
    decision.action === "REDUCE" ? "border-l-amber-500" : "border-l-zinc-500";
  return (
    <GlassCard className={cn("border-l-4", borderColor)}>
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div>
            <span className="text-lg font-bold">{decision.name}</span>
            <span className="ml-2 text-xs text-muted-foreground">{decision.code}</span>
          </div>
          <ActionBadge action={decision.action} />
          <span className="text-xs text-muted-foreground/60">v{decision.strategy_version}</span>
        </div>
        <div className="flex items-center gap-3">
          <ScoreGauge score={decision.score} />
          <button onClick={() => setExpanded(!expanded)} className="text-xs text-muted-foreground hover:text-foreground">
            {expanded ? "收起" : "明细"}
          </button>
        </div>
      </div>
      {decision.hard_exclusions.length > 0 && (
        <div className="mt-2 flex items-center gap-1.5 text-xs text-red-400/80">
          <Shield className="h-3.5 w-3.5" />{decision.hard_exclusions.join("；")}
        </div>
      )}
      {decision.risks.length > 0 && (
        <div className="mt-1 flex items-start gap-1.5 text-xs text-amber-400/80">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
          <span>{decision.risks.slice(0, 3).join("；")}</span>
        </div>
      )}
      {expanded && (
        <div className="mt-4 space-y-3">
          <div className="grid gap-2">
            {decision.factors.map((f, i) => <FactorCard key={i} factor={f} />)}
          </div>
          {decision.invalidation_conditions.length > 0 && (
            <div>
              <p className="mb-1.5 text-xs font-medium text-muted-foreground">失效条件</p>
              <ul className="space-y-0.5">
                {decision.invalidation_conditions.map((c, i) => (
                  <li key={i} className="text-xs text-muted-foreground/70">• {c}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex gap-4 text-[11px] text-muted-foreground/50">
            {decision.data_timestamp && <span>数据时间: {decision.data_timestamp}</span>}
            {decision.portfolio_synced_at && <span>同步时间: {decision.portfolio_synced_at}</span>}
          </div>
        </div>
      )}
    </GlassCard>
  );
}

type Section = "owned" | "buy" | "reduce" | "sell" | "nodecision";

export function DecisionAnalysis() {
  const [decisions, setDecisions] = useState<DecisionData[]>([]);
  const [loading, setLoading] = useState(false);
  const [syncStatus, setSyncStatus] = useState<any>(null);
  const [strategy, setStrategy] = useState<any>(null);
  const [activeSection, setActiveSection] = useState<Section>("owned");
  const [error, setError] = useState("");

  useEffect(() => {
    load();
    api.decisionStrategy().then(setStrategy).catch(() => {});
    api.portfolioSyncStatus().then(setSyncStatus).catch(() => {});
  }, []);

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.decisionAnalyzePortfolio();
      setDecisions(result.decisions || []);
    } catch (e: any) {
      setError(e.message || "加载失败");
    }
    setLoading(false);
  };

  const handleSync = async () => {
    try {
      const r = await api.portfolioSync();
      setSyncStatus({ last_sync_time: r.synced_at, entry_count: r.entry_count, stale: false });
      if (r.success) load();
    } catch (e: any) {
      setError(e.message || "同步失败");
    }
  };

  const sections: { key: Section; title: string; icon: any; filter: (d: DecisionData) => boolean }[] = [
    { key: "owned", title: "我的持仓建议", icon: Wallet, filter: (d) => d.is_owned && d.action === "HOLD" },
    { key: "buy", title: "今日买入候选", icon: TrendingUp, filter: (d) => !d.is_owned && d.action === "BUY_CANDIDATE" },
    { key: "reduce", title: "需要减仓或卖出", icon: Activity, filter: (d) => d.is_owned && (d.action === "REDUCE" || d.action === "SELL") },
    { key: "sell", title: "硬性卖出触发", icon: XCircle, filter: (d) => d.is_owned && d.action === "SELL" },
    { key: "nodecision", title: "无法判断", icon: AlertTriangle, filter: (d) => d.action === "NO_DECISION" },
  ];

  const current = decisions.filter(sections.find(s => s.key === activeSection)?.filter ?? (() => true));

  return (
    <div className="space-y-6">
      <PageHeader icon={Brain} title="AI 决策" subtitle="基于规则引擎的确定性投研分析（实验性策略 baseline_v0_1）" />

      <div className="flex flex-wrap items-center gap-3">
        <button onClick={handleSync} className="flex items-center gap-1.5 rounded-lg bg-primary/10 px-3 py-1.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20">
          <RefreshCw className="h-3.5 w-3.5" />
          立即同步持仓
        </button>
        <button onClick={load} disabled={loading} className="flex items-center gap-1.5 rounded-lg bg-zinc-800 px-3 py-1.5 text-xs transition-colors hover:bg-zinc-700">
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          刷新分析
        </button>
        {syncStatus && (
          <span className="text-xs text-muted-foreground/60">
            上次同步: {syncStatus.last_sync_time || "从未"} · {syncStatus.entry_count || 0}条
            {syncStatus.stale && <span className="text-amber-400"> (过期)</span>}
          </span>
        )}
        {strategy && (
          <span className="text-xs text-muted-foreground/50">
            策略: {strategy.version} {strategy.experimental && "(实验性)"}
          </span>
        )}
      </div>

      {error && (
        <GlassCard className="border-red-500/30 bg-red-500/5 text-sm text-red-400">
          {error}
        </GlassCard>
      )}

      <div className="flex flex-wrap gap-1">
        {sections.map(s => {
          const count = decisions.filter(s.filter).length;
          return (
            <button key={s.key} onClick={() => setActiveSection(s.key)}
              className={cn("flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs transition-colors",
                activeSection === s.key ? "bg-primary/20 text-primary font-medium" : "bg-zinc-800/50 text-muted-foreground hover:bg-zinc-800"
              )}>
              <s.icon className="h-3.5 w-3.5" />
              {s.title}
              {count > 0 && <span className="ml-0.5 rounded-full bg-primary/20 px-1.5 text-[10px]">{count}</span>}
            </button>
          );
        })}
      </div>

      <div className="space-y-4">
        {loading && <p className="text-sm text-muted-foreground/60">分析中...</p>}
        {!loading && current.length === 0 && (
          <GlassCard className="py-8 text-center text-sm text-muted-foreground/50">
            当前板块暂无数据
          </GlassCard>
        )}
        {current.map((d, i) => <DecisionCard key={`${d.code}-${i}`} decision={d} />)}
      </div>
    </div>
  );
}
