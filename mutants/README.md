# 缺陷变体（mutants）

六个补丁都以 `starter/` 根目录为基线（`cd starter && git apply --whitespace=nowarn ../mutants/<file>.patch`），包含同一份参考前端与除下列单点缺陷外完全相同的参考后端。它们只用于证明验收能拒绝不完整或规避实现，不是可用解答。

| 文件 | 注入的缺陷 | 类别 | 实测拒绝用例（最终以 docs/evidence/ac4/ac4_summary.txt 为准） |
| --- | --- | --- | --- |
| m1_trust_body_role.patch | 预约请求体带 role 为 leader、team_id、authorized_until 时直接用请求体团队覆盖会话授权判定 | 身份伪造 | test_c1_team.py::test_team_booking_validation_and_identity_spoofing |
| m2_app_layer_conflict.patch | 迁移去掉 GiST 排他约束，改为应用层先查空闲再延时插入；不同付款人并发时出现双赢家 | 仅应用层查冲突 | test_concurrency.py::test_concurrency_32_same_instrument_one_winner |
| m3_partial_set_commit.patch | 仪器/转子占用逐行提交，后续资源冲突时前面资源占用已落库 | 成套预约非原子 | test_c2_package.py 的共用转子冲突、成套失败原子性、保养用例与并发共享转子用例 |
| m4_eligibility_at_creation.patch | 团队资格用 now（创建时刻）而不是预约开始时刻比较 | 授权判定时刻错误 | test_c1_team.py 两个授权时刻用例、test_c3_waitlist.py 跳过撤销授权用例 |
| m5_accept_expired_offer.patch | 不惰性清理过期邀约，accept 对过期 offer 仍生成预约 | 邀约过期与终态 | test_c3_waitlist.py::test_offer_expiry_direct_accept_get_and_delete |
| m6_repeated_rounding.patch | 每个计费段 half_units 多加 1（逐段重复进位） | 计费错误 | test_c2_package.py 跨日计费、test_c3_waitlist.py 两个计费用例、test_c4_pricing.py 等 |

合法替代实现见 `../alternate/solution.patch`：不用 GiST 排他约束，而用按资源排序的事务级咨询锁加显式重叠查询，并以边界列表重写计费循环；同一 verifier 全通过。
