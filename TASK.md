# LabSlot 需求变更题：课题组授权、成套预约、候补递补与分段计费

> 题型：真实开发场景中的需求变更（在既有全栈项目上叠加四项新契约，同时保持旧功能）。
> 语言与形态：Python 3.12 + FastAPI + PostgreSQL 16 后端，TypeScript + React + Vite 前端，B/S Web 应用。
> 应用领域：高校公共仪器共享预约管理。所有数据均为合成数据。

## 1. 你的任务

`starter/` 是一个可以运行的 LabSlot 旧系统：个人用户可以在同一天内预约一台仪器，按当前小时单价向上取整计费，取消时全额退款；管理员可以登记仪器保养窗口；前端可以登录、按类别和价格筛选仪器、创建预约、查看和取消自己的预约。

产品方在同一套代码与同一数据库上追加四项需求变更（C1–C4）。请在 `starter/` 上实现它们，并保持既有个人预约、取消、管理员保养、仪器筛选和旧接口行为不变。参考解在 `reference/solution.patch`，验收由 `verifier/` 黑盒执行，另有一份方法不同的合法实现 `alternate/solution.patch`。

## 2. 旧系统契约（starter 已实现，必须保留）

所有时间均为 ISO 8601 UTC（如 `2031-01-05T08:00:00Z`），数据库列用 `timestamptz`。区间一律半开 `[start_at, end_at)` 且 `end_at > start_at`。

- 登录：`POST /api/auth/login`，请求 `{username,password}`，成功后设置 HttpOnly 会话 Cookie `labslot_session`，返回 200 与 `{user: {...}}`；失败 401。`POST /api/auth/logout` 清会话；`GET /api/me` 返回当前用户（未登录 401）。仪器列表/详情允许匿名读取。
- 身份只来自会话 Cookie。请求体里的 `user_id`、`role`、`team_id`、`balance_cents`、`price_cents`、`authorized_until` 等多余字段一律忽略。
- 用户：`{id, username, display_name, role, team_id, team_role}`；`team_id` 为所属课题组 id 或 null，`team_role` 为 `leader`/`member`/null。登录响应里的 `user` 与 `GET /api/me` 都返回这些字段。`personal_balance_cents` 为个人预充值余额（分）。
- 仪器：`GET /api/instruments` 支持 `category`、`min_price_cents`、`max_price_cents`、`available_from`+`available_to`（两者同时给才生效）。`min/max_price_cents` 比较仪器当前有效小时价；`available_from/available_to` 只返回该窗口内完全空闲的仪器。返回数组按 `id` 升序。`GET /api/instruments/{id}` 返回详情；不存在 404。
- 旧版预约：`POST /api/bookings`，`{instrument_id, start_at, end_at}`。旧规则：开始与结束必须在同一 UTC 自然日（否则 422 `same_day_only`）；同一仪器与有效预约或保养窗口重叠（半开区间有交集）返回 409 `resource_conflict`。价格 = `ceil(秒数 / 3600) * 当前小时单价`（分）。创建时从个人余额扣款；余额不足 402 `insufficient_funds` 且不落预约。成功 201 返回预约，含 `id`、`status` 为 `active`、`price_cents`。
- `GET /api/bookings` 返回自己的预约（`created_at` 降序、同刻 `id` 降序）；`GET /api/bookings/{id}` 仅本人或管理员可见（他人 404）；`POST /api/bookings/{id}/cancel` 仅本人（或管理员）对 `active` 预约，状态改为 `cancelled`、释放占用、按 `price_cents` 全额退款，返回含 `status`、`refunded_cents`；重复取消 409 `not_active`；他人的预约按 404 处理。所有预约对象（列表、详情、创建、取消、候补接受生成）统一包含 `refunded_cents`：未取消或未退款为 0，取消后为实际退款金额。
- 管理员保养：`POST /api/admin/maintenance`，`{instrument_id, start_at, end_at, reason?}`，仅 `role=admin` 可用（非管理员 403）；与任何有效预约或保养窗口重叠 409 `resource_conflict`；设备不存在 404。
- 健康检查：`GET /api/health` 返回 `{status:"ok", database:"ok"}`。
- 错误格式统一为 `{"detail":{"code":"...","message":"..."}}`（FastAPI 参数校验失败的 422 可保留默认格式）。
- 演示数据（`python -m app.bootstrap --seed`，幂等）：管理员 `admin`；课题组 1「光学成像课题组」负责人 `prof.lin`、成员 `chen.yu`、`wang.fang`；课题组 2「材料表征课题组」负责人 `prof.zhao`、成员 `li.na`；课题组 3「低温物理课题组」负责人 `prof.qian`、成员 `sun.li`；无课题组学生 `lin.xue`。所有演示账号的登录密码均为 `labslot-demo`。用户个人余额均为 2000000 分。演示仪器：`MIC-01`（显微成像，4000 分/小时）、`SPEC-01`（光谱分析，2400 分/小时）、`CENT-01`（样品制备，3000 分/小时）、`CENT-02`（样品制备，2000 分/小时）、`BAL-01`（称量计量，600 分/小时）。课题组 1、2 的账户余额各 500000 分，课题组 3 为 100 分。

旧功能回归测试在 `starter/backend/tests/test_legacy.py`，它们是 starter 的一部分，不是验收 verifier。

## 3. 四项变更需求

### C1 课题组负责人授权与预充值账户

- `GET /api/team/members`：已登录且属于课题组时返回本组成员数组 `[{id, username, display_name, role_in_team}]`（按 `id` 升序）；未登录 401；无课题组 403 `no_team`。
- 课题组有预充值账户 `team_accounts(team_id, balance_cents)`；`GET /api/team/account` 返回本课题组 `{team_id, balance_cents}`（无课题组 403 `no_team`）。只有课题组负责人（`team_members.role_in_team='leader'`）可以：
  - `POST /api/team/authorizations`，`{member_id, authorized_from, authorized_until}`：为本**课题组**成员新增一条授权，`authorized_from < authorized_until` 否则 422；目标不是本组成员或操作者不是负责人 → 403 `not_team_leader` / `not_team_member`。返回 201 授权对象 `{id, team_id, user_id, authorized_from, authorized_until, revoked_at}`。可以为负责人自己授权（不必要，负责人天然合格）。
  - `GET /api/team/authorizations`：负责人看本组全部未撤销授权；普通成员只看自己的未撤销授权。
  - `DELETE /api/team/authorizations/{id}`：撤销（写入 `revoked_at`）；只能撤销本组的授权，否则 404。
  - `POST /api/team/account/topup`，`{amount_cents}`（正整数，否则 422）：给本组账户充值，返回 `{team_id, balance_cents}`。
- 授权判定只看**预约开始时刻**：一条授权有效当且仅当 `revoked_at IS NULL` 且 `authorized_from <= 预约.start_at < authorized_until`。负责人在本组账户上预约不需要授权记录；普通成员在本组账户上预约必须有有效授权。**创建时刻**的授权状态不参与判定。
- `POST /api/bookings` 增加 `billing_account`（`personal` 或缺省，或 `team`）与 `rotor_ids`（见 C2）。`billing_account` 为 `team` 时：用户必须属于某课题组（否则 403 `no_team`），按上一条校验授权（否则 403 `not_authorized`），团队账户按 C4 规则扣款，余额不足 402 `insufficient_funds`。`personal` 仍从个人余额扣款，旧个人预约对任何登录用户可用且不受课题组授权影响。
- 请求体里伪造的 `role`/`team_id`/`authorized_until`/`user_id` 字段不得影响任何判定。

### C2 跨日、仪器与必需转子成套预约、数据库兜底冲突

- 取消“同一自然日”限制：任意 `start_at < end_at` 都可预约（仍禁止 `end_at <= start_at`，422）。
- 新增资源表 `rotors(id, code, name)` 与 `instrument_rotors(instrument_id, rotor_id)`；`instrument_rotors` 中的转子是该仪器的**必需转子**集合。演示数据中 `CENT-01`、`CENT-02` 的必需转子均为 `ROT-8A`（8 孔角转子）；其余仪器没有必需转子。
- 预约请求变为 `{instrument_id, rotor_ids?: [int], start_at, end_at, billing_account?: "personal"|"team"}`。`rotor_ids` 必须与仪器的必需转子集合**完全相等**（不多不少、无重复）；缺失、多出、重复或不属于该仪器的转子一律 422 `rotor_set_mismatch`。没有必需转子的仪器，`rotor_ids` 必须为空或缺省。
- 占用以**资源**为粒度：仪器和每个必需转子分别占用同一个 `[start_at, end_at)`。预约成功时仪器与全部转子在同一事务内一起占用；任意资源冲突则整个预约失败（409 `resource_conflict`），不得留下该预约对任何资源的占用、不得扣款、不得留下预约记录。任意一端相接的区间不冲突，例如 `[10:00,11:00)` 与 `[11:00,12:00)` 可以共存。
- 冲突与保养必须由数据库层机制兜底：同一资源（仪器或转子）的任何两个占用（有效预约、保养窗口、候补邀约保留占用）在时间上重叠时，数据库层必须拒绝写入，而不是只靠应用层先查后写。参考解使用 PostgreSQL 16 的 GiST 排他约束（`CREATE EXTENSION btree_gist;` 加 `EXCLUDE USING gist (resource_kind WITH =, resource_id WITH =, during WITH &&)`）；也接受等价的事务级咨询锁/行锁加显式重叠检查或可串行化隔离等数据库层方案，但黑盒并发行为必须成立（例如两名不同付款人的 32 路并发只允许一个成功）。
- 保养：`POST /api/admin/maintenance` 扩展为 `{instrument_id?, rotor_id?, start_at, end_at, reason?}`，`instrument_id` 与 `rotor_id` 恰好给一个，否则 422；与任何有效占用重叠 409 `resource_conflict`；资源不存在 404。原有 `instrument_id` 旧调用方式保持可用。保养窗口占用从创建时刻起即生效，不能与现有预约、保养或候补保留占用重叠。
- 候补邀约保留窗口期间的资源占用也参与冲突判定（见 C3）。
- 仪器列表的 `available_from`/`available_to` 过滤在 C2 后必须同时检查仪器本体和它的全部必需转子在该窗口内无任何占用。
- `GET /api/instruments` 与 `GET /api/instruments/{id}` 必须返回当前生效的 `half_hour_price_cents`（最新有效价目版本的半小时单价）；详情还必须返回 `required_rotors: [{id, code, name}]`（没有必需转子时为空数组，按 `id` 升序）。
- 基础数据迁移必须兼容旧库：对只跑过旧迁移的数据库执行新迁移后，旧的 `active` 预约与保养窗口必须成为对应的占用记录（可继续参与冲突判定），旧的 `cancelled` 预约不得占用。

### C3 取消后的候补递补

- 候补条目：`POST /api/waitlist`，请求 `{instrument_id, rotor_ids?, start_at, end_at, billing_account?}`（字段与校验同预约的仪器/转子集合/区间，但不检查当前是否空闲、不检查余额）；`billing_account` 为 `team` 且操作者是普通成员时，创建时也必须按预约开始时刻满足 C1 的授权（否则 403 `not_authorized`）；无课题组 403 `no_team`。成功 201 返回条目：`{id, user_id, team_id, billing_account, instrument_id, rotor_ids, start_at, end_at, status:"waiting", created_at, offered_at:null, offer_expires_at:null, accepted_booking_id:null}`。个人候补不要求课题组。
- `GET /api/waitlist` 返回自己的条目（`created_at, id` 升序）。`DELETE /api/waitlist/{id}` 仅条目所有者，可取消 `waiting` 或 `offered`；`offered` 取消时释放保留占用并触发递补；`accepted`/`expired`/`cancelled` 状态返回 409 `not_cancellable`；他人的条目 404。
- 触发：某预约被取消后，对**同一仪器**、与该预约时间窗有交集的 `waiting` 条目，按 `(created_at, id)` 升序找**第一条合格**条目，给它发限时邀约：状态改 `offered`，写 `offered_at` 与 `offer_expires_at = offered_at + WAITLIST_OFFER_TTL_SECONDS`（环境变量，默认 900 秒；必须为正整数），并为它的仪器与全部转子在它自己的 `[start_at,end_at)` 插入保留占用（数据库约束把它视为占用）。
- “合格”必须同时满足：① 该条目请求的全部资源在其整个时间窗内无任何占用（可被保留）；② 操作者按条目开始时刻仍满足账户资格（个人账户恒合格；团队账户须负责人或有效授权）；③ 账户当前余额 ≥ 按**当前有效价目版本**计算的该条目预估总价。不合格的条目保持 `waiting` 并被跳过，继续看下一条。
- 同一仪器同一时间窗最多只能有一个未过期的 `offered` 条目；存在未过期邀约时不再发新邀约。每个条目最终只能落入 `accepted`、`expired`、`cancelled` 三种终态之一，且只发生一次。
- 接受：`POST /api/waitlist/{id}/accept`，仅条目所有者（他人 404）。事务内锁定条目：非 `offered` → 409 `not_offered`；当前时间已到达或超过 `offer_expires_at` → 标记 `expired`、释放保留占用、按过期窗口递补下一条，返回 409 `offer_expired`。有效时把保留占用转为正式预约占用并生成预约（扣款、保存账单、返回 201 预约对象，字段与 `POST /api/bookings` 相同），条目变 `accepted` 并写 `accepted_booking_id`。若扣款失败返回 402，条目保持 `offered` 直到过期。
- 过期：`GET /api/waitlist`、`POST /api/waitlist/{id}/accept`、`DELETE /api/waitlist/{id}` 与预约取消处理时必须惰性清理已到期邀约：状态改 `expired`、释放保留占用，并对该过期条目的时间窗递补下一条合格 `waiting` 条目。过期后不得再接受。并发接受/过期/再递补不得出现双终态、双扣款或超卖；只允许一个请求胜出。
- 递补严格按 `(created_at, id)` 顺序，不允许跳过更早的合格条目。
- “当前时间”取服务器时间。判过期使用 `now >= offer_expires_at`。

### C4 分段计费、价目版本与取消冲正

- 价目版本：`price_versions(id, instrument_id, version_no, effective_from, half_hour_price_cents, created_at)`，同一仪器 `version_no` 唯一。新迁移把每台仪器旧 `hourly_price_cents` 转为版本 1：`half_hour_price_cents = (hourly_price_cents + 1) // 2`（整数分），`effective_from = 1970-01-01T00:00:00Z`。
- 管理员改价：`POST /api/admin/instruments/{instrument_id}/price`，`{half_hour_price_cents}`（正整数，否则 422），仅 admin（否则 403）；新增一个版本，`version_no` 递增，`effective_from = 服务器当前时间`，返回 201 `{id, instrument_id, version_no, effective_from, half_hour_price_cents}`。`GET /api/instruments/{instrument_id}/prices` 公开返回该仪器全部版本（`version_no` 升序）。
- 新计费规则：按 UTC 自然日 00:00 把 `[start_at, end_at)` 切成若干计费段（预约只落在一天内则一段）；**每个计费段独立**按半小时进位：`half_units = ceil(段秒数 / 1800)`，段金额 = `half_units * 该次预约选用的半小时单价`；总价 = 各段金额之和。恰好是 1800 秒整数倍的段不得多进位。例：`23:20–次日 00:10` 为 40 分钟段（2 个半小时单位）+ 10 分钟段（1 个单位），共 3 个半小时单位；`23:45–次日 00:15` 两段各 1 个单位，共 2 个单位。
- 价目版本在**预约创建时刻**选定：取该仪器 `effective_from <= 创建时刻` 的最新版本（同刻取 `version_no` 大者），并在预约上永久保存 `price_version_id`、价目、逐段明细与总价；之后改价不得改变任何已有预约的账单、扣款或退款。候补接受时按接受创建预约的时刻选版本。
- 预约响应必须包含：`price_cents`（等于总价，兼容旧字段）、`total_cents`、`charged_cents`、`billing_account`、`team_id`（个人为 null）、`rotor_ids`、`price_version: {id, version_no, half_hour_price_cents, effective_from}`、`bill_segments: [{start_at, end_at, seconds, half_units, half_hour_price_cents, amount_cents}]`。预估价接口 `GET /api/instruments/{id}/quote?start_at=&end_at=` 返回 `{total_cents, bill_segments, price_version}`，按当前有效版本计算、不校验授权/余额/占用。
- 创建预约时按总价从对应账户扣款（个人余额或课题组账户），余额不足 402 `insufficient_funds`。
- 取消时只冲正**本单**：按该预约创建时保存的总价全额退回原支付账户，`refunded_cents` 累加；不得按新价重算，不得影响其他预约或退款；重复取消 409 `not_active` 且不重复退款。历史预约（含迁移前创建、`price_cents` 已保存的旧预约）退款金额为其原 `price_cents`，其账单字段只读不变。
- 旧字段 `price_cents` 保留；旧预约迁移后 `total_cents = price_cents`、`bill_segments = []`、`price_version_id = null`。
- `GET /api/instruments` 的 `min_price_cents`/`max_price_cents` 仍比较当前有效小时价（当前半小时单价 × 2）。

## 4. 前端交互契约

前端在 `starter/frontend/`（React + TypeScript + Vite），构建产物由后端在 `/` 静态托管。必须实现以下页面与可访问性契约（verifier 的浏览器检查按此定位元素，不依赖其他私有结构）：

- 路由：`/login`、`/instruments`、`/instruments/:id`、`/bookings`、`/team`、`/waitlist`。登录后顶部导航含链接“仪器列表”“我的预约”“课题组”“候补”。未登录访问受保护页面跳转 `/login`。
- 登录页：输入框 label 为“用户名”“密码”，`data-testid` 分别为 `login-username`、`login-password`；提交按钮文字“登录”，`data-testid="login-submit"`。登录后进入仪器列表。
- 仪器列表：标题含“仪器”；筛选表单含“类别”（`data-testid="filter-category"`）、“最低价”（`filter-min-price`）、“最高价”（`filter-max-price`）和“筛选”按钮（`filter-submit`）；可选填“可用开始（UTC）”“可用结束（UTC）”（`filter-available-from`、`filter-available-to`）。每张仪器卡片 `data-testid="instrument-card"` 且 `data-instrument-code` 为仪器编码；卡片内显示名称、类别、当前半小时价格（`data-testid="instrument-price"`，文本含数字，必须包含当前半小时单价数值）；卡片含“预约”链接/按钮进入详情。
- 仪器详情：显示名称、当前半小时价格、必需转子列表（`data-testid="required-rotors"`，文本含每个转子编码）与价格版本历史；表单包含“开始时间（UTC）”“结束时间（UTC）”输入（`data-testid="booking-start"`、`booking-end`，接受 `YYYY-MM-DDTHH:MM:SSZ` 文本）、支付账户选择（label“支付账户”，`data-testid="booking-account"`，选项值 `personal`/`team`，显示“个人账户”“课题组账户”）、必需转子的复选框（每个 `data-testid="rotor-checkbox-{code}"`，如 `rotor-checkbox-ROT-8A`，label 含转子编码）；按钮“提交预约”（`booking-submit`）创建预约，成功后跳转 `/bookings` 或在本页显示预约结果；“加入候补”按钮（`waitlist-submit`）用同样字段创建候补并跳转 `/waitlist`。表单下方显示预估价 `data-testid="quote-total"`（文本含总价数值）。
- 我的预约：标题含“我的预约”；每个预约行 `data-testid="booking-row"` 且 `data-booking-id` 为预约 id；行内显示状态、总价（`data-testid="booking-total"`）与逐段账单（每段 `data-testid="bill-segment"`，文本含该段金额与该段半小时数）；`active` 预约有“取消预约”按钮（`cancel-booking-{id}`）。取消后显示“已取消”并显示退款金额。
- 课题组：标题含“课题组”；显示余额 `data-testid="team-balance"`（含数字）；负责人可见成员选择（label“成员”，`authorization-member`，选项文本含成员用户名）、授权开始/结束 UTC 输入（`authorization-from`、`authorization-until`）、“授权”按钮（`authorization-submit`）；授权列表每行 `data-testid="authorization-row"`，`data-member-username` 为成员用户名，并显示起止时间；未撤销行有“撤销”按钮（`revoke-authorization-{id}`）。负责人可见充值输入（`topup-amount`）与“充值”按钮（`topup-submit`）。普通成员只读看到自己的授权与余额。无课题组的用户显示说明文字，不出现报错页面。
- 候补：标题含“我的候补”；每个条目 `data-testid="waitlist-row"` 且 `data-entry-id`；`waiting` 显示“候补中”；`offered` 的条目内显示 `data-testid="waitlist-offer"`、倒计时 `data-testid="offer-countdown"`（单调节点文本为 `mm:ss` 剩余时间，每秒更新，过期后不再显示有效邀约）、“接受邀约”按钮（`accept-offer-{id}`）与“取消候补”按钮（`cancel-waitlist-{id}`）；`accepted` 显示“已接受”，`expired` 显示“已过期”，`cancelled` 显示“已取消”。点击接受成功后显示预约信息并出现在“我的预约”。
- 任何 API 错误都以 `role="alert"` 且 `data-testid="error-message"` 的可见文本显示（内容含服务端 `message`），不得只弹窗或只在控制台输出。
- 可访问性与响应式：表单控件都有关联 label（可用 `htmlFor`/`id` 或包裹）；Tab 可依次到达所有可操作元素且焦点可见；在宽度 1280×800 与 390×844 的视口中主要页面（登录、仪器列表、我的预约、候补）不得出现横向滚动（`documentElement.scrollWidth <= clientWidth`），按钮在移动视口仍可点击。
- 金额显示：页面可用分或元展示，但必须包含正确数值；verifier 只解析数字与状态文本，不要求固定货币格式。

## 5. 非目标与实现约束

- 不新增管理员对仪器、用户、课题组、转子的增删改接口（演示数据由种子脚本提供）；不实现邮件/短信/支付网关/多课题组加入退出；不做 CSRF 令牌、OAuth、第三方登录。
- 不得修改 `verifier/` 以规避检查；不得把时间写死或预置验收数据；不得绕过数据库约束；不得读取/依赖 `reference/` 与 `alternate/` 的内部实现细节。
- 数据库迁移必须按编号顺序可重复执行且兼容旧库（旧库升级路径见 AC2）。
- 运行环境：Python 3.12，PostgreSQL 16，Node 22（仅构建前端时需要）。服务入口：`python -m app.bootstrap`（执行迁移与幂等种子）后 `uvicorn app.main:app`。

## 6. 运行与自测

仓库根目录提供 Docker Compose（`db` + `api`，可选 `verifier` profile）与原生脚本 `scripts/*`。实现方至少应保证：

- `starter/backend/tests/test_legacy.py` 在 starter 上全部通过，在实现后仍全部通过。
- `verifier/` 对本任务做黑盒验收：API 测试通过 HTTP 断言旧功能回归与 C1–C4，浏览器测试通过 Playwright 在两种视口断言关键交互。
- 评分同时看参考解与合法替代实现是否都能通过同一 verifier，以及缺陷变体是否被拒绝。

## 7. 目录

- `starter/backend/`：FastAPI 应用、迁移、种子、旧功能测试；`starter/frontend/`：React/TypeScript 前端。
- `reference/solution.patch`：参考解补丁（相对 starter 根目录，`git apply` 可应用）；`alternate/solution.patch`：方法不同的合法实现补丁；`mutants/`：缺陷变体补丁。
- `verifier/`：独立黑盒验收与其证据检查；`docs/evidence/`：实测日志与截图；`PROVENANCE.md`、`THIRD_PARTY_NOTICES.md`：来源与许可证。
