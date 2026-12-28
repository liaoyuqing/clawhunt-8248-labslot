# LabSlot 需求变更题独立验收设计说明（AUTHORSHIP）

- 作者：delivery-8248/verifier-author（独立子代理）
- 角色：独立验收工程师（verifier 设计/实现）；非实现者，非复核者
- 编写日期：2026-12-28
- 任务：ClawHunt delivery-8248（pid 8248）LabSlot 需求变更题

## 独立设计声明

1. 本 verifier 由 verifier-author 在独立上下文中从零设计并实现，未参与 starter 改造、参考解、替代解或缺陷变体的编写，也未阅读其内部实现。
2. 未读取 `reference/`、`alternate/`、`mutants/` 下任何文件（包括补丁、脚本与说明）；未运行、未查看其内容；未向其他代理询问参考解、替代解或缺陷变体的内部实现。
3. 编写时未读取 `starter/backend/app/` 等应用实现文件，也未读取 `starter/frontend/` 源码；`starter/backend/tests/test_legacy.py` 在编写时目录尚为空、文件不存在，因此旧功能回归完全依据 `TASK.md` 第 2 节公开契约重写。
4. 设计输入只有：`repo/TASK.md`（唯一契约真源，含第 2 节旧契约与第 3/4 节 C1–C4、前端交互契约）、工作根 `REQUIREMENT.md`（客户验收标准原文快照，仅含 AC 与订单信息，不含实现细节）、以及本 verifier 自身通过公开 HTTP 黑盒可观察到的行为。前端联调期间曾向 lead 反馈 TASK 未定义的字段（`required_rotors`、`half_hour_price_cents`、`/api/team/members`、`team_id`/`team_role` 等），lead 随后将其写入 TASK.md 正式契约；verifier 以 TASK 为唯一契约来源，并对转子列表做多键名兼容读取，不把未明确规定的字段当作断言前提。
5. 黑盒原则：tests 只通过 HTTP 访问服务，不导入 `app`、不读取数据库、不读取 reference/alternate/mutants/scripts 的任何实现。`checks/ac1_packet.py` 与 `checks/ac5_provenance.py` 是静态交付包检查，不属于功能测试，不用于推断参考解内部细节。`checks/ac4_discrimination.py` 仅为委托骨架，作者未读取变体。
6. 未自行签署复核：`verifier/REVIEW.md` 必须由未参与本设计的复核者独立填写。

## 设计输入与范围

- 契约来源：`repo/TASK.md` 第 2 节（旧系统契约）、第 3 节 C1/C2/C3/C4、第 4 节前端交互契约。
- 测试形态：pytest + httpx（API 黑盒），pytest + Playwright sync API（chromium headless，UI 仅在 `LABSLOT_UI=1` 时运行）。
- 运行环境变量（verifier 侧）：`LABSLOT_BASE_URL`（默认 `http://host.docker.internal:8000`）、`LABSLOT_OFFER_TTL_SECONDS`（设置时断言 `offer_expires_at - offered_at` 精确等于该值；未设置时只断言 TTL 为正）、`LABSLOT_UI=1` 开启浏览器测试、`LABSLOT_EVIDENCE_DIR` 指定截图目录（默认 `repo/docs/evidence/ac3/ui`）、`LABSLOT_CHROMIUM_EXECUTABLE` 可指定本机 Chromium/Chrome/Edge。
- 服务端 TTL 环境变量按 TASK C3 为 `WAITLIST_OFFER_TTL_SECONDS`（默认 900）。实跑建议服务端与 verifier 两侧都设为 20 秒；TTL 过长时两个 live expiry 用例会显式 `pytest.skip`，AC3 会因存在 skip 不通过。
- 数据隔离：每个测试从 2031-01-01 至约 8328 年的随机日期中选择自己的一天（`day` fixture），多周窗口使用 8600–8800 年的独立日期带（`long_day`）；测试不依赖执行顺序，也不假设固定 TTL。每个测试通过公开 API 创建的资源（预约、候补、授权）在 teardown 自动取消/删除/撤销（`verifier/conftest.py::Tracker`），候补先删、预约后取消。
- 唯一被改价的仪器：`BAL-01`。所有用到它的测试都从当前 `/prices` 读取价格；测试写入的 BAL 半小时价限定在 `(50, 111, 222, 333, 444, 555, 666, 2501, 3999, 12345)`，保证其小时价始终落在 `[1500, 5000]` 之外，使固定价带旧功能断言与测试顺序无关。`MIC-01/SPEC-01/CENT-01/CENT-02` 的种子价格被假定不改（本 verifier 不修改它们）。
- 转子 id 发现：TASK 最终版规定详情返回 `required_rotors:[{id,code,name}]`；为避免误伤兼容实现，verifier 仍递归识别 `required_rotors`/`rotors`/`rotor_ids` 等列表中的 `id`/`rotor_id`，以及带 `ROT-` 编码的对象的 id。若实现不通过公开详情暴露必需转子（前端将无法渲染 `rotor-checkbox-{code}`），测试会以清晰信息失败。
- 计费 oracle：`verifier/_util.py::expected_bill` 独立实现“UTC 午夜切段、每段 ceil(秒/1800)、段金额 = 单位数 × 该次预约半小时价、总价 = 各段之和”。

## 用例矩阵（条款 → 测试 → 预期参考行为 → 预期 starter/缺陷行为）

说明：starter 指未改造的旧系统；缺陷变体指 AC4 变体运行器的各 mutant。表中“失败”是希望 verifier 作出的拒绝（即测试断言真实失败），不是环境问题。

| 条款 | 测试（文件::函数） | 参考解预期 | starter / 缺陷预期 |
| --- | --- | --- | --- |
| 旧功能：健康检查/登录/登出/会话 Cookie | `tests/test_legacy.py::test_health_login_logout_and_me` | 全部通过；HttpOnly `labslot_session`；错误密码 401；登出后 401 | starter 应通过；会话/鉴权回归缺陷失败 |
| 旧功能：匿名访问受保护接口 | `tests/test_legacy.py::test_anonymous_cannot_use_booking_or_admin_endpoints` | 未登录 401 | starter 应通过；鉴权绕过缺陷失败 |
| 旧功能：仪器列表/类别/价格筛选/详情/可用性/排序 | `tests/test_legacy.py::test_instrument_list_category_price_filters_and_detail` | 固定种子价带内结果精确、id 升序、available_from+to 同时给才生效、半开相接不冲突 | starter 应通过；筛选/可用性回归缺陷失败 |
| 旧功能：个人预约扣款、可见性、管理员取消、退款、重复取消 | `tests/test_legacy.py::test_personal_booking_price_deduction_visibility_and_cancel` | 2 小时 SPEC=4800 分；他人 404；管理员可取消且退款给原付款人；重复取消 409 `not_active` 不重复退款 | starter 应通过；退款/越权回归缺陷失败 |
| 旧功能：我的预约排序与隔离 | `tests/test_legacy.py::test_booking_list_order_and_isolation` | 仅本人；`created_at` 降序、同刻 id 降序 | starter 应通过；排序/串单缺陷失败 |
| 旧功能：预约校验、冲突、半开边界、失败不扣款 | `tests/test_legacy.py::test_personal_booking_validation_conflict_and_half_open_boundaries` | start<end；不存在 404；重叠 409 `resource_conflict`；相接可共存；失败不扣款不留单 | starter 应通过；冲突/扣款缺陷失败 |
| 旧功能：管理员保养（仅 instrument_id 旧调用） | `tests/test_legacy.py::test_admin_maintenance_legacy_flow` | 仅 admin；重叠 409；相接允许；不存在 404；非管理员 403；匿名 401 | starter 应通过；保养回归缺陷失败 |
| C1：团队账户可见性与无课题组 | `tests/test_c1_team.py::test_team_account_visibility_and_no_team` | 成员可读本组 `{team_id,balance_cents}`；无课题组 403 `no_team`；匿名 401 | starter 404 失败；串组/越权缺陷失败 |
| C1：授权 CRUD、列表可见性、撤销权限 | `tests/test_c1_team.py::test_authorization_crud_visibility_and_revocation` | 仅本组负责人创建/撤销；非成员 403 `not_team_member`；非负责人 403 `not_team_leader`；列表只含未撤销；成员只看自己；跨组撤销 404；可自我授权 | starter 404 失败；授权越权/列表泄漏/撤销缺陷失败 |
| C1：判定时刻=预约开始（含 from 闭、until 开、只判开始） | `tests/test_c1_team.py::test_authorization_is_judged_at_booking_start_not_creation` | start<from 拒绝、start==from 允许、start<until 即使跨过 until 也允许、start==until 拒绝；创建时尚未生效的授权仍有效；创建时有效但开始不在窗口拒绝；负责人免授权；个人不受限 | starter 404 失败；按创建时刻判定、边界闭开错误、负责人也要求授权等缺陷失败 |
| C1：创建时已过期但开始时刻有效的授权 | `tests/test_c1_team.py::test_authorization_expired_at_creation_but_valid_at_past_start` | 2015 年窗口在创建时早已过期，但 starts 在其内 → 团队预约成功且扣团队款；窗口外开始拒绝 | starter 404 失败；按当前时间判定授权的缺陷失败 |
| C1：撤销后拒绝团队预约、个人仍可 | `tests/test_c1_team.py::test_revoked_authorization_denies_team_booking` | 撤销后团队预约 403 `not_authorized` 且团队余额不变；同窗口个人预约 201 | starter 404 失败；撤销不生效缺陷失败 |
| C1：伪造字段忽略、计费字段不可篡改 | `tests/test_c1_team.py::test_team_booking_validation_and_identity_spoofing` | 伪造 role/team_id/user_id/价格/授权时间均被忽略；无授权 403、无课题组 403 `no_team`；伪造 role 不能建保养 | starter：团队接口缺失或忽略内容校验，相关断言失败；信任请求体身份的缺陷失败 |
| C1：团队余额不足 402 不落单不占用 | `tests/test_c1_team.py::test_team_insufficient_funds_returns_402_without_booking_or_hold` | 团队 3（100 分）预约 MIC 30 分钟 402 `insufficient_funds`，余额不变、无单；随后另一团队可成功预约同窗口 | starter 404 失败；先查后扣/失败仍占用或扣款缺陷失败 |
| C1：充值仅负责人、金额正整数 | `tests/test_c1_team.py::test_topup_leader_only_validation_and_balance` | 负责人充值 12345 余额精确增加；成员 403 `not_team_leader`；无组 403 `no_team`；0/负/1.5/字符串/缺失 422 且不改变余额 | starter 404 失败；校验/权限缺陷失败 |
| C2：跨日/跨多日预约允许，计费正确 | `tests/test_c2_package.py::test_cross_day_and_multi_day_bookings_are_allowed` | 跨午夜 23:20–00:10 = 3 个单位、三天窗口 3 段共 56 单位；end<=start 仍 422 | starter 跨日 422 `same_day_only` 失败；仍限制同日或跨日计费错误缺陷失败 |
| C2：必需转子集合完全相等 | `tests/test_c2_package.py::test_required_rotor_set_must_match_exactly` | CENT-01/02 必需 ROT-8A：缺/空/重复/多/错 422 `rotor_set_mismatch` 不扣款；正确集合 201 且回显；无转子仪器仅接受空/缺省 | starter 忽略 rotor_ids 让 CENT 无转子成功，断言失败；集合校验过宽/过严缺陷失败 |
| C2：半开相接与重叠冲突、不扣款 | `tests/test_c2_package.py::test_half_open_adjacency_and_overlap_conflicts` | 相接 201；各种重叠 409 `resource_conflict`；失败不扣款不留单 | starter 可能通过部分旧断言，但新增半开冲突断言对缺陷敏感；本 verifier 中该用例检出新契约资源冲突语义 |
| C2：跨仪器共用转子冲突 | `tests/test_c2_package.py::test_shared_required_rotor_conflicts_across_instruments` | CENT-01 占用 ROT-8A 时 CENT-02 重叠 409；相接 201；反向亦然 | starter 不追踪转子占用而成功 → 失败；只按仪器判冲突的缺陷失败 |
| C2：成套失败原子性（无占用、无扣款、无单） | `tests/test_c2_package.py::test_failed_package_is_atomic_no_hold_no_charge` | 仪器空闲/转子忙、转子空闲/仪器忙、团队账户三种情形 409 后均无泄漏占用（用后续 maintenance 成功验证）、无扣款、无单 | starter 未做转子占用/原子回滚 → 失败；部分占用或已扣款缺陷失败 |
| C2：保养扩展为仪器或转子、恰好一个、校验 | `tests/test_c2_package.py::test_maintenance_on_rotor_and_instrument` | rotor_id 保养阻塞共用该转子的两台仪器、不阻塞无关仪器；两者都给/都不给 422；资源不存在 404；非管理员 403；重叠 409；相接允许 | starter 不识别 rotor_id → 语义/校验失败；转子保养只阻塞一台或误阻塞缺陷失败 |
| C2：可用性同时检查仪器和全部必需转子 | `tests/test_c2_package.py::test_availability_filter_checks_instrument_and_all_rotors` | 占用/保养 CENT-01 的转子时 CENT-01 与 CENT-02 同时不可用；半开边界不阻塞；单参数忽略 | starter 只看仪器本体 → CENT-02 仍显示可用，断言失败；只查仪器的缺陷失败 |
| C3：候补创建响应结构、校验、不查空闲/余额 | `tests/test_c3_waitlist.py::test_waitlist_create_shape_validation_and_no_free_slot_needed` | 201 返回全部规定字段；满窗可建；团队余额不足可建；团队创建须 no_team/not_authorized 校验；转子集合校验；伪造字段忽略；他人删除 404；删除 waiting 后 cancelled 且不可重复 | starter 404 失败；缺字段、创建时误查余额/空闲、团队授权缺失等缺陷失败 |
| C3：候补列表仅本人、(created_at,id) 升序 | `tests/test_c3_waitlist.py::test_waitlist_list_is_own_only_and_ordered` | 仅返回自己的条目并按升序 | starter 404 失败；排序/串单缺陷失败 |
| C3：取消触发按 (created_at,id) 递补、仅同仪器交集 | `tests/test_c3_waitlist.py::test_cancel_booking_offers_first_created_overlapping_waiting_entry` | 最早创建的交集条目获邀；非交集窗口/他仪器不受影响；offered 保留占用阻塞他人；取消 offered 释放并递补下一条 | starter 404 失败；按时间窗开始时间排序、错误触发他仪器、占用不生效等缺陷失败 |
| C3：接受生成预约、仅一次、终态限制 | `tests/test_c3_waitlist.py::test_offer_accept_creates_booking_once_and_blocks_repeat` | 仅本人可接受；201 返回完整预约与账单、只扣款一次；条目变 accepted 并写 accepted_booking_id；重复接受 409 `not_offered`、删除 409 `not_cancellable` | starter 404 失败；双扣款、接受后条目未更新、他人可接受等缺陷失败 |
| C3：邀约保留仪器+转子、团队候补接受扣团队款 | `tests/test_c3_waitlist.py::test_offer_reserves_rotor_and_accepts_on_team_account` | offered 期间 CENT-02（共用 ROT-8A）与保养都被 409；无关仪器可约；接受后 `billing_account=team`、团队扣款一次、个人不变、账单逐段正确 | starter 404 失败；邀约不占转子、接受扣个人或余额、账单错误等缺陷失败 |
| C3：递补跳过撤销授权与余额不足 | `tests/test_c3_waitlist.py::test_offer_skips_revoked_authorization_and_insufficient_balance` | 先撤销授权的团队条目、余额 100 的团队 3 条目均保持 waiting 被跳过；下一条个人条目获邀；团队余额不变 | starter 404 失败；不检查资格、错误递补不合格条目等缺陷失败 |
| C3：递补跳过仍被占用的条目 | `tests/test_c3_waitlist.py::test_offer_skips_entries_whose_window_is_still_occupied` | 仍与另一有效预约重叠的条目跳过；下一条完全空闲条目获邀；原预约保持 active | starter 404 失败；只看被取消窗口而不看整个请求窗口的缺陷失败 |
| C3：删除 offered 释放占用并递补；重复删除 | `tests/test_c3_waitlist.py::test_cancel_or_delete_offered_releases_hold_and_dispatches_next` | 仅 owner 可删；offered 取消释放占用并邀约下一条；全部取消后窗口可预约；重复删除 409 `not_cancellable` | starter 404 失败；占用泄漏、不递补等缺陷失败 |
| C3：跨午夜候补邀约接受计费 | `tests/test_c3_waitlist.py::test_waitlist_cross_midnight_offer_accept_billing` | 23:20–00:10 获邀并接受后生成 2 段共 3 单位、3600 分（SPEC）账单 | starter 404 失败；候补预约丢失跨日窗口/计费错误缺陷失败 |
| C3：当前价目下余额足够的负责人团队候补可获邀 | `tests/test_c3_waitlist.py::test_team_leader_waitlist_offer_when_balance_covers_current_price` | BAL 半小时 50 分、窗口 30 分钟：团队 3 余额 100 的负责人获邀且不预扣；取消邀约后余额仍 100 | starter 404 失败；负责人被误判不合格或获邀即扣款缺陷失败 |
| C3：接受时按接受时刻选价目版本 | `tests/test_c3_waitlist.py::test_waitlist_acceptance_uses_price_version_at_accept_time` | 发邀约后改价，接受生成预约按新版本与新单价计费、写入新 version_no | starter 404 失败；沿用发邀约时旧价/估价版本的缺陷失败 |
| C3：接受时余额不足 402 且保持 offered | `tests/test_c3_waitlist.py::test_accept_insufficient_funds_keeps_entry_offered` | 发邀约时余额刚好够（资格通过），随后花掉部分余额；accept 402 `insufficient_funds`、条目仍 offered、无预约、余额不变 | starter 404 失败；402 却改条目终态/仍扣款/未锁余额等缺陷失败 |
| C3：过期（accept 直接路径 / GET 惰性 / DELETE 惰性）与重新递补 | `tests/test_c3_waitlist.py::test_offer_expiry_direct_accept_get_and_delete` | 到期后：直接 accept 409 `offer_expired` 且无预约；GET 把过期条目改 expired 并递补下一条；过期条目 accept 409、delete 409 `not_cancellable`；过期不再产生预约 | starter 404 失败；到期仍可接受、不释放占用、不递补、终态错误等缺陷失败（TTL>180 秒时显式 skip） |
| C4：种子价目 v1（1970 生效、半小时价=(小时价+1)//2）与公开历史 | `tests/test_c4_pricing.py::test_price_versions_seed_migration_and_public_history` | 5 台仪器 v1 半小时价 2000/1200/1500/1000/300，effective_from=1970-01-01T00:00:00Z，version_no 升序 | starter 无 /prices → 404 失败；迁移换算错、epoch 错、排序错等缺陷失败 |
| C4：改价权限、正整数校验、版本号递增、生效时间为服务器当前时间 | `tests/test_c4_pricing.py::test_admin_price_change_permissions_validation_and_versioning` | 仅 admin；0/负/1.5/字符串/缺失 422 不产生版本；不存在 404；201 返回新版本 version_no=max+1、effective_from≈now；他仪器不变 | starter 404 失败；权限、校验、并发/递增版本号、错误生效时间等缺陷失败 |
| C4：quote 公开、当前版本、半小时进位边界、不查占用/授权/余额 | `tests/test_c4_pricing.py::test_quote_public_billing_edges_and_no_side_checks` | 30 分钟/整小时/多 1 秒/1 秒/23:20–00:10/23:45–00:15/三天的段与总额符合独立 oracle；日期切段正确；已占用窗口仍可报价；非法区间 422、不存在 404 | starter 404 失败；按小时向上取整、全局进位、跨日不分段、检查占用/授权等缺陷失败 |
| C4：预约账单字段、个人/团队扣款、转子仪器账单 | `tests/test_c4_pricing.py::test_booking_bill_fields_personal_team_and_rotor` | 预约含 price_cents/total_cents/charged_cents/billing_account/team_id/rotor_ids/price_version/bill_segments；个人只扣个人、团队只扣团队并退款到团队；跨日 3 单位；转子仪器 2 单位 | starter 无新字段且按小时计费（30 分钟多收）→ 失败；字段缺失、扣错账户、段明细错等缺陷失败 |
| C4：创建时固定价目版本、改价不重算历史、取消只退原价 | `tests/test_c4_pricing.py::test_price_version_frozen_at_creation_and_refund_at_original_price` | 连续改价 p1→p2→p3：旧预约账单/版本/金额永久不变；quote 用当前 p2；新预约用各自创建时版本；取消各退 p1/p2/p3；重复取消 409 不退款 | starter 无价目版本 → 失败；改价重算历史账单、退款按新价、重复退款等缺陷失败 |
| C4：团队账户按原单原价退款 | `tests/test_c4_pricing.py::test_team_refund_is_original_price_to_team_account` | 团队预约扣 p、改价后取消仍退 p 到团队账户，个人余额不变；重复取消不退款 | starter 404/字段缺失失败；退款误入个人、按新价退款缺陷失败 |
| C4：取消只冲正本单、释放本单占用 | `tests/test_c4_pricing.py::test_cancel_refunds_only_its_own_order` | 两笔相邻预约：取消 b1 只退 b1 原价并只释放 b1 窗口；b2 保持 active 且窗口仍被占；再取消 b2 退其原价 | starter 部分通过；退款串单/占用释放错/重复退款缺陷失败 |
| C4：仪器列表价格筛选比较当前有效小时价（半小时价×2） | `tests/test_c4_pricing.py::test_instrument_price_filter_uses_current_half_hour_price` | BAL 改价前后筛选集合随当前半小时价×2 变化；固定价带结果稳定；按 id 升序 | starter 无改价接口失败；筛选仍用旧 hourly 字段或半小时价未×2 的缺陷失败 |
| 并发：32 路同一仪器同一窗口仅 1 成功、无 5xx、只扣一次 | `tests/test_concurrency.py::test_concurrency_32_same_instrument_one_winner` | 32 个独立会话同时 POST：1×201、31×409 `resource_conflict`、余额只减一次、仅一条 active 预约 | starter 先查后写可能多成功/5xx 或重复扣款 → 失败；应用层检查无数据库兜底的缺陷失败 |
| 并发：32 路 CENT-01/CENT-02 共用转子同一窗口仅 1 成功 | `tests/test_concurrency.py::test_concurrency_32_shared_rotor_one_winner` | 16+16 同时请求：1×201、31×409 `resource_conflict`、只扣一次、另一台无单 | starter 无转子占用 → 多成功，失败；只按仪器加锁、转子无数据库冲突兜底的缺陷失败 |
| 并发：32 路同时接受同一个 offered 候补仅 1 成功 | `tests/test_concurrency.py::test_concurrency_32_waitlist_accept_one_winner` | 32 个会话同时 accept：1×201、31×409（`not_offered`/`offer_expired`）、只扣一次、只生成一条预约、条目 accepted 且指向赢家预约 | starter 404 失败；未锁条目/未检查状态/并发双扣款或超卖缺陷失败 |
| UI：登录、类别筛选、详情必需转子、选择转子成套预约、quote 与逐段账单、取消退款 | `tests/test_ui.py::test_ui_login_category_filter_and_package_booking_bill` | 按第 4 节 testid/label 可完成；quote=3 单位总价；预约行 2 段账单含金额与半小时数；取消后显示“已取消”、退款文案与金额、取消按钮消失 | starter 无新前端 → 失败；UI 缺 testid、未显示账单/倒计时、错误未用 alert 等缺陷失败 |
| UI：负责人授权/充值/撤销、余额显示、普通成员只读 | `tests/test_ui.py::test_ui_team_leader_authorization_topup_and_member_readonly` | 负责人经 UI 授权成功并显示起止；充值后余额增加；撤销后行消失；成员无负责人控件且只看本人行 | starter 无 /team → 失败；权限 UI 泄漏、余额不刷新等缺陷失败 |
| UI：候补倒计时每秒递减、接受、取消、错误 role=alert 含服务端 message | `tests/test_ui.py::test_ui_waitlist_countdown_accept_cancel_and_error_message` | `offer-countdown` 为 mm:ss 且 1.3 秒后严格变小；接受后显示“已接受”且预约出现在我的预约；取消后显示“已取消”；缺转子提交时 `role=alert[data-testid=error-message]` 含服务端 message | starter 无候补页面 → 失败；倒计时不走、未用 alert、接受不生成预约等缺陷失败 |
| UI：邀约过期后不再显示有效邀约 | `tests/test_ui.py::test_ui_waitlist_offer_expires_and_hides_valid_offer` | 到期刷新后行显示“已过期”，`waitlist-offer`/接受按钮不可见，后端条目 expired；TTL>180 秒显式 skip | starter 无候补页面 → 失败；过期后仍显示可接受邀约的缺陷失败 |
| UI：1280×800 与 390×844 四主页面无横向滚动、登录/筛选/预约链接 Tab 可达且焦点可见 | `tests/test_ui.py::test_ui_responsive_no_horizontal_scroll_and_tab_reachability` | 两个视口 `scrollWidth<=clientWidth`；截图文件名带视口；Tab 依次到达登录三项、类别/最低价/最高价/筛选、卡片内“预约”，计算样式有可见 focus 轮廓/阴影 | starter 无新前端 → 失败；移动端横向溢出、不可 Tab、焦点不可见等缺陷失败 |

补充覆盖说明：

- “数据库 GiST 排他约束兜底”只能通过黑盒并发与 409 行为观察（上述 3 个并发用例 + 多个冲突用例覆盖）；verifier 不读取 DDL，也不以实现方式断言约束类型。
- “旧库升级路径/迁移兼容旧预约与保养”需要独立数据库与迁移执行环境，不属于本黑盒 HTTP 套件；由 AC2 环境复现流程（集成者/复核者）验证。C4 的 v1 价目迁移可见结果由 `test_price_versions_seed_migration_and_public_history` 覆盖。
- `starter/backend/tests/test_legacy.py` 在作者编写时不存在；verifier 的旧功能回归是依据 TASK 第 2 节独立重写，不是复制 starter 测试。
- 实跑结果（通过/失败/跳过）由集成者在 `docs/evidence/ac3/` 留存；作者交付时服务尚未连通，未伪造任何实跑证据。

## 已知假设与风险（供复核者核对）

1. 仪器详情公开暴露必需转子（含 id）是 C2 前端与 API 的必然要求；TASK 初稿未规定字段名，最终版已规定 `required_rotors`。`verifier/conftest.py::Actor.rotor_ids` 仍用递归兼容提取；字段名本身的直接断言未纳入 API 用例（独立复核列为残余缺口）。若参考解使用完全不同的结构且不含 `ROT-` 编码对象或 rotor 列表键，需调整该提取器（不改变契约断言）。
2. 旧功能价格带断言依赖本 verifier 只改 BAL-01 且其小时价始终在 `[1500,5000]` 之外；若其他实现/Mutant 运行器在共享库上额外修改 MIC/SPEC/CENT 价格，需要全新数据库，不得复用被修改的库。
3. 过期用例与 UI 倒计时/过期用例需要服务端 TTL 足够短（推荐 20 秒，`WAITLIST_OFFER_TTL_SECONDS=20`，verifier 侧 `LABSLOT_OFFER_TTL_SECONDS=20`）；TTL>180 秒时这些用例显式 skip，不算通过。
4. 并发用例复用同一登录会话的 32 个独立 httpx.Client（同一 Cookie、独立连接），以降低登录开销；并发争用发生在服务端同一用户/同一资源上，符合 TASK 的并发语义。
5. 取消接口成功状态码未在 TASK 固定，verifier 接受 200 或 201；删除候补接受 200 或 204；充值接受 200 或 201；保养接受 200 或 201。
6. TASK 未规定 `role` 非管理员的具体字符串，旧功能测试只断言其存在且不等于 `admin`。
7. 修改记录/复核记录中的结论仅由复核者在 `REVIEW.md` 签署；作者不在本文件或任何位置代签。

## 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-12-28 | delivery-8248/verifier-author | 初稿：46 个 API 用例（旧功能 7、C1 8、C2 7、C3 13、C4 8、并发 3）+ 5 个 UI 用例；实现 conftest、checks 骨架与检查器；当时服务未连通，仅完成 py_compile 与 pytest --collect-only（51 collected）。 |
| v0.2 | 2026-12-29 | delivery-8248（集成实跑修订） | 真实参考服务实跑后发现 3 处测试自身缺陷并修正：① test_c1_team.py 中“负责人免授权”用例原选了与同测试已有有效预约重叠的窗口，改为不相邻冲突的 [12:30,13:00)；② test_ui.py 类别筛选兼容原生 select 与文本输入两种 TASK 未限定形态的控件；③ 候补接受后导航链接改为按精确名称匹配，避免与页面内容链接重名。仅修正测试逻辑，未降低 TASK 断言强度；独立复核与最终结论见 verifier/REVIEW.md。 |
| v0.3 | 2026-12-29 | delivery-8248（变异测试驱动的集成修订） | AC4 首轮实跑发现 m1/m2 存活后增强黑盒用例：① 伪造身份用例新增 role 声称 leader 且带 team_id/authorized_until 的团队预约请求（仍须 403）；② 32 路同仪器并发改用两名不同付款人（chen.yu 与 wang.fang）并在爆发前预热连接池，避免单一付款人余额行锁掩盖“应用层先查后插”的竞态。未改 TASK 契约、未降低其它断言；复测 m1/m2 均被同一 verifier 拒绝。 |

复核结论由未参与编写的复核者另行签署于 `verifier/REVIEW.md`；作者不在该文件代签。
