# Vibe-Research 跨设备云端访问设计

## 目标

提供一个固定 HTTPS 地址。电脑关机时，手机和任意电脑仍可打开并使用 Vibe-Research；默认实际成本为 0 元，不接入会收费、会自动扣费或要求付费验证的服务。

## 成功标准

- 手机与电脑访问同一个公网 URL，前端页面和 `/api/health` 均可用。
- 公网服务不依赖本机、局域网、Tailscale 或端口映射。
- 持仓、已清仓记录、我的研报、决策历史、自选股和研究记录跨设备保留。
- 公网 API 必须由 `VR_API_KEY` 保护；LLM API Key 仍只保留在各设备浏览器中。
- 窄屏下页面可导航、表格可横向查看，核心操作不被固定侧栏挤压。

## 约束与取舍

- Render Free 提供单一公网 Web 服务，但 15 分钟无请求后会休眠；下一次访问可能需要约 1 分钟唤醒。该限制接受，不用保活服务规避。
- Neon Free 用作持久化 PostgreSQL，不需要信用卡；其 0.5 GB 项目存储是个人使用上限。单个研报保留现有 25 MB 限制。
- Koyeb、Oracle Cloud 等需要绑定支付方式、预授权或存在后续计费风险的路径不采用。
- 云端 Linux 容器不能直接读取本机同花顺目录。云端保留最近一次同步的持仓；手工录入始终可用。本机同步在后续可作为显式、只读的上传桥接，不阻塞云端访问。
- 主题、侧栏收起状态和 LLM 配置继续按设备保存在浏览器；这些是设备偏好或敏感凭据，不同步到云端。

## 架构

```text
手机 / 电脑浏览器
        │ HTTPS
        ▼
Render Free Web Service
  ├─ FastAPI `/api/*`
  └─ React 静态文件与 SPA 回退
        │ TLS PostgreSQL
        ▼
Neon Free PostgreSQL
```

Render 使用一个 Docker 服务。构建阶段用 Node 编译 `frontend`，运行阶段用 Python 安装 `backend` 依赖并由 FastAPI 同源提供 React 静态文件。因此前端继续调用相对路径 `/api`，不新增 CORS、跨域 Cookie 或两个 URL 的配置问题。

当 `DATABASE_URL` 未设置时，项目保持现有本地文件存储行为。当它被设置时，后端切换为 PostgreSQL 存储，且不把云端数据写入容器本地磁盘。

## 持久化模型

后端新增一个小型存储边界，负责连接、建表和序列化；业务模块不直接依赖 PostgreSQL。

| 数据 | 表 / 形态 | 现有消费者 |
| --- | --- | --- |
| 持仓、已清仓、刷新时间、同步元数据 | `vr_documents` 的 JSON 文档 | `portfolio.py`、同步状态接口 |
| 自选股、研究记录 | `vr_documents` 的 JSON 文档 | `/api/user-data/*`、React 数据模块 |
| 研报元数据与二进制内容 | `vr_reports` | `myreports.py` |
| 决策历史和运行快照 | `vr_decisions` | `DecisionEngine`、决策历史接口 |

`vr_documents` 以文档键为主键，JSON 内容为值；`vr_reports` 存放文件元数据与 `bytea` 内容；`vr_decisions` 按创建时间和股票代码检索。所有表在云端存储第一次使用时以幂等 DDL 创建。

## API 和安全行为

- 现有 `/api/portfolio`、`/api/myreports`、`/api/decision/*` 保持响应契约不变。
- 新增 `GET` / `PUT /api/user-data/{kind}`，其中 `kind` 仅允许 `watchlist` 或 `notes`。请求和保存值均经结构校验，避免任意键写入。
- 公网 Render 配置 `VR_API_KEY`。所有除 `/api/health` 外的 API 都需要 `Authorization: Bearer <key>`。
- 前端访问密钥继续由设置页写进浏览器本地存储，用户在每台设备输入一次。服务端不保存该密钥和用户的 LLM 密钥。

## 移动端行为

- `md` 及以上保持现有侧栏。
- `md` 以下显示顶部品牌栏和菜单按钮；菜单以覆盖式抽屉呈现，选页后自动关闭。
- 主内容在手机上使用 `px-3 py-4`，桌面恢复当前较宽间距。
- 数据表保留既有横向滚动容器，防止列被压缩到不可读。

## 部署与运维文件

- 根目录 `Dockerfile`：Node 多阶段构建 React，再复制产物到 Python 镜像。
- 根目录 `.dockerignore`：排除 `.git`、`node_modules`、本地数据、缓存和测试产物。
- 根目录 `render.yaml`：`runtime: docker`、`plan: free`、健康检查 `/api/health`，并声明 `DATABASE_URL` 和 `VR_API_KEY` 为控制台秘密变量。
- 后端将以 `uvicorn app:app --host 0.0.0.0 --port $PORT` 启动，静态文件挂载在 API 路由之后以避免覆盖 `/api/*`。
- 本地迁移命令将把现有 `~/.vibe-research` 数据导入 Neon；它只在用户明确运行时写入云数据库。

## 测试与验证

- 先修复当前 Windows 测试夹具：使用 `sys.executable` 代替不存在的 `python3`。
- 每个新存储行为先写离线失败测试，再实现最小逻辑。
- 后端离线测试覆盖：云端文档读写、研报内容往返、决策历史筛选、`user-data` 白名单和 API 鉴权。
- 前端使用 TypeScript 构建检查；修复当前阻断构建的 `Brain` 导入、未使用导入和决策卡组件属性定义。
- Docker 本地构建后，以容器端口检查 `/api/health` 和 SPA 回退。
- 部署后从公网 URL 验证桌面与 390 px 手机视口；验证持仓/自选股/研究记录在两个设备会话之间可读取。

## 非目标

- 不创建原生 Android 或 iOS 应用。
- 不付费购买常驻实例、域名、保活服务或第三方数据库。
- 不在云端模拟、控制或登录同花顺客户端。
- 不把用户的 LLM API Key、浏览器偏好或本机文件静默上传到云端。
