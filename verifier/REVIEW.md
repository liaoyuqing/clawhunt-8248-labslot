# LabSlot（pid 8248）verifier 独立复核记录

复核人：delivery-8248/verifier-reviewer（独立复核子代理，未参与 verifier 设计/实现及参考解/变体编写）
复核日期：2026-12-29
结论：PASS —— 未发现阻断缺陷；verifier 在参考解与替代解上全部通过、六个缺陷变体均由实质断言拒绝，独立复核通过。

## 独立性声明

本人以全新独立上下文承担本次复核，未参与 TASK 撰写、starter 改造、reference/alternate/mutants 编写，也未参与 verifier 的设计与实现。复核期间只读取本单工作根 `<work>\Clawhunt\delivery\work\8248` 内的任务、verifier、补丁、脚本与证据文件，未访问云端 API、GitHub、仓库队列或其他 pid。未修改任何测试代码、产品代码、补丁或证据文件，仅新增本复核记录；复跑产生的临时目录与 JUnit 结果放在仓库外的 `verifier-review-tmp`，浏览器截图写入该临时目录，未覆盖 `docs/evidence/ac3/ui`。未调用正式 precheck/solution/submit。

## 复核范围

已通读：`REQUIREMENT.md`（客户 AC 原文）、`repo/TASK.md`（公开契约）、`repo/verifier/AUTHORSHIP.md`、`repo/verifier/checks/EVIDENCE_CONVENTION.md`、`repo/verifier/conftest.py`、`repo/verifier/_util.py`、`repo/verifier/tests/test_legacy.py`、`test_c1_team.py`、`test_c2_package.py`、`test_c3_waitlist.py`、`test_c4_pricing.py`、`test_concurrency.py`、`test_ui.py`、`repo/verifier/checks/ac1_packet.py`、`ac3_assurance.py`、`ac4_discrimination.py`、`ac5_provenance.py`、`repo/scripts/run_variant.py`、`repo/scripts/ac4_runner.py`、`repo/README.md`。按需查阅了 `reference/solution.patch` 与 `alternate/solution.patch` 的路由/迁移/计费差异以判断测试是否绑定参考解私有实现，并核对了 `mutants/*.patch` 的文件清单与变体日志。

已核对证据：`docs/evidence/ac1/manifest.json`；`docs/evidence/ac2/environment.txt`、`starter_legacy_tests.log`、`upgrade_and_patch.log`；`docs/evidence/ac3/summary.json`、`api_pytest.log`、`concurrency.log`、`ui_pytest.log` 与 16 张截图；`docs/evidence/ac4/ac4_summary.json`、`ac4_summary.txt`、8 个变体的 `log_*.txt` 与 `junit_*.xml`；`PROVENANCE.md`、`THIRD_PARTY_NOTICES.md`、`LICENSE`、`LICENSE-DOCS` 与 `docs/licenses/`。

## 复核记录

### 1. AC1–AC5 证据核对

- AC1：`ac1_packet.py` 读取的 `manifest.json` 为 PASS，5 项检查（布局、TASK 含 C1–C4、参考补丁 `git apply --check`、starter 可导入、tests 无参考解/应用代码引用）全部为 true，30 个关键文件有 sha256，6 个 mutant 在列。manifest 生成早于本 REVIEW.md，因此其文件清单未含 REVIEW.md 哈希，这属于证据快照时点差异，不影响 AC1 的结构与补丁可应用结论。
- AC2：`environment.txt` 记录 Python 3.12.14、Node 22.22.2、PostgreSQL 16.16；`starter_legacy_tests.log` 为 11 passed；`upgrade_and_patch.log` 显示 starter 旧库先写入 1 条 active 预约（4000 分）、1 条 cancelled 预约（2400 分）与 1 条保养，执行参考解 bootstrap 迁移后占用表只有 1 条 booking 与 1 条 maintenance（cancelled 不占用），旧预约保留 `total_cents=4000/2400`、`refunded_cents` 正确、`price_version_id=null`、`bill_segments=[]`，并生成 5 条价目版本、2 条仪器-转子关联与 3 个团队账户。旧库升级路径由 AC2 证据覆盖，未被 verifier 的纯 HTTP 套件包含，作者已在 AUTHORSHIP 说明。
- AC3：`summary.json` 声明 schema 正确、TTL=20、api 46 passed/0 failed/0 skipped、ui 5 passed、concurrency workers=32/runs=3/all_passed=true；三份日志的 pytest 末行与声明一致；16 张截图均在 `docs/evidence/ac3/ui` 且与 summary 清单一一对应，文件名覆盖 1280x800 与 390x844，两个视口都有多张真实 PNG。`ac3_assurance.py` 的静态检查逻辑与这些证据一致；复核结束时实跑该检查器返回 AC3 PASS（退出码 0）。
- AC4：`ac4_summary.json` 中 `all_expected=true`；reference 与 alternate 均 51 tests、0 failed、exit 0（UI 5 项因 `--skip-ui` 被跳过）；m1/m2/m3/m4/m5/m6 分别有 1/1/4/4/1/15 个失败、exit 1，逐份日志核对失败均为断言失败而非启动或环境错误。m1 失败于伪造 `role=leader` 的团队预约被错误接受为 201；m2 失败于 32 路并发出现 2 个 201；m3 失败于 409 后仍扣款/残留占用与转子保养误阻塞；m4 失败于按创建时刻而非开始时刻判授权；m5 失败于过期邀约仍返回 201；m6 失败于半小时重复进位/按小时计费。
- AC5：实际执行 `python verifier/checks/ac5_provenance.py` 得到 `AC5 PASS`（退出码 0）；PROVENANCE/THIRD_PARTY_NOTICES/LICENSE/LICENSE-DOCS 互指、合成数据与 AI 训练评测授权声明、`docs/licenses/` 75 个许可文件均存在。

### 2. 旧功能与 C1–C4 覆盖核对

- 旧功能：健康检查、登录/错误密码 401/HttpOnly 会话/登出后 401、匿名访问 401、仪器列表与类别/价格带/可用窗口/半开相接/排序/详情 404、个人预约扣款与 2 小时整价（4800）、他人 404、管理员代取消并退款给原付款人、重复取消 409 不重复退款、列表按 `(created_at,id)` 降序且隔离、非法区间/未知仪器/畸形时间 422、重叠 409 且失败不扣款不落单、管理员保养旧调用与越权 403/匿名 401/404/422，均有真实断言。个人账户余额不足 402 与 `/api/me` 的 `team_id`/`team_role` 字段没有单独断言，属于次级缺口。
- C1：团队账户可见性与无组 403 `no_team`；授权创建/字段回显/自授权/非本组成员 403 `not_team_member`/非负责人 403 `not_team_leader`/非法区间 422/负责人看全组未撤销、成员只看自己/跨组撤销 404/撤销后列表消失；授权判定严格取预约开始时刻（from 闭、until 开、只判开始、创建时未生效但开始生效允许、创建时早已过期但过去开始允许、创建时有效但未来开始拒绝、负责人免授权、个人不受限、撤销立即拒绝且团队余额不变）；伪造 `role`/`team_id`/`user_id`/余额/价格/授权时间被忽略，并额外验证伪造 `role=leader`；团队余额不足 402 后无预约、余额不变、同窗口可被其他团队预订；充值仅负责人、正整数校验与精确余额。`GET /api/team/members` 没有被 API 测试直接调用，`role_in_team` 与按 id 升序未断言，仅由 UI 成员下拉间接要求成员可见，这是 C1 的主要缺口。
- C2：跨日与跨多日允许且按段计费、`end <= start` 仍 422；转子集合完全相等（缺省/空/重复/多出/错误转子均 422 `rotor_set_mismatch`，正确集合回显，无转子仪器只接受空或缺省）；半开相接允许与各种重叠 409 且失败不扣款不落单；CENT-01/CENT-02 共用 ROT-8A 双向互斥；成套失败原子性在“仪器空闲转子忙、转子空闲仪器忙、团队付款”三种情形下通过后续保养成功、余额与预约集合验证无残留占用/扣款/记录；保养支持仪器或转子、恰好给一个、资源不存在 404、非管理员 403/匿名 401、重叠 409、相接允许、转子保养阻塞两台共用仪器但不阻塞无关仪器；可用性过滤同时检查仪器与全部转子。缺口：仪器列表/详情的 `half_hour_price_cents` 字段未被直接断言，`required_rotors` 键名、`{id,code,name}` 形态与按 id 升序也未被直接断言（`extract_rotor_ids` 兼容多个键名）；GiST 排他约束作为 DDL 无法由纯 HTTP 验证，只能由并发与 409 行为间接覆盖。
- C3：候补创建返回全部规定字段、满窗可建、不查余额、团队需 no_team/not_authorized 校验、转子集合校验、伪造状态/身份字段忽略、匿名 401、他人 404、删除 waiting 后为 cancelled 且不可重复；列表仅本人并按 `(created_at,id)` 升序；取消预约按创建顺序而非时间窗起点选出首个交集合格条目，非交集窗口与他仪器不受影响，offered 保留占用阻塞他人，取消 offered 释放占用并递补下一条；接受仅本人、201 预约含逐段账单且只扣款一次、条目 accepted 并写 `accepted_booking_id`、重复接受/删除 409；邀约保留仪器+转子、团队候补接受只扣团队款且个人不变、无关仪器可约；递补跳过已撤销授权与余额不足条目、跳过仍被占用条目、保持原 waiting 条目与现有预约不变；跨午夜候补接受计费；负责人余额足够即获邀且发邀约不预扣；接受时按当时最新价目版本计费；接受时余额不足 402 且条目保持 offered；过期通过直接 accept、GET 列表、DELETE 三个入口均能落 expired 并递补下一条，过期后不可接受不可删除，TTL 差值与设置值精确比较。缺口：预约取消路径触发的过期惰性清理/递补没有单独断言；并发只覆盖 32 路接受与资源预订，未覆盖“接受与过期同时发生”的竞争。
- C4：5 台仪器种子版本 1 的半小时价 `(hourly+1)//2`、1970 生效、`version_no` 升序且公开历史；改价仅 admin、非法金额 0/负/1.5/字符串/空 422 且不产生版本、不存在仪器 404、版本号递增、`effective_from` 接近当前服务器时间、不影响其他仪器；quote 公开且按当前版本，覆盖 30 分钟、整小时、多 1 秒、1 秒、23:20–00:10、23:45–00:15、三天窗口的独立 oracle 段明细与总额，并验证已占用窗口仍可报价、非法区间 422、缺参 422、未知仪器 404；预约响应强制包含 `price_cents/total_cents/charged_cents/billing_account/team_id/rotor_ids/price_version/bill_segments`；个人与团队分别扣款；创建时固定版本，连续改价 p1→p2→p3 后历史账单/版本/金额不变，quote 用当前版本，新预约用各自创建时版本，取消各退 p1/p2/p3，重复取消 409 不退款；团队退款回团队、个人余额不变；两笔相邻预约只取消本单并只释放本单窗口；列表筛选按当前半小时价×2 比较。缺口：个人账户余额不足 402 未直接覆盖；历史预约迁移字段与旧取消不占用由 AC2 证据而非 verifier 覆盖。
- 前端：登录 label/testid、类别筛选（兼容原生 select 与文本输入）、卡片 testid/编码/价格含数字、详情必需转子文本 ROT-8A 与转子复选框 label、支付账户选项值与显示文本、预估价、提交后生成预约并进入我的预约、预约行 total 与两段 `bill-segment` 的金额及半小时数、取消后“已取消”/退款金额/取消按钮消失、团队负责人成员选择/授权起止提交/行与撤销/充值后余额增加/普通成员只读、候补 `offer-countdown` 为 `mm:ss` 且 1.3 秒后严格递减、接受后“已接受”并出现在我的预约、取消后“已取消”、过期刷新后“已过期”且不显示 offer/接受按钮、服务端 422 `message` 经 `role=alert[data-testid=error-message]` 显示、1280×800 与 390×844 下登录/仪器列表/我的预约/候补无横向滚动、登录页与仪器列表的 Tab 顺序及焦点可见性，均有真实断言。未直接断言的部分：未登录访问受保护页跳转（仅作回退处理）、详情页 `waitlist-submit` 按钮、候补“候补中”文案、无课题组用户 `/team` 说明文字、导航“仪器列表”链接、仪器卡片价格数值等于当前半小时价、其余页面的 Tab 遍历；价格历史用“版本/价格历史”文本启发式、退款文案要求“退款/退回”，略强于 TASK 的措辞规定。
- 并发：32 路同仪器（两名不同付款人+连接池预热）仅 1 个 201、31 个 409 `resource_conflict`、无 5xx、只扣一次、仅一条 active；32 路 CENT-01/CENT-02 共用转子各 16 路仅 1 胜者且另一台无单；32 路 accept 仅 1 个 201、31 个 409、只扣一次、条目 accepted 且指向胜者预约。三项与 AC3 日志均一致。

### 3. 黑盒性与稳定性

tests 仅依赖 pytest、httpx 与 Playwright，只通过 HTTP 或浏览器交互断言；不导入 `app`，不读取数据库，不引用 reference/alternate/mutants 或私有表/字段；`_util.py` 为纯函数，`extract_rotor_ids` 对详情结构做了多键名兼容。轮询与超时采用带截止时间的检查机制、基于服务端返回的 `offer_expires_at` 计算睡眠、线程屏障与连接池预热，TTL 过长时显式 skip 且 AC3 检查器将 skip 视为不通过，没有预置验收数据或用例间硬编码状态。论证性成就是 ac1 的独立性扫描真实通过（7 个测试模块无应用/参考解引用）。

### 4. 用例顺序、隔离与断言强度

每个测试使用 2031 年起随机远未来日期，跨多周用例使用 8600–8800 的独立日期带，避免碰撞与顺序依赖；teardown 通过公开 API 清理候补、预约与授权。BAL-01 是唯一被改价的仪器，测试用的半小时价集合 {50,111,222,333,444,555,666,2501,3999,12345} 使其小时价始终落在旧功能固定价格带 [1500,5000] 之外，保证旧筛选断言与执行顺序无关；其他仪器价格不被测试改动。测试只改团队 1 余额且所有余额断言都相对取值，团队 3 始终保持 100 分。未发现足以造成串单或顺序依赖的污染；未发现“要求与已有有效占用重叠的预约成功”一类错误预期。轻微过强的断言包括健康检查的整对象相等、UI 价格历史/退款文案的措辞启发式、授权行文本含年份、导航“我的预约”使用 exact 匹配，以及非负责人删除同组授权要求 403（TASK 只明确负责人可撤销）；这些均未影响参考解与替代解，属于可接受的措辞/状态码收紧，记录为残余风险。

### 5. v0.2/v0.3 修订审计

v0.2 三项：① 把“负责人免授权”用例窗口改到 `[12:30,13:00)`，消除了与 chen 已有 `[11:45,12:30)` 预约的真实重叠，是修正测试自身错误；② UI 类别筛选兼容原生 select 与文本输入，TASK 未限定控件形态，兼容处理没有降低契约；③ 候补接受后的导航链接改为精确名称“我的预约”，TASK 规定的导航链接正是该名称，避免与页面内容同名链接冲突，未降低要求。v0.3 两项：① 新增伪造 `role=leader` 的团队预约请求，要求仍为 403 `not_authorized`，是加强而非削弱；② 32 路同仪器并发改为 chen/wang 两种付款人并预热 32 个连接，断言仍要求仅 1 个 201、31 个 409、无 5xx、两付款人余额合计只减少一单价格、仅一条预约，检测能力更强且未改 TASK 契约。两份修订与日志一致：m1 被新增的伪造 leader 断言拒绝，m2 被双付款人并发拒绝，且我独立复跑 m2 仍被拒绝。未发现修订降低契约要求。

### 6. 实际复跑命令与真实结果

环境：PostgreSQL 16 容器 `labslot-pg8248`（转发端口 56432，库 `labslot`，测试所在实例的凭据在本机环境变量中提供），管理连接由环境变量 `LABSLOT_ADMIN_DSN` 指向该实例的 `postgres` 库；Python 为 `<work>\.venv\Scripts\python.exe`，工作目录 `repo`；每个变体由 `run_variant.py` 创建并删除独立临时库，JUnit 指向仓库外 `verifier-review-tmp`。

1) 参考解子集（实跑）：`run_variant.py --variant reference --offer-ttl 5 --skip-ui --pytest verifier/tests/test_c4_pricing.py::test_price_version_frozen_at_creation_and_refund_at_original_price verifier/tests/test_c3_waitlist.py::test_offer_expiry_direct_accept_get_and_delete verifier/tests/test_c2_package.py::test_required_rotor_set_must_match_exactly verifier/tests/test_c1_team.py::test_authorization_expired_at_creation_but_valid_at_past_start`，结果 `4 passed in 14.87s`，退出码 0。
2) m4 关键拒绝用例（实跑）：`run_variant.py --variant m4_eligibility_at_creation --offer-ttl 5 --skip-ui --pytest verifier/tests/test_c1_team.py::test_authorization_is_judged_at_booking_start_not_creation`，结果 `1 failed in 3.13s`，退出码 1；失败点 `test_c1_team.py:110`，开始时刻恰在授权窗口内的团队预约被错误返回 403 `not_authorized`（期望 201）。
3) m2 关键拒绝用例（实跑）：`run_variant.py --variant m2_app_layer_conflict --offer-ttl 5 --skip-ui --pytest verifier/tests/test_concurrency.py::test_concurrency_32_same_instrument_one_winner`，结果 `1 failed in 3.45s`，退出码 1；失败点 `test_concurrency.py:63`，32 路并发出现 2 个 201（期望恰 1 个）。
4) 参考解 UI 单项（实跑）：设置 `LABSLOT_UI=1`、`LABSLOT_EVIDENCE_DIR=<仓库外临时目录>`、`--offer-ttl 20 --frontend-dir <work>\frontend-target`，`--pytest verifier/tests/test_ui.py::test_ui_login_category_filter_and_package_booking_bill`，结果 `1 passed in 14.29s`，退出码 0；截图只写入临时目录，未覆盖 `docs/evidence/ac3/ui`。
5) AC5 检查器（实跑）：`python verifier/checks/ac5_provenance.py`，输出 `AC5 PASS`，退出码 0。
6) 参考解全量 API 46、并发 3、UI 5 与六个变体的完整矩阵未由我重跑，依据集成者落盘的 `docs/evidence/ac3` 与 `docs/evidence/ac4` 日志、JUnit 与 summary 静态核对；其中 AC3 的 46 项 API 与 3 项并发在日志中为 0 failed/0 skipped，UI 日志为 5 passed。

### 7. 区分度矩阵核对

`ac4_summary.txt`：reference PASS（51 tests，0 failed，exit 0）、alternate ALTERNATE PASS（51 tests，0 failed，exit 0）、m1 KILLED（1 failed）、m2 KILLED（1 failed）、m3 KILLED（4 failed）、m4 KILLED（4 failed）、m5 KILLED（1 failed）、m6 KILLED（15 failed）。每个 mutant 的 killer 测试名均与其缺陷类别对应，失败日志均为业务断言失败。AC4 运行使用 `--skip-ui`，因此每个变体有 5 个 UI skip，区分度矩阵只覆盖 API+并发；UI 的区分能力由 AC3 的参考解 UI 全通过和静态审阅支持，未对六个 mutant 单独跑 UI。

## 残余边界与建议

以下均未构成阻断，但建议后续迭代补齐或在复评说明中保留：

1. `GET /api/team/members` 的 API 契约（401、无组 403 `no_team`、字段 `role_in_team`、按 id 升序）缺少直接断言，目前仅由 UI 成员下拉间接约束成员可见性。若实现删掉该接口但用别的方式给 UI 提供成员，现有套件可能放行。建议在 C1 增加一条直接 HTTP 用例。
2. 仪器列表/详情的 `half_hour_price_cents` 字段与 `required_rotors` 的键名、元素形态、排序没有直接断言；UI 的 `instrument-price` 只检查含数字，不校验其等于当前半小时价。实现若省略该字段或展示错误单价（例如展示小时价）仍可能通过，建议增加字段级断言与卡片价格数值断言。
3. 预约取消路径触发的候补过期惰性清理/递补、接受与过期的并发竞争、个人账户余额不足 402、`/api/me` 的 `team_id`/`team_role` 均缺直接断言。建议至少补“过期后取消另一笔预约触发清理”和“个人 402”两条。
4. 前端有若干 TASK 第 4 节条款只被间接或部分覆盖：未登录访问受保护页跳转 `/login`、详情页 `waitlist-submit` 按钮、候补“候补中”文案、无课题组用户 `/team` 说明文字、导航“仪器列表”链接、`available_from/to` 输入、我的预约/候补/课题组的 Tab 遍历与焦点样式。现有 UI 测试已覆盖登录、筛选、成套预约、逐段账单、取消退款、团队授权/充值、倒计时/接受/取消/过期、错误告警与两视口无横向滚动等主干，建议复评时按需补齐上述次级项。
5. 价格历史与退款提示采用文本启发式（“版本/价格历史”“退款/退回”），授权行要求出现年份，“我的预约”链接要求精确文本；这些不是 TASK 的硬性措辞，可能误伤措辞不同但合法的 UI。建议改为更结构化的 testid 或放宽为等价文案集合。
6. 纯 HTTP verifier 不能校验 TASK C2 的“GiST 排他约束”DDL；这属于黑盒的固有边界。值得单独说明：`alternate/solution.patch` 实际采用每资源事务级咨询锁与显式重叠检查，迁移中没有 `EXCLUDE USING gist`，README 也明确写明“无 GiST 排他约束”，但仍被作为“方法不同的合法实现”并全量通过。该替代解证明了可观察并发行为与实现方法无关，但与 TASK“必须由 GiST 排他约束兜底”的字面实现约束不一致；若验收要求严格 DDL 合规，需在题包层面统一 TASK 措辞与替代解，或另加非黑盒的迁移静态检查。
7. AUTHORSHIP 的“已知假设与风险”第 1 条称 TASK 未规定必需转子的 JSON 字段名，但 TASK C2 实际写明了 `required_rotors: [{id, code, name}]`；verifier 采用多键名递归提取，属于偏宽松而非错误，但该说明与 TASK 不一致，建议订正文档。
8. 稳定性方面：AC4 使用 `--offer-ttl 5` 时，32 路候补接受用例从发邀约到并发的余量较小，日志显示参考解通过，但高负载机器上存在因 TTL 先到期而全 409 的偶发风险；建议 AC4 使用 10–20 秒 TTL。UI 过期与倒计时用例已要求 `LABSLOT_OFFER_TTL_SECONDS=20` 并在余量不足时显式 skip，AC3 检查器将 skip 视为失败，策略正确。

综上，verifier 覆盖了 TASK 的旧功能回归与 C1–C4 主干契约，黑盒边界清晰，参考解/替代解通过、六个缺陷变体被实质拒绝，独立复核结论为 PASS。
