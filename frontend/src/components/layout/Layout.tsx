import { useEffect, useState } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import {
  Activity, Brain, Cable, ChevronsLeft, ChevronsRight, Cog, Cpu, Database,
  FileText, FlaskConical, Github, LayoutGrid, LineChart, Menu, Moon,
  NotebookPen, Radar, Rocket, Search, Settings, Star, Sun, Swords,
  UserRound, Wallet, X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useDarkMode } from "@/hooks/useDarkMode";
import { storageGet, storageSet } from "@/lib/storage";

const APP_VERSION = "v0.2.2";
const REPO_URL = "https://github.com/simonlin1212/Vibe-Research";
const X_URL = "https://x.com/linsizhen";
const MAIL_URL = "mailto:simonlin0423@gmail.com";

const NAV = [
  { to: "/daily-review", icon: Activity, label: "每日复盘" },
  { to: "/intel", icon: Radar, label: "资讯雷达" },
  { to: "/sectors", icon: LayoutGrid, label: "板块中心" },
  { to: "/stock-data", icon: Search, label: "个股数据" },
  { to: "/debate", icon: Swords, label: "多空辩论" },
  { to: "/decision", icon: Brain, label: "AI 决策" },
  { to: "/watchlist", icon: Star, label: "自选股" },
  { to: "/portfolio", icon: Wallet, label: "我的持仓" },
  { to: "/my-reports", icon: FileText, label: "我的研报" },
  { to: "/notes", icon: NotebookPen, label: "研究记录" },
  { to: "/settings", icon: Settings, label: "接入 AI" },
];

const SECTOR_LINKS = [
  { to: "/sectors/humanoid", icon: Cog, label: "人形机器人" },
  { to: "/sectors/ai-computing", icon: Cpu, label: "AI 算力" },
  { to: "/sectors/hbm", icon: Database, label: "HBM" },
  { to: "/sectors/cpo", icon: Cable, label: "光互联" },
  { to: "/sectors/business-space", icon: Rocket, label: "商业航天" },
  { to: "/sectors/ai-pharma", icon: FlaskConical, label: "生物医药" },
];

interface SidebarContentProps {
  collapsed: boolean;
  dark: boolean;
  pathname: string;
  onToggleTheme: () => void;
  onCollapse: () => void;
  onExpand: () => void;
  onNavigate: () => void;
}

function SidebarContent({
  collapsed,
  dark,
  pathname,
  onToggleTheme,
  onCollapse,
  onExpand,
  onNavigate,
}: SidebarContentProps) {
  return (
    <>
      <div className={cn("border-b border-border/50", collapsed ? "flex justify-center p-3" : "p-4")}>
        <Link to="/daily-review" onClick={onNavigate} className={cn("flex items-center", collapsed ? "justify-center" : "gap-2")}>
          <LineChart className="h-6 w-6 shrink-0 text-primary text-glow" />
          {!collapsed && (
            <span className="text-lg font-extrabold tracking-tight">
              Vibe-<span className="text-primary">Research</span>
            </span>
          )}
        </Link>
        {!collapsed && <p className="mt-1 text-[11px] text-muted-foreground">个人 AI 投研系统 · A股 / 美股 / 港股</p>}
      </div>

      <nav className={cn("flex-1 space-y-1 overflow-y-auto", collapsed ? "p-1.5" : "p-2.5")}>
        {NAV.map(({ to, icon: Icon, label }) => {
          const active = pathname === to;
          return (
            <div key={to}>
              <Link
                to={to}
                onClick={onNavigate}
                title={collapsed ? label : undefined}
                className={cn(
                  "flex items-center rounded-lg text-sm transition-colors",
                  collapsed ? "justify-center p-2.5" : "gap-2.5 px-3 py-2.5",
                  active
                    ? "bg-primary/15 font-medium text-primary shadow-glow"
                    : "text-muted-foreground hover:bg-muted/50 hover:text-foreground",
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!collapsed && label}
              </Link>

              {to === "/sectors" && (
                <div className={cn("mt-1 space-y-0.5", !collapsed && "ml-4 border-l border-border/40 pl-1.5")}>
                  {SECTOR_LINKS.map(({ to: sectorTo, icon: SectorIcon, label: sectorLabel }) => {
                    const sectorActive = pathname === sectorTo;
                    return (
                      <Link
                        key={sectorTo}
                        to={sectorTo}
                        onClick={onNavigate}
                        title={collapsed ? sectorLabel : undefined}
                        className={cn(
                          "flex items-center rounded-lg transition-colors",
                          collapsed ? "justify-center p-2" : "gap-2 px-2.5 py-1.5 text-[13px]",
                          sectorActive
                            ? "bg-primary/10 font-medium text-primary"
                            : "text-muted-foreground/80 hover:bg-muted/40 hover:text-foreground",
                        )}
                      >
                        <SectorIcon className="h-3.5 w-3.5 shrink-0" />
                        {!collapsed && sectorLabel}
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </nav>

      <div className={cn("border-t border-border/50", collapsed ? "flex flex-col items-center gap-2 p-2" : "space-y-2 p-3")}>
        {collapsed ? (
          <>
            <button onClick={onToggleTheme} className="rounded p-1.5 text-muted-foreground transition-colors hover:text-foreground" title={dark ? "亮色" : "暗色"}>
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <a href={X_URL} target="_blank" rel="noreferrer" className="rounded p-1.5 text-muted-foreground transition-colors hover:text-foreground" title="联系作者 · X @linsizhen">
              <UserRound className="h-4 w-4" />
            </a>
            <button onClick={onExpand} className="rounded p-1.5 text-muted-foreground transition-colors hover:text-foreground" title="展开">
              <ChevronsRight className="h-4 w-4" />
            </button>
          </>
        ) : (
          <>
            <div className="flex items-center justify-between">
              <button onClick={onToggleTheme} className="flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground">
                {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                {dark ? "亮色" : "暗色"}
              </button>
              <div className="flex items-center gap-2">
                <a href={X_URL} target="_blank" rel="noreferrer" className="text-muted-foreground transition-colors hover:text-foreground" title="联系作者 · X @linsizhen">
                  <UserRound className="h-3.5 w-3.5" />
                </a>
                <a href={REPO_URL} target="_blank" rel="noreferrer" className="text-muted-foreground transition-colors hover:text-foreground" title="GitHub">
                  <Github className="h-3.5 w-3.5" />
                </a>
                <button onClick={onCollapse} className="hidden rounded p-1 text-muted-foreground transition-colors hover:text-foreground md:block" title="收起">
                  <ChevronsLeft className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <div className="flex items-center gap-1.5 text-[11px] text-primary/80">
              <span className="text-muted-foreground/60">联系作者</span>
              <a href={X_URL} target="_blank" rel="noreferrer" className="transition-colors hover:text-primary">X</a>
              <span className="text-muted-foreground/40">·</span>
              <a href={MAIL_URL} className="transition-colors hover:text-primary">Email</a>
            </div>
            <p className="text-[11px] leading-relaxed text-muted-foreground/60">
              {APP_VERSION} · 不荐股 · 不预测 · 无倾向
            </p>
          </>
        )}
      </div>
    </>
  );
}

export function Layout() {
  const { pathname } = useLocation();
  const { dark, toggle } = useDarkMode();
  const [collapsed, setCollapsed] = useState(() => storageGet("vr-sidebar") === "collapsed");
  const [mobileOpen, setMobileOpen] = useState(false);
  const sidebarCollapsed = collapsed && !mobileOpen;

  useEffect(() => {
    storageSet("vr-sidebar", collapsed ? "collapsed" : "expanded");
  }, [collapsed]);

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  const closeMobileNav = () => setMobileOpen(false);

  return (
    <div className="min-h-[100dvh]">
      <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-border/50 bg-background/90 px-3 backdrop-blur md:hidden">
        <Link to="/daily-review" className="flex items-center gap-2">
          <LineChart className="h-5 w-5 text-primary text-glow" />
          <span className="font-bold tracking-tight">Vibe-<span className="text-primary">Research</span></span>
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen((open) => !open)}
          className="rounded-lg border border-border/60 p-2 text-muted-foreground transition-colors hover:text-foreground"
          aria-label={mobileOpen ? "关闭导航" : "打开导航"}
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      <div className="flex min-h-[calc(100dvh-3.5rem)] md:h-screen md:min-h-0">
        {mobileOpen && (
          <button
            type="button"
            aria-label="关闭导航遮罩"
            onClick={closeMobileNav}
            className="fixed inset-0 z-30 bg-black/60 md:hidden"
          />
        )}

        <aside
          className={cn(
            "glass fixed inset-y-2 left-2 z-40 flex w-72 flex-col rounded-2xl shadow-2xl transition-transform duration-200",
            mobileOpen ? "translate-x-0" : "-translate-x-[calc(100%+0.5rem)]",
            "md:static md:m-2 md:shrink-0 md:translate-x-0 md:shadow-none",
            sidebarCollapsed ? "md:w-14" : "md:w-60",
          )}
        >
          <SidebarContent
            collapsed={sidebarCollapsed}
            dark={dark}
            pathname={pathname}
            onToggleTheme={toggle}
            onCollapse={() => setCollapsed(true)}
            onExpand={() => setCollapsed(false)}
            onNavigate={closeMobileNav}
          />
        </aside>

        <main className="min-w-0 flex-1 overflow-auto">
          <div className="mx-auto max-w-6xl px-3 py-4 sm:px-6 sm:py-6">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
