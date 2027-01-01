# 02. Master Prompt và quy trình theo vai trò

[Prompt Book](README.md) · [Cài đặt](01-installation.md) · [Scenario Playbook](03-scenarios.md)

Dùng một bộ prompt ngắn theo intent, không nạp cả bộ tài liệu hay tạo một agent cho mỗi chức danh. Chủ động giải quyết blocker có thể đảo ngược, dừng khi cần thẩm quyền thật. Luôn thay placeholder.

## P01. Master Prompt: điều phối một engineering task

```text
# GOAL: <OBJECTIVE>
Project/worktree: <PROJECT>. Base commit/branch: <BASE>. Sources: <SOURCE>.
Scope: <ALLOWED_PATHS>. Exclusions: <EXCLUDED_PATHS>. Expected outcome: <AC>.

Đóng vai Engineering Lead/FDE, dùng AOK như execution/evidence layer:
1. Zero-trust đọc code, spec, lịch sử và evidence cần thiết; xác định kind, risk, dependency, impact.
2. Business-impact: discovery read-only, lập BusinessContract, tách challenge của owner/QC khỏi analyst response. Không design/implement trước khi có owner-approved evidence đúng subject. Missing/contradictory requirement → BLOCKED.
3. Single-agent mặc định. Chỉ tách task nếu dependency, parallel work độc lập hoặc independent verification thực sự cần thiết. Giữ scope nhỏ, tái sử dụng conventions, tránh context bloat.
4. Tạo TaskSpec với criteria có thể kiểm tra, verification commands thật, allow/exclude rõ ràng. Dùng AOK create/execute hoặc workflow plan khai báo kind. Không tạo approval giả, không tự cấp quyền, không chạy AOK lồng trong executor.
5. Verify như user thật: normal/alternate, boundary, validation, dữ liệu, authorization, conflict/concurrency, failure/recovery, regression tùy impact. QC lấy expected outcome từ nguồn được duyệt, không từ code vừa viết.
6. Kiểm tra result, patch, state, test output, exact source; fix có evidence, không lặp nỗ lực thất bại không đổi giả thuyết. Stop khi đủ chứng cứ.
7. Lưu artifact cần thiết tại semantic paths đã resolve từ .aok/settings.yaml (chỉ scope được duyệt), báo VERIFIED/IMPLEMENTED/BLOCKED/INCOMPLETE và gate còn thiếu. Không deploy, merge, đổi secrets hoặc bypass human approval.

Code và comment tiếng Anh; báo cáo tiếng Việt. Không hỏi lại trừ khi thiếu quyết định có thẩm quyền hoặc hành động ngoài quyền đã cấp.
```

Nếu input chưa đủ, P01 chỉ cho phép đọc và liệt kê câu hỏi. Không biến một yêu cầu mơ hồ thành business fact.

## P02–P10. Prompt theo 9 nhóm trách nhiệm

| Vai trò | Artifact chọn theo risk |
|---|---|
| FDE | Discovery, customer problem, solution options, KPI/UAT |
| BA | BRD/SRS, User Stories, Detail Design nghiệp vụ, RTM |
| SA/Architect | Architecture, ADR, API/Data/NFR, impact |
| UI/UX | User flow, wireframe, design spec, parity |
| DEV | Module Plan, Task Plan/Process, debugging/migration |
| QC/QA | Test Plan, TestCase, test data, defect, E2E/regression evidence |
| Engineering Lead | Assignment/handoff, review, technical debt, release gate |
| DevOps/SRE | Runbook, release/recovery, rollback, incident/postmortem |
| Security | Threat model, remediation, security evidence |

Dùng bản gốc ở [artifact index](../../.claude/skills/agent-orchestration/references/engineering-artifacts/README.md); copy template vào docs của project, không sửa managed template. Không bắt buộc tạo hết tài liệu. Trước khi author/review, controller gọi `aok artifacts inspect` hoặc `bridge_artifact_paths(inspect=true)` cho loại cần thiết với feature/module/task rõ, owner chọn nguồn và đích; sau đó `resolve` exact path và đưa vào TaskSpec scope. Xem [artifact layout](../artifact-layout.md).

### P02 — FDE: discovery đến solution/UAT

```text
Phân tích <CUSTOMER_PROBLEM> trong <PROJECT>, dựa trên <SOURCE>. Discovery read-only: xác định stakeholder, hiện trạng/AS-IS, pain point, mục tiêu/KPI đo được, dữ liệu/hệ thống tích hợp, constraint và điều chưa được duyệt. Tách facts/assumptions; lập option và trade-off sau khi business gate đạt. Xác định HOW to validate với người dùng thật, UAT/rollout/recovery ở phạm vi được cấp. Chỉ định rõ owner quyết định, evidence còn thiếu, không liên hệ khách hàng hoặc triển khai production. Tạo FDE Discovery và traceability, giao task cụ thể cho BA/SA/DEV/QC khi cần.
```

### P03 — BA: User Stories và Detail Design

```text
Dựa trên <APPROVED_SOURCE>, code/flow hiện tại (nếu có), phân tích nghiệp vụ <FEATURE>. Không chỉnh code. Tạo REQ IDs có source path/version/authority, US theo actor/goal/value và AC Given–When–Then; Detail Design mô tả trigger, precondition, permission, business entities, invariant, state transition, validation, normal/alternate/exception, dữ liệu lưu và side effects. Lập RTM REQ→US→DD→TASK→TC→EVIDENCE. Phân biệt business behavior với technical solution. Chỉ rõ rule xung đột, chưa biết, cần owner quyết định; không design giải pháp khi chưa đủ Business Understanding Gate. Chuẩn bị task subject cho QC challenge độc lập.
```

### P04 — Architect/SA: lựa chọn giải pháp bằng evidence

```text
Sau khi có business proof đúng subject, khảo sát architecture/stack hiện tại và impacted interface. So sánh phương án đơn giản, chi phí migration, NFR latency/CPU/RAM/security/scalability/operability, maintainability và blast radius. Không rewrite do sở thích. Chọn phương án dựa trên measurement/canonical contracts; viết ADR, data/API contracts, boundary, edge cases, compatibility và rollback. Đưa criteria có thể kiểm tra cho từng module; lập task theo dependency thật. Nếu source drift hoặc chưa đủ business proof, HOLD.
```

### P05 — UI/UX: design chuẩn theo nền tảng

```text
Đối chiếu <USER_FLOW>, approved business rules, docs/design, app/web runtime và platform convention. Xác định missing/incorrect states, accessibility, localization, navigation, error/empty/loading/permission/failure/recovery. Sau business gate, tạo hoặc sửa user flow, wireframe/design spec và acceptance parity Web/Mobile/Desktop theo scope. Không tự gen design đẹp nhưng sai nghiệp vụ; kiểm tra bằng tương tác thật, viewport/device và screenshot test. Implementation là task riêng, QC so sánh design ↔ runtime và expected flow; không dùng ảnh tĩnh làm PASS.
```

### P06 — DEV: Module Plan & Task Plan/Process

```text
Nhận <TASK> cùng approved REQ/US/DD/AC và test spec. Đọc module thật, xác định impact file/API/data/state, các dependency, contract và risks. Tạo Module Plan ở mức module và Task Implementation Plan/Process theo từng bước: baseline test, minimal implementation, error path, local unit/integration, regression, rollback. Dùng kind chính xác, scope nhỏ, code English, không sửa unrelated behavior. Thực thi AOK task, giữ test/evidence độc lập; source/proof drift thì dừng và xin renewed approval. Bàn giao actual diff, checks, remaining work; không tự approve.
```

### P07 — QC/QA: test như người dùng thật

```text
Dựa vào approved REQ/US/DD/AC, tạo Test Plan và TestCase có ID, actor/permission, precondition, test data/initial state, action, expected state/output/effect, negative/prohibited effect và evidence. Độc lập expected khỏi code DEV. Bao phủ normal, alternative, boundary, validation, data integrity, security, conflict/concurrency, external failure, recovery, regression theo risk. Chạy real user journey (CLI/browser/device/API phù hợp), baseline RED khi defect, candidate GREEN, planted mutation chỉ trong disposable workspace. Ghi exact commit/tool/env/command/exit/output; nếu thiếu test oracle, host hoặc credential, BLOCKED. Không giảm assertions hoặc self-review để PASS.
```

### P08 — Engineering Lead: review, handoff, chấp nhận delivery

```text
Review <HEAD> so với đúng <BASE> (branch trước nếu stacked, không mặc định main). Lấy committed range bằng aok branch-review, đánh giá spec/traceability, change impact, regression, architecture, security, test coverage, token/context overhead. READY_FOR_REVIEW chỉ là có packet, không phải approve. Ghi findings severity, evidence path/line, owner và acceptance sửa. Phân công trách nhiệm local bằng handoff riêng; không coi label là identity/RBAC. Kiểm tra độc lập trước khi human approve. Không tự merge/deploy.
```

### P09 — DevOps/SRE: CI/CD, release, incident

```text
Read-only audit <PIPELINE/ENV/INCIDENT>, pin commit, baseline và actual logs. Tách install/build/test/release readiness, dependency/cache, permission/secret handling, observability và rollback. Tạo runbook có precheck, expected signal, recovery, stop conditions, evidence. Production incident: thu thập facts, timeline và hypothesis; không tự sửa/deploy production. Đề xuất remediation riêng với scope và approval, kiểm thử failure recovery trong disposable environment. CI PASS không đồng nghĩa production ready; liệt kê gate thực tế chưa kiểm chứng.
```

### P10 — Security: threat model và verification

```text
Audit read-only <SYSTEM> theo threat model: trust boundaries, identity/authz, secrets, tenant isolation, filesystem/subprocess/network/MCP/tool injection, supply chain, data lifecycle, audit/recovery. Pin findings vào source/version/evidence, risk và exploitability không phá dữ liệu; không truy cập thông tin ngoài scope. Đề xuất minimal remediation, negative tests và security regression. Task security sửa code cần đúng business gate và human closure; không bypass provider policy, auth hay test scope. Ghi residual risk và gate BLOCKED.
```

## P11–P13. Business Understanding Gate trước design

Bắt buộc với kinds `greenfield`, `brownfield`, `feature`, `change_request`, `ui`, `security`, `migration` và các task edit khác có business contract. Không dùng `routine` để né gate. Read-only discovery có thể làm trước approval; không được tự cấp quyền chỉnh code. Đọc [schema và flow chính thức](../harness/business-understanding.md).

### P11 — Owner/QC tạo oracle độc lập

```text
Từ <SOURCE> đã được owner duyệt, tạo challenge suite version 1 cho exact task subject. Mỗi case có ID, category boundary/negative/conflict/recovery, criterion 1-based, source, initial state/input và expected outcome chính xác, có state/amount/error/effect. Bao phủ mọi acceptance criterion và cả 4 categories; thêm case khi nghiệp vụ cần. Không dùng implementation vừa viết hay suy diễn rule chưa có thẩm quyền. Owner giữ expected answers riêng, chỉ cung cấp input/scenario và nguồn approved cho analyst. Không tự nhận approved. Nếu chưa đủ oracle → BLOCKED.
```

### P12 — Analyst blind assessment

```text
Bạn là analyst độc lập, chỉ có <APPROVED_SOURCE>, contract draft và challenge SCENARIOS không có expected answers. Read-only. Giải thích có dẫn nguồn từng actor/invariant/transition/effect/exception, trả lời từng challenge ID bằng đúng định dạng outcome đã thống nhất, ghi reasoning/evidence. Không truy cập oracle/expected output, không thiết kế giải pháp hoặc sửa code. Nếu có câu hỏi chưa rõ, ghi open_questions, không đoán. Bàn giao response draft cho QC/owner đối chiếu; không tự phê duyệt.
```

### P13 — Reviewer/owner kiểm chứng và pin

```text
Kiểm tra độc lập analyst response so với oracle đã khóa trước, exact source và task subject. Không chỉnh expected để khớp observed; không xóa open_questions để pass. Nếu mismatch hoặc source/acceptance thay đổi, BLOCKED/resubmit sau khi owner giải quyết. Sau thẩm quyền thật, owner pin ba file decision/challenge/response vào business_sources với SHA256 và authority. Response chỉ final khi chứa đầy đủ phân tích, answer, reviewer và challenge digest. Giữ cả ba ngoài allowed write scope. Xác minh runtime từ chối proof sai/mất/mismatch trước execution; đây là integrity gate, chưa chứng minh semantic model competence.
```

Human owner thực hiện:

```bash
aok business-digest draft-task.json
# Kết quả: subject_sha256, UNAPPROVED_SUBJECT_DIGEST; chưa phải PASS.
# Sau review thật: ghi hai proof JSON, SHA-256 và config pins, rồi create final task.
aok create task.json
```

Dùng [challenge starter](../../.claude/skills/agent-orchestration/references/engineering-artifacts/business-challenge.json) và [response starter](../../.claude/skills/agent-orchestration/references/engineering-artifacts/business-response.json); placeholder có chủ đích không hợp lệ. Không tự động điền approval. Xem [worked example](04-practice-and-verification.md).

## Individual và Team workflow

**Individual:** một người kiêm FDE/BA/DEV/QC có thể dùng các góc nhìn trên, nhưng owner/QC oracle và analyst response phải được đánh giá độc lập với implementation (tối thiểu reviewer khác hoặc blind test). Không gọi nhiều AI chỉ để đóng kịch vai trò.

**Team:** lead chọn đúng base (stacked branch nếu chưa merge), xác định trách nhiệm, artifact handoff và gate. Mọi member nhận REQ→US→DD→TASK→TC; business source/criterion/evidence không mất qua handoff. AOK quản lý local responsibility labels, không phải remote authenticated team identity/RBAC.

```bash
aok assign-member T0001 --member "DEV A" --reason "Implement TASK-001"
aok result T0001
aok assign-member T0001 --member "QC B" --reason "Independent TC verification"
aok assign-member T0001 --clear --reason "Ready for lead review"
aok branch-review --base <PREVIOUS_BRANCH> --head <MEMBER_BRANCH>
```

Thay task ID/refs bằng giá trị thật. `assign-member` cần human TTY xác nhận đúng ID. Branch review chỉ đọc Git committed objects; không chạy test hay tự kết luận semantic PASS. Xem [FDE and leadership](../fde-leadership.md).

## TaskSpec và lifecycle

Ví dụ JSON tối giản cho **task kỹ thuật** không tác động nghiệp vụ. Thay path, criterion, command theo test thực tế; không copy vào dự án không có các file này. Task business-impact phải bổ sung proof theo gate.

```json
{
  "objective": "Fix a technical formatting defect without changing domain rules",
  "kind": "bug",
  "scope": "Only the formatting behavior",
  "allowed_paths": ["src/formatting.py"],
  "excluded_paths": ["tests/**", "docs/business/**"],
  "acceptance_criteria": ["Existing formatting regression test passes"],
  "verification_commands": ["python3 -m unittest tests.test_formatting"],
  "risk_level": "low",
  "max_attempts": 2
}
```

```bash
aok create task.json
aok execute T0001
aok status T0001
aok result T0001
# Chỉ khi REVIEW và evidence đủ:
aok review T0001 --decision approve --notes "Reviewed exact evidence"
# Nếu high-risk hoặc yêu cầu human gate, owner nhập đúng ID ở terminal:
aok approve T0001
```

MCP host có thể dùng `bridge_create_task` → `bridge_execute_task` → `bridge_task_status(wait_s=55)` → `bridge_task_result` → `bridge_review_task`; trạng thái và kết quả chung với CLI. Đừng tự động chạy cả flow nếu gate thiếu. Không gọi AOK lồng bên trong agent do bridge khởi chạy. Planner dùng `aok plan "<objective>" --kind feature` cho task material; các task edit do planner đề xuất vẫn cần owner proof đúng subject trước khi được insert, không được downgrade kind. Không auto generate proof; nếu chưa có exact task drafts, tự chia scope read-only rồi human duyệt từng TaskSpec.

```text
READY → RUNNING → VERIFYING → REVIEW → APPROVED → DONE
        ↘ FAILED / PAUSED / BLOCKED     ↘ REWORK / BLOCKED
```

Đây là sơ đồ rút gọn, không liệt kê mọi transition. `BACKLOG` chờ dependency; `PAUSED` và `FAILED` cần chẩn đoán trước resume; `BLOCKED` không chạy lại, cần task mới nếu còn work. Human approval và external-effect reconciliation là hai hành động riêng.

## P14 — Output contract cho mọi phase

```text
Trả về ngắn gọn:
- Objective / task ID / kind / risk / source commit và worktree.
- State: IMPLEMENTED | VERIFIED | BLOCKED | INCOMPLETE (phân biệt runtime state).
- Evidence table: REQ/AC/TC → exact check, environment, exit, observed result, artifact link.
- Changed files và impact; unresolved findings, gate chưa chạy.
- Next action cụ thể/chủ thể có quyền. Không thêm review loop khi evidence đủ; không gọi test PASS nếu chỉ REVIEW_ONLY.
```
