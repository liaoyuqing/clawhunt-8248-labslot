# LabSlot 需求变更题包（pid 8248）

一道可复评、可复现的全栈 Coding 复杂题：在既有 LabSlot 高校公共仪器预约系统上叠加四项需求变更（C1 课题组授权与预充值账户、C2 跨日及仪器+必需转子成套预约与数据库兜底冲突、C3 取消后的候补限时递补、C4 分段半小时计费与价目版本），同时保持旧功能。

- 语言与形态：Python 3.12 + FastAPI + PostgreSQL 16 后端，TypeScript + React 18 + Vite 前端，B/S Web。
- 应用领域：高校公共仪器共享预约管理。所有用户、课题组、仪器、转子与交易均为合成数据。
- 任务说明：[TASK.md](TASK.md)（公开契约真源）。
- 许可：代码与测试 MIT（[LICENSE](LICENSE)），题面/文档/合成数据 CC BY 4.0（[LICENSE-DOCS](LICENSE-DOCS)）；来源见 [PROVENANCE.md](PROVENANCE.md)，第三方依赖见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 1. 目录结构

| 路径 | 内容 |
| --- | --- |
| `TASK.md` | 完整任务说明与公开契约（旧功能、C1–C4、API、前端 testid、非目标） |
| `starter/backend/` | 旧系统可运行工程：FastAPI、SQL 迁移、幂等种子、11 项旧功能测试 |
| `starter/frontend/` | 旧版 React/TypeScript 前端（登录、仪器筛选、预约、取消） |
| `reference/solution.patch` | 参考解补丁（相对 `starter/` 根目录，含后端与前端） |
| `alternate/solution.patch` | 方法不同的合法实现补丁：每资源事务级咨询锁 + 显式重叠检查（无 GiST 排他约束）、边界列表计费；副语言同参考解 |
| `mutants/m1`–`m6` | 六个缺陷变体补丁，均由参考解派生、各自只含一类缺陷 |
| `verifier/` | 独立设计并复核的黑盒验收：pytest+httpx API 测试、Playwright UI 测试、证据检查器 |
| `scripts/` | 变体运行器 `run_variant.py`、AC4 区分度矩阵 `ac4_runner.py`、容器入口 `container_start.py` |
| `docs/evidence/` | 真实运行日志、JUnit XML、构建与 compose 记录、截图、AC 证据摘要 |
| `docs/licenses/` | 第三方许可证原文与 CC BY 4.0 法律文本 |
| `Dockerfile`、`Dockerfile.verify`、`docker-compose.yml` | 参考实现与 verifier 的容器化运行 |

补丁应用方式：在 `starter/` 目录内执行 `git apply --whitespace=nowarn ../reference/solution.patch`（也可复制 starter 后再应用）。

## 2. 依赖与运行环境

| 组件 | 版本 | 用途 |
| --- | --- | --- |
| Python | 3.12（证据跑在 3.12.14） | 后端、验收与工具 |
| PostgreSQL | 16（证据跑在 16.16） | 数据库；必须启用 `btree_gist` 扩展（参考解迁移会创建） |
| Node.js / npm | 22 / 11（证据跑在 22.22.2） | 仅构建前端 |
| Docker / Compose | Docker 29 + Compose v5（可省略） | 一键启动与 verifier 镜像 |
| Playwright | 1.49.1 + Chromium | 仅 UI 验收；`python -m playwright install chromium`（容器镜像会 `--with-deps`） |

Python 依赖锁定在 `starter/backend/requirements.txt`（fastapi 0.115.6、uvicorn 0.34.0、psycopg[binary] 3.2.3、psycopg-pool 3.2.3、pydantic 2.10.4）；开发/验收依赖见 `requirements-dev.txt` 与 `verifier/requirements.txt`。Node 依赖锁定在 `package-lock.json`（react 18.3.1、react-router-dom 6.30.6、vite 5.4.21、typescript 5.9.3）。

## 3. 快速开始（Docker）

```text
docker compose up --build -d
docker compose ps
```

`db` 健康后 `api` 启动：容器入口执行 `python -m app.bootstrap --seed`（迁移 + 幂等种子）后以 8000 端口提供 API 与构建好的前端 SPA（SPA fallback 支持直接刷新深层路由）。浏览器访问 `http://host.docker.internal:8000`（Windows/macOS Docker Desktop；其他环境将主机名换为 Docker 宿主可达名称）。

```text
docker compose --profile verify run --rm verifier
```

该命令在 `verifier` 镜像内运行全部 51 项验收测试（46 项 API 含 3 项并发 + 5 项 UI），把截图写到 `docs/evidence/ac3/ui/`。默认 `WAITLIST_OFFER_TTL_SECONDS=20`（候补邀约 TTL）；TTL 太长会使倒计时/过期用例等待过久，太短（如 5 秒）会让 UI 倒计时用例跳过。

停止并清理数据卷：`docker compose down -v`。

## 4. 使用参考实现或任一变体

```text
# 在 starter 的副本上应用参考解（或 alternate / mutants 补丁）
cp -r starter work-app
cd work-app
git apply --whitespace=nowarn ../reference/solution.patch

# 前端（Node 22）
cd frontend && npm ci --no-audit --no-fund && npm run build && cd ..

# 数据库：新建空库 labslot，并准备可用连接串（见下一节环境变量）
cd backend
python -m app.bootstrap --seed
python -m uvicorn app.main:app --port 8000
```

旧系统基线（未打补丁）同样可运行；前端构建后由后端在 `/` 托管。数据库连接用环境变量 `DATABASE_URL` 指定（示例格式 `postgresql://labslot:demo@db:5432/labslot`，其中主机名按环境替换）。服务端其它环境变量：`WAITLIST_OFFER_TTL_SECONDS`（默认 900，必须为正整数）、`LABSLOT_SESSION_TTL_HOURS`（默认 168）、`LABSLOT_STATIC_DIR`（前端构建产物目录，默认 `../frontend/dist`）。原生启动时绑定地址可用 `uvicorn --host` 指定。

### 演示数据

| 账号 | 角色 | 所属课题组/身份 | 余额（分） |
| --- | --- | --- | --- |
| admin | 管理员 | 无课题组 | 10,000,000（个人） |
| prof.lin | 用户 | 光学成像课题组 负责人 | 2,000,000（个人）；团队 500,000 |
| chen.yu、wang.fang | 用户 | 光学成像课题组 成员 | 各 2,000,000（个人） |
| prof.zhao | 用户 | 材料表征课题组 负责人 | 2,000,000（个人）；团队 500,000 |
| li.na | 用户 | 材料表征课题组 成员 | 2,000,000（个人） |
| prof.qian | 用户 | 低温物理课题组 负责人 | 2,000,000（个人）；团队 100 |
| sun.li | 用户 | 低温物理课题组 成员 | 2,000,000（个人） |
| lin.xue | 用户 | 无课题组 | 2,000,000（个人） |

所有演示账号的登录密码均为 `labslot-demo`。仪器：`MIC-01`（显微成像，4000 分/小时）、`SPEC-01`（光谱分析，2400）、`CENT-01`（样品制备，3000，必需转子 `ROT-8A`）、`CENT-02`（样品制备，2000，必需转子 `ROT-8A`）、`BAL-01`（称量计量，600）。

## 5. 旧功能自测（starter 自带）

```text
cd starter/backend
python -m pytest
```

期望 `11 passed`。它覆盖健康检查、登录/登出、仪器筛选、整小时个人预约与扣款、冲突、取消退款、越权不可见、管理员保养与可用性、余额不足、非法请求；不覆盖被 C1–C4 改变的行为（例如已取消的“仅同日”限制、跨段计费细节）。

## 6. 验收（verifier）

服务在运行后，任选其一：

```text
# 已通过 docker compose up 启动 api 时
docker compose --profile verify run --rm verifier

# 或本机原生运行（把主机名换成服务可达地址；verifier 默认使用 host.docker.internal:8000）
export LABSLOT_BASE_URL=http://host.docker.internal:8000
export LABSLOT_OFFER_TTL_SECONDS=20
python -m pytest verifier/tests --ignore=verifier/tests/test_ui.py -v
LABSLOT_UI=1 python -m pytest verifier/tests/test_ui.py -v
```

环境变量：`LABSLOT_BASE_URL`（被测服务根地址）、`LABSLOT_OFFER_TTL_SECONDS`（应与服务端 `WAITLIST_OFFER_TTL_SECONDS` 一致；UI 与 live 过期用例建议 20）、`LABSLOT_UI=1`（启用浏览器用例）、`LABSLOT_EVIDENCE_DIR`（截图目录，默认 `docs/evidence/ac3/ui`）。参考实现上的预期结果：API 46 passed（含 `test_concurrency.py` 的 32 路并发 3 项）与 UI 5 passed，0 failed，0 skipped。

验收证据检查器（静态核对真实跑出的证据，不生成证据）：

```text
python verifier/checks/ac1_packet.py      # AC1 PASS：题包完整性 + 补丁可应用 + verifier 独立性扫描
python verifier/checks/ac3_assurance.py   # AC3 PASS：证据摘要/日志/截图/独立复核签字
python verifier/checks/ac5_provenance.py  # AC5 PASS：来源与许可文件互指
```

AC4 区分度矩阵（需要 PostgreSQL 管理连接；会创建并在结束时删除临时数据库）：

```text
export LABSLOT_ADMIN_DSN=postgresql://labslot:demo@db:5432/postgres
python scripts/ac4_runner.py --offer-ttl 5
# 或只跑单个变体：python scripts/run_variant.py --variant reference --offer-ttl 5
```

`ac4_runner.py` 对 `reference`、`alternate` 与 `mutants/*.patch` 逐个在 starter 的临时副本上应用补丁、创建临时数据库、启动服务并运行同一套黑盒 API 测试；结果与 JUnit XML 落盘在 `docs/evidence/ac4/`。`run_variant.py` 也可用 `--frontend-dir <dir>`（该目录下应有构建好的 `dist/`，例如把 starter 应用补丁后执行 `npm ci && npm run build` 的工程目录）让 UI 测试运行在指定构建产物上。

## 7. 需求与实现概览

- 身份与会话：登录写 HttpOnly 会话 Cookie；所有接口的身份只来自会话，忽略请求体中的角色/团队/余额字段。
- C1：`team_accounts` 预充值余额；负责人维护本组授权（`authorized_from <= 预约开始 < authorized_until`，撤销立即生效）与充值；成员只在授权覆盖预约开始时刻时可用团队账户；旧个人预约不受影响。
- C2：预约资源为仪器 + 必需转子；`resource_occupancy` 以 `(resource_kind, resource_id, tstzrange)` 上的 GiST 排他约束兜底所有重叠（预约、保养、候补保留占用），同一事务内整套写入；迁移把旧有效预约/保养回填为占用。
- C3：取消预约后在候补中按 `(created_at, id)` 选首个合格条目发限时邀约并保留占用；过期/接受/取消只落一个终态；过期在候补接口与取消路径惰性清理并递补下一条；全局咨询锁串行化候补状态迁移。
- C4：按 UTC 自然日切段、每段半小时向上取整；价目版本在创建时选定并永久保存于预约；改价不影响历史账单；取消按保存总价只冲正本单一次；迁移把旧小时价转成版本 1（`(hourly+1)//2` 分/半小时）。
- 前端：六个路由 `/login`、`/instruments`、`/instruments/:id`、`/bookings`、`/team`、`/waitlist`，数据测试属性与可访问性/响应式契约见 TASK 第 4 节。

## 8. 证据索引

| 路径 | 内容 |
| --- | --- |
| `docs/evidence/ac1/` | manifest（关键文件 sha256）、AC1 检查输出 |
| `docs/evidence/ac2/` | 环境冷启动/清卷双跑、旧库升级、依赖锁与构建记录 |
| `docs/evidence/ac3/` | API/并发/UI 原始日志、summary.json、UI 截图、独立设计与复核记录位置 |
| `docs/evidence/ac4/` | 8 个变体运行的 JUnit、pytest 日志、服务日志与 ac4_summary |
| `docs/evidence/ac5/` | 来源与许可检查输出 |
| `docs/evidence/checks/` | 三项静态检查器的输出 |

## 9. 已知边界

- 计费日界线固定为 UTC 00:00；这是为确定性复现而写入 TASK 的明确契约，不处理夏令时。
- 候补过期为惰性清理（候补读取/操作与预约取消时触发），没有后台定时器；页面倒计时以 `offer_expires_at` 为准。
- 一个用户只属于一个课题组；负责人天然具备本组团队账户资格；授权只约束团队账户预约。
- 演示认证是会话 Cookie（无 CSRF 令牌/OAuth/支付网关），仅用于本地与评测环境。
- UI 验收只在 headless Chromium 的两个视口（1280×800、390×844）运行，不代表所有浏览器/读屏器。
- 难度以客户复评为准；区分度证据只说明六个指定缺陷被拒绝、一个不同方法的合法实现通过，不保证总体通过率。
