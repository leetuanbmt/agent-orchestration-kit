# AOK Prompt Book

**Hướng dẫn thực hành Agent Orchestration Kit cho FDE, Engineering Lead và đội ngũ BA/SA/DEV/QC/DevOps.** Dùng tiếng Việt cho yêu cầu và báo cáo; giữ code, identifier và comment tiếng Anh.

Áp dụng cho AOK develop với Business Understanding Gate và canonical `.aok/settings.yaml`. Phiên bản cũ dùng JSON legacy cần migrate trước khi cập nhật settings. Phiên bản trên main/release có thể khác. Trước khi copy lệnh, đối chiếu `aok --help` và capability trên máy thực tế.

## Đọc theo nhu cầu

| Chương | Nội dung |
|---|---|
| [01. Cài đặt và vận hành](01-installation.md) | macOS, Linux, Windows/WSL, Web, CLI/TUI, provider, MCP, SDK, Claude Code, Codex, Antigravity, account, upgrade/recovery |
| [02. Master Prompt và quy trình theo vai trò](02-workflow-and-roles.md) | Prompt điều phối, 9 vai trò, Business Understanding Gate, individual/team, task contract, traceability, acceptance và evidence |
| [03. Scenario Playbook](03-scenarios.md) | S01–S21: workflow sản phẩm, lỗi/recovery, concurrency, thay đổi requirement, anti-false-PASS; thêm UI/UX, review và incident/release |
| [04. Thực hành và kiểm chứng](04-practice-and-verification.md) | Quy trình local có thể tái lập, fixture vs native provider pilot, kiểm tra artifact và quality gate, checklist release |

**Nếu lần đầu dùng:** đọc 01, chạy preflight, chọn một prompt trong 02, sau đó chọn đúng scenario trong 03. Không nạp toàn bộ sách vào context của từng agent. Khi làm việc với tài liệu, dùng [cấu hình artifact layout](../artifact-layout.md) để chọn đúng đường dẫn theo project/feature/module/task; không hardcode một cây thư mục.

## Cách copy prompt

1. Thay các placeholder `<PROJECT>`, `<OBJECTIVE>`, `<SOURCE>`, `<BASE>`, `<SCOPE>` bằng thông tin thật. Không tự điền điều kiện nghiệp vụ còn thiếu bằng giả định.
2. Dán prompt vào AI host đã cấu hình AOK hoặc dùng nó để lập TaskSpec trong CLI/SDK. Kiểm tra đúng project root/worktree. Prompt không phải lệnh shell.
3. Default một executor. Chỉ lập workflow nhiều task khi có dependency/parallelism thực sự; không tạo một agent cho mỗi chức danh. Vai trò là góc nhìn trách nhiệm.
4. Với business-impact task, dùng đúng kind và hoàn tất gate owner-pinned challenge/response trước thiết kế giải pháp hoặc chỉnh code. Nếu chưa duyệt, chỉ thực hiện discovery read-only.
5. Đọc result và evidence thay vì tin báo cáo tự đánh giá. Nếu không chạy được test thật, đánh dấu BLOCKED/NOT_RUN.
6. Người có thẩm quyền thực hiện phê duyệt nhạy cảm, merge, deploy, thay đổi credential hoặc reconciliation. Không cho AI tự vượt gate.

## Chọn bề mặt sử dụng

| Nhu cầu | Entry point |
|---|---|
| Làm việc trong AI coding agent | Local stdio MCP `aok serve`, host skill/adapter đã cài đúng |
| Script, CI, thao tác trực tiếp | `aok` CLI |
| Quan sát task, trạng thái, kết quả | `aok tui`, `aok web` (localhost; observer/read-only có giới hạn) |
| Tích hợp Python | `bridge.sdk.BridgeClient` |
| Tạo User Stories, Detail Design, Task Plan, TestCase | [Engineering artifact templates](../../.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) |

Không coi AOK là dịch vụ quản lý tổ chức từ xa hay cơ chế cấp quyền production. Hỗ trợ native provider, sandbox/host và actual entitlement có giới hạn; đọc [Platform Capability](../platforms.md), [Integration exports](../integrations.md), [CLI/MCP reference](../cli-reference.md).

## Nguyên tắc kiểm chứng

- **IMPLEMENTED**: đã có thay đổi đúng scope, chưa đủ evidence.
- **VERIFIED**: hành vi cụ thể có evidence tại đúng source/test snapshot và môi trường.
- **BLOCKED**: thiếu điều kiện, thẩm quyền, tool, dependency hoặc bằng chứng; không giảm test để vượt gate.
- **INCOMPLETE**: chưa hoàn thành phạm vi yêu cầu.
- **REVIEW_ONLY**: chưa có test PASS; cần review/human closure theo policy.

[QC hiện tại](../qa/current-release-qc.md) và [local E2E](../qa/local-e2e.md) là nguồn cập nhật cho candidate hiện tại. Kết quả 21 scenario fixture và CI trước đây xác minh cơ chế orchestration/Git/product checks với các sản phẩm synthetic thật, không chứng minh model hiểu mọi nghiệp vụ. Cần blind assessment với owner độc lập và native dogfood trên host thực tế trước khi tuyên bố model quality hoặc Production Ready.
