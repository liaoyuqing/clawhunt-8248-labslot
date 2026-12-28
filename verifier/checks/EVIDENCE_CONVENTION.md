# AC3 / AC4 证据约定（集成者与复核者阅读）

`checks/ac3_assurance.py` 只读取证据并核对声明，不生成、不修改证据。实测证据必须由集成者运行真实服务与真实测试后落盘。

## 1. 推荐运行方式

准备工作：PostgreSQL 16 + 真实服务（`python -m app.bootstrap` 后 `uvicorn app.main:app`）。TASK 规定的**服务端**环境变量是 `WAITLIST_OFFER_TTL_SECONDS`，启动服务时设为 20；**verifier 侧**同时导出 `LABSLOT_OFFER_TTL_SECONDS=20`（verifier 自用变量，仅用于断言 offered_at → offer_expires_at 的 TTL 精确等于配置值；未设置时只断言 TTL 为正）。TTL 若过长（>180 秒），两个 live expiry 用例会 skip，AC3 会因存在 skip 而不通过。

在 `repo/verifier/` 下执行（示例使用 venv 的 pytest；证据目录可自定义，必须位于 `repo/docs/evidence/ac3`）：

```
$env:LABSLOT_BASE_URL = "http://host.docker.internal:8000"
$env:LABSLOT_OFFER_TTL_SECONDS = "20"
$env:LABSLOT_EVIDENCE_DIR = "<repo>/docs/evidence/ac3/ui"
python -m pytest tests --ignore=tests/test_ui.py -v  > ..\docs\evidence\ac3\api_pytest.log  2>&1
python -m pytest tests/test_concurrency.py -v          > ..\docs\evidence\ac3\concurrency.log 2>&1
$env:LABSLOT_UI = "1"
python -m pytest tests/test_ui.py -v                   > ..\docs\evidence\ac3\ui_pytest.log   2>&1
```

API 套件与 UI 套件不得有 failed / error / skipped；`concurrency.log` 必须是 `test_concurrency.py` 的实测输出（`-v` 下含 3 个用例名）。

## 2. `docs/evidence/ac3/summary.json` 契约

```json
{
  "schema": "labslot-ac3-evidence/v1",
  "generated_at": "2026-12-28T16:00:00Z",
  "base_url": "http://host.docker.internal:8000",
  "offer_ttl_seconds": 20,
  "pytest": {
    "api": {"log": "api_pytest.log", "exit_code": 0, "passed": 46, "failed": 0, "skipped": 0, "total": 46},
    "ui":  {"log": "ui_pytest.log",  "exit_code": 0, "passed": 5,  "failed": 0, "skipped": 0, "total": 5}
  },
  "concurrency": {"log": "concurrency.log", "workers": 32, "runs": 3, "all_passed": true},
  "ui": {
    "enabled": true,
    "viewports": ["1280x800", "390x844"],
    "screenshots": ["ui/login-1280x800.png", "ui/login-390x844.png"]
  }
}
```

规则：
- `total = passed + failed + skipped`，必须等于当前 `verifier/tests` 中静态 `def test_` 数量（API = 除 `test_ui.py` 外的 46 个；UI = 5 个；并发 = 3 个，由检查器实时统计）。不差一、无 skip。
- 每个 log 的路径相对 `docs/evidence/ac3`，必须存在；检查器从 pytest 输出末行解析 `passed/failed/skipped/error` 并与声明逐项核对。
- `concurrency.workers` 必须为 32；`runs >= 3`；log 中必须出现 `test_concurrency.py` 的全部用例名。
- `ui.screenshots` 必须与 `docs/evidence/ac3/ui/` 下实际文件的相对路径集合完全一致（相对 ac3 目录，如 `ui/name-1280x800.png`）；每个文件名都含视口尺寸（如 `1280x800`、`390x844`），且 `ui.screenshots` 两个视口都至少一张。
- `ui.enabled` 必须为 true；`offer_ttl_seconds` 必须是实际启动服务时使用的正整数 TTL（与 `LABSLOT_OFFER_TTL_SECONDS` 一致）。

## 3. 独立记录

- `verifier/AUTHORSHIP.md`：作者填写；必须含“独立设计声明”“设计输入”“用例矩阵”“修订记录”，且作者字段 `作者：...` 存在。
- `verifier/REVIEW.md`：由未参与编写的复核者填写；必须含 `复核人：...`、`复核日期：YYYY-MM-DD`、`结论：... PASS ...`、“独立性声明”“复核范围”“复核记录”小节，全文不得残留未完成的标记词；复核人必须与作者不同。
- 作者不得自行填写 REVIEW.md。

## 4. 检查器

```
python verifier/checks/ac3_assurance.py       # AC3 PASS / FAIL，退出码 0/1
python verifier/checks/ac1_packet.py          # AC1 PASS / FAIL，退出码 0/1
python verifier/checks/ac5_provenance.py      # AC5 PASS / FAIL，退出码 0/1
```

`checks/ac4_discrimination.py` 只是接口骨架：实际变体运行器由集成者用 `scripts/` 下的变体运行器实现并接入。
