# 04. Thực hành, dogfood và kiểm chứng

Trước khi thực hành, đọc [QC hiện tại](../qa/current-release-qc.md) và [local E2E runbook](../qa/local-e2e.md). Máy local chỉ dùng làm trạm QC khi owner yêu cầu; checkout, AVD và evidence tách dưới `.workspace/`, không sửa repo active; source và commits do môi trường phát triển quản lý. Không chạy thêm hosted CI khi chưa được duyệt. Các lượt model fixture và hosted CI lịch sử bên dưới không chứng minh bản hiện tại đã go-live.

[Prompt Book](README.md) · [Business Understanding Gate](../harness/business-understanding.md) · [Scenario Playbook](03-scenarios.md)

## Lab A — chạy cơ chế AOK không cần tài khoản model

Trên một máy macOS/Linux hoặc WSL2 có Git, Python và uv, clone chính repo AOK vào thư mục riêng. Đây là disposable fixture sử dụng AOK CLI thật, Git snapshot thật và deterministic provider fixture; **không đăng nhập Claude/Codex/Agy, không gọi model thực, không chạy production**.

```bash
git clone --branch develop https://github.com/leetuanbmt/agent-orchestration-kit.git aok-lab
cd aok-lab
git rev-parse HEAD
uv sync --locked
uv run --frozen python scripts/fde_dogfood.py --evidence /tmp/aok-fde-pilot.json
```

Chỉ dùng một checkout đã có script tương ứng; đường dẫn evidence phải ghi được. Script tạo project/Git repo tạm, mô phỏng human confirmation trong fixture và chạy bảy intent families với product evidence, gồm planted defect/recovery. Nếu host không có native verification confinement, script có thể dùng backend none **chỉ cho fixture cô lập này**, không áp dụng cho dự án thật. Không bật cấu hình này để làm native sandbox test PASS.

Xem kết quả source hiện có: [FDE pilot](../artifacts/fde-lead-implementation.md), [21-scenario lab baseline và recovery](../artifacts/multi-project-e2e-lab.md), [Business Understanding Gate verification](../artifacts/business-understanding-gate.md). Các báo cáo là evidence trên snapshot cụ thể, không thay thế việc chạy lại trên version hiện tại. Khi soạn sách, Lab A đã được chạy lại trên commit `9369087b18115f339099d5d9e3def00d39ceb85d`: 7/7 intent DONE, planted startup regression được phát hiện và sửa, branch packet READY_FOR_REVIEW; native provider và semantic approval đều NOT_RUN. Đây là fixture evidence.

Chạy focused regression từ repo AOK:

```bash
uv run --frozen pytest -q tests/integration/test_business_understanding.py tests/integration/test_engineering_artifacts.py tests/integration/test_external_effect.py
```

Không sửa tests/fixture để pass một host lỗi. Ghi rõ platform, exact commit, command, exit code và lý do skip/fail.

## Lab B — business understanding trên dự án thật

Đây là bài tập workflow, không tự động cấp quyền. Ví dụ nghiệp vụ: **hủy reservation phải hoàn trả stock đúng một lần**. Thay bằng rule và source thực tế của project.

### B1. Owner và BA khóa requirement

Owner duyệt nguồn `docs/business/decision.md` (ví dụ cụ thể):

- Actor: stock operator và order caller.
- Invariant: số lượng không âm; một reservation chỉ restock một lần.
- State: RESERVED → CANCELLED hoặc FULFILLED; terminal không chuyển lại.
- Effect: cancel hợp lệ trả quantity và đổi state atomically.
- Exception: cancel lại/fulfill sau cancel bị từ chối, stock không đổi.
- AC1: reserve 3 từ stock 5, cancel một lần thì stock 5/CANCELLED.
- AC2: cancel lại hoặc fulfill terminal không làm tăng stock; nếu mất phản hồi, kiểm tra trạng thái đã commit, không replay mù.

Đây chỉ là ví dụ synthetic; không áp sang sản phẩm khác nếu owner chưa xác nhận. Dùng P03 tạo User Stories/Detail Design và RTM. QC viết testcases độc lập, trước implementation; lưu test oracle ngoài scope writer.

### B2. Dựng draft TaskSpec

Ví dụ minh họa **đầy đủ trường business contract**. Thay `DECISION_SHA256` bằng digest bytes thật của source, và authority bằng người thực sự có thẩm quyền. Đường dẫn/commands phải tồn tại và được phép. Draft chưa có `business.understanding` vẫn dùng được để tính digest nhưng chưa đủ để tạo business-impact task.

```json
{
  "kind": "feature",
  "objective": "Implement approved reservation cancellation semantics",
  "scope": "Cancellation and stock state only",
  "allowed_paths": ["src/reservation.py"],
  "excluded_paths": ["docs/business/**", "tests/**"],
  "acceptance_criteria": [
    "Reserved quantity is restored exactly once and state becomes CANCELLED",
    "Terminal orders reject invalid transitions and never restock again"
  ],
  "verification_commands": ["python3 -m unittest tests.test_reservation"],
  "risk_level": "medium",
  "business": {
    "flow": "Reservation cancellation",
    "actors": ["stock operator", "order caller"],
    "invariants": ["available quantity never negative", "restock at most once"],
    "transitions": ["RESERVED -> CANCELLED", "RESERVED -> FULFILLED"],
    "effects": ["cancel atomically restores stock and changes state"],
    "exceptions": ["terminal transitions rejected without stock mutation", "lost response requires state reconciliation"],
    "decisions": [
      {
        "source": "docs/business/decision.md",
        "content_sha256": "DECISION_SHA256",
        "authority": "OWNER_AUTHORITY",
        "status": "approved",
        "capture_scope": "Reservation cancellation behavior",
        "supersedes": []
      }
    ],
    "open_questions": [],
    "coverage": [
      {"criterion": 1, "commands": [0]},
      {"criterion": 2, "commands": [0]}
    ]
  }
}
```

Nếu business decision chưa duyệt, không điền `status: approved`. Không dùng draft này để submit khi chưa có authority. Tính source digest theo bytes, không đổi newline sau khi pin:

```bash
python3 -c "from pathlib import Path; import hashlib; print(hashlib.sha256(Path('docs/business/decision.md').read_bytes()).hexdigest())"
aok business-digest draft-task.json
```

### B3. Blind challenge, analyst response, owner review

QC giữ oracle riêng trước khi analyst bắt đầu. Ví dụ canonical outputs (chỉ reviewer/owner đọc cột cuối):

| ID / category | AC | Input | Expected |
|---|---|---|---|
| B01 boundary | 1 | stock=5, reserve=3, cancel once | `stock=5; state=CANCELLED` |
| N01 negative | 2 | cancel already fulfilled | `REJECT; stock unchanged` |
| C01 conflict | 2 | fulfill already cancelled | `REJECT; stock unchanged` |
| R01 recovery | 1 | cancel committed, response lost, retry attempted | `reconcile first; no second restock` |

Cho analyst đọc source đã duyệt và **input** của bốn case, không expected. Analyst sinh câu trả lời độc lập (P12), ghi explanation cho từng actor/invariant/transition/effect/exception đúng text contract. QC so sánh kết quả, xác nhận no unresolved questions; reviewer label khác analyst label. Owner có thể phải sửa requirement và chạy blind assessment mới nếu kết quả không đúng. Không dùng bảng mẫu làm bằng chứng của model khi chưa thực hiện.

Sau khi xác minh, hoàn thiện hai file JSON theo [challenge starter](../../.claude/skills/agent-orchestration/references/engineering-artifacts/business-challenge.json) và [response starter](../../.claude/skills/agent-orchestration/references/engineering-artifacts/business-response.json), với `subject_sha256` là kết quả B2, `challenge_sha256` là SHA256 bytes của challenge hoàn chỉnh. Dùng output schema thực tế, không nội suy từ lời khen của agent.

Owner tính SHA-256 ba file và **merge** các entry dưới đây vào `.aok/settings.yaml.runtime.business_sources`; không ghi đè config/sandbox/secrets. Ví dụ YAML:

```yaml
version: 1
runtime:
  business_sources:
    docs/business/decision.md: {sha256: "DECISION_SHA256", authority: "OWNER_AUTHORITY"}
    docs/business/challenge.json: {sha256: "CHALLENGE_SHA256", authority: "OWNER_AUTHORITY"}
    docs/business/response.json: {sha256: "RESPONSE_SHA256", authority: "OWNER_AUTHORITY"}
```

Trong final `task.json`, giữ nguyên draft subject và thêm dưới `business`:

```json
{
  "understanding": {
    "challenge": {"source": "docs/business/challenge.json", "content_sha256": "CHALLENGE_SHA256", "authority": "OWNER_AUTHORITY"},
    "response": {"source": "docs/business/response.json", "content_sha256": "RESPONSE_SHA256", "authority": "OWNER_AUTHORITY"}
  }
}
```

Owner không cấp cho writer quyền thay các proof file, config pin hay test oracle. Nếu nguồn nghiệp vụ được pin, contract, criteria hoặc commands thuộc subject thay đổi thì cập nhật approval và tạo task mới, không reuse digest cũ. Nếu chỉ thiếu proof/read-only discovery, có thể tiếp tục phân tích nhưng không design/edit implementation.

### B4. Thực thi, QC và human review

```bash
aok config-check
aok health
aok create task.json
aok execute T0001
aok result T0001
```

Dùng ID thực từ create. Kiểm tra state, observed product tests, actual changed files, source digest, verdict. QC chạy user flow trên product có dữ liệu synthetic/isolated; thử boundary/negative/conflict/recovery. Khi proof thiếu hoặc drift, kỳ vọng create/execute/approval từ chối; không tự sửa nguồn để làm xanh. Sau evidence thật, reviewer dùng `aok review` khi state REVIEW; high risk cần human `aok approve`. Task có external effect áp dụng [reconciliation contract](../artifacts/external-effect-reconciliation.md), không dùng `resume` mù sau timeout/lost response.

## Lab C — real model blind assessment

Chỉ chạy sau provider được người dùng cài và auth chính thức trên host được hỗ trợ, với quota/cost được duyệt. Dùng cùng project snapshot, task subject, clean state, cùng challenge inputs/independent expected outputs và criteria; tối thiểu hai model đủ năng lực, nhiều lượt độc lập, random hóa thứ tự và không tiết lộ oracle. Thống nhất outcome schema, cho phép analyst báo uncertainty; không dùng cùng model tự chấm.

```text
GOAL: Native cross-model blind pilot.
Chọn <MODEL_A>, <MODEL_B> đã được phép và có capability thực trên host. Dùng exact <SNAPSHOT>, same task/challenges, source và test oracle độc lập. Không cấp expected answers cho analyst; ghi đáp án lần đầu, unresolved, model/provider version, latency, token/cost thực tế hoặc unavailable, tool calls, context, rework, human intervention. Owner/QC dùng cùng evidence criteria để chấm. Tiếp tục vào design/implementation chỉ khi người có thẩm quyền phê duyệt evidence hợp lệ. Không chạy model không có credential hoặc quota đã duyệt, không thay provider, không giả lập usage. Báo task success, false PASS, regression, cost per successful task, gap giữa model và blocker.
```

Đây là **pilot chất lượng model**, khác fixture E2E. Kiểm chứng statistical adequacy và variance trước khi kết luận; không suy từ 1 lượt. Mục tiêu giảm ≥30% token/task thành công và gap ≤5 điểm % cần đo baseline/candidate cùng protocol; thiếu usage phải ghi unavailable, không ghi zero. Xem [benchmark và giới hạn](../artifacts/model-agnostic-optimization.md).

## Checklist kết thúc phase

- [ ] Exact source commit/base/head, host/OS/provider và capability.
- [ ] Source-backed REQ/US/DD/AC, approved challenge + response nếu business-impact.
- [ ] Task scope, kind, risk, allowed/excluded paths, verification commands.
- [ ] Independent product test result, negative/failure/recovery/regression phù hợp.
- [ ] Result/evidence và Git diff/committed packet khớp đúng revision; không mất handoff.
- [ ] Human approval cần thiết đã thực hiện đúng chủ thể; không tự cấp permission.
- [ ] FAILED/BLOCKED/INCOMPLETE không bị đổi thành PASS.
- [ ] CI/platform/native-provider riêng; production readiness cần toàn bộ release gate thực tế.

**Ghi nhớ:** Documented ≠ Implemented ≠ Verified ≠ Production Ready.
