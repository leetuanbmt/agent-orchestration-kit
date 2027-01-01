<h1 align="center">Agent Orchestration Kit (AOK)</h1>

<p align="center"><strong>Điều phối quy trình phát triển phần mềm bằng AI dựa trên bằng chứng, từ một task đến delivery phối hợp.</strong></p>

<p align="center">AOK là runtime điều phối local cho Developer, Engineering Lead và Forward Deployed Engineer (FDE). Điều phối coding agent trên dự án Git hiện có, kiểm soát phạm vi từng task và xác minh kết quả bằng kiểm tra thực tế, không cần dịch vụ điều phối hosted.</p>

<p align="center">
  <a href="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml"><img alt="Default-branch CI" src="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-blue">
  <img alt="Release channel: QC preview" src="https://img.shields.io/badge/channel-QC%20preview-orange">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center">
  <a href="#bắt-đầu-nhanh">Bắt đầu nhanh</a> ·
  <a href="#tài-liệu">Tài liệu</a> ·
  <a href="#nền-tảng-hỗ-trợ">Nền tảng</a> ·
  <a href="#sẵn-sàng-phát-hành">Sẵn sàng phát hành</a> ·
  <a href="README.md">English</a>
</p>

> **Bản QC preview, chưa phải bản production.** Candidate sản phẩm đã xác minh và merge vào `develop` ([PR #99](https://github.com/leetuanbmt/agent-orchestration-kit/pull/99)). Xem các [điều kiện phát hành](#sẵn-sàng-phát-hành) trước khi sử dụng trong môi trường enterprise.

<p align="center">
  <img src="docs/artifacts/documentation-backfill/screens/web-inbox-review.png" alt="AOK local Web workspace: review queue, task and verification evidence" width="900">
</p>

<p align="center"><em>Giao diện review Chromium chạy thực tế trên dự án fixture cô lập. <a href="docs/artifacts/documentation-backfill/README.md">Ảnh runtime và evidence</a>.</em></p>

## Tổng quan

Thông báo thành công của coding agent không chứng minh agent hiểu nghiệp vụ, sửa code đúng phạm vi hoặc đã chạy test. AOK tách hợp đồng task, thực thi, xác minh và quyết định của con người thành những bước có thể truy vết trong cùng một quy trình.

| Đối tượng | AOK hỗ trợ |
|---|---|
| FDE / Engineering Lead | Khảo sát hệ thống, lập kế hoạch delivery, đánh giá impact, phân công, review thay đổi đã commit và kiểm tra evidence |
| BA / Product | Đặc tả business rules, User Stories, Detail Design, RTM; kiểm chứng hiểu nghiệp vụ trước thiết kế |
| Developer | Lập kế hoạch và thực thi feature, bug fix, refactoring, migration đúng phạm vi |
| QC / QA | Xây dựng acceptance test độc lập, tái hiện defect, kiểm tra regression và evidence trước khi duyệt |
| DevOps / Operations | Theo dõi năng lực provider, trạng thái workflow, phục hồi lỗi và readiness; giữ quyền quyết định tác vụ nhạy cảm cho con người |

Hỗ trợ Greenfield, Brownfield, Feature/Change Request, điều tra lỗi chỉ đọc, Bug Fix, Refactoring giữ hành vi, Migration và Documentation Sync. Xem [FDE và Engineering Leadership](docs/fde-leadership.md) và [Prompt Book](docs/prompt-book/README.md). Không bắt buộc mỗi vai trò là một agent riêng; đây không phải hệ thống định danh đội nhóm từ xa.

## Tính năng chính

- **Điều phối:** lập kế hoạch theo dependency, thực thi và review bằng agent, routing theo account/quota và giới hạn số lần thử.
- **Hiểu nghiệp vụ:** nguồn yêu cầu do owner xác nhận và evidence thử thách độc lập trước khi thiết kế/triển khai phụ thuộc.
- **Xác minh:** kiểm tra allowed paths và Git HEAD, chạy lại verification command, approval gắn evidence, regression và recovery gates.
- **Quyền quyết định của con người:** phê duyệt task rủi ro cao tại terminal, phân công trách nhiệm, đối soát side effect bên ngoài và phục hồi.
- **Không gian vận hành:** CLI, TUI, Web local có xác thực, Desktop tùy chọn; companion chỉ đọc qua HTTPS riêng tư trên Mobile và Web.
- **Tích hợp:** MCP stdio, Python SDK, export skill/agent/plugin theo dự án và các runtime provider tùy chọn.

## Kiến trúc

```mermaid
flowchart LR
    U["Engineer / Lead"] --> S["CLI · TUI · Web · Desktop"]
    H["IDE · MCP · Python SDK"] --> R["AOK local runtime"]
    S --> R
    R --> P["Router · roles · accounts"]
    P --> C["Supported provider CLIs"]
    C --> W["Git worktree"]
    R --> G["Scope · verification · review gates"]
    G --> W
    R --> D[("Local task state and audit events")]
    M["Paired mobile / Web observer"] -->|"Private HTTPS · read only"| R
```

Một Python runtime quản lý task state, routing và verification. Các UI và tích hợp gọi chung runtime, không trở thành execution engine độc lập. Mỗi task ghi có phạm vi giới hạn; một tác vụ ghi mỗi worktree. [Kiến trúc và ranh giới tin cậy](docs/platforms.md).

## Nền tảng hỗ trợ

| Nền tảng / giao diện | Thực thi | Vận hành | Phân phối |
|---|---|---|---|
| macOS (ARM64 / x64) | Local, phụ thuộc kiểm tra provider và sandbox | CLI, TUI, Web, Desktop tùy chọn | Python tool/wheel; DMG QC |
| Linux | Local, phụ thuộc confinement của host | CLI, TUI, Web, Desktop tùy chọn | Python tool/wheel; portable archive QC |
| Windows native | **Không hỗ trợ** | CLI, TUI, Web và Desktop chỉ quan sát | Python tool/wheel; EXE x64 QC |
| Windows với WSL2 | Thực thi Linux nếu đạt gate host | CLI/TUI trong WSL và Web host | Linux tool trong WSL2; pilot WSL thực tế chưa chạy |
| Web Browser | Chỉ qua host thực thi local | Thao tác local; observer khi ghép nối riêng tư | Browser, không tự thực thi |
| Android / iOS | **Không hỗ trợ** | Companion chỉ đọc sau khi ghép nối riêng tư | Bản build native QC, chưa phát hành store có chữ ký |

Xem [ma trận đầy đủ](docs/platforms.md), [cài đặt Desktop](distribution/USER-GUIDE.md) và [Mobile](mobile/README.md). Chưa có control plane public đa tenant, terminal từ xa, định danh tập trung enterprise hay bảo đảm thực thi trên Windows native.

## Cài đặt

**Yêu cầu:** Git, [uv](https://docs.astral.sh/uv/), Python 3.12+ (uv quản lý), dự án Git để chạy task. Chỉ cần provider tương thích đã xác thực khi gọi model. Kiểm tra OS và confinement bằng `aok doctor`.

Cài đặt **snapshot QC đã xác minh**, không phải package phát hành production chính thức:

```bash
uv tool install "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@82d83b06e82bb85795a48171e5192370b4df3081"
uv tool update-shell
aok doctor
```

Mở shell mới sau khi cập nhật PATH. Windows native chỉ quan sát; để thực thi cần môi trường Linux đã kiểm chứng. Tải bộ cài QC từ [Desktop QC workflow đã xác minh](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559025), theo [hướng dẫn cài đặt và checksum](distribution/USER-GUIDE.md). Bộ cài chưa có chữ ký phát hành production.

**Cập nhật và rollback:** cài Git ref/wheel mới hoặc trước đó đã xác minh; đóng runner đang chạy và thực hiện [quy trình update/recovery giữ nguyên state](docs/platforms.md#3-update-and-recover). Chạy `aok init` để refresh các file do AOK quản lý. Lệnh giữ lại chỉnh sửa của owner hoặc báo xung đột; chỉ dùng `--force` sau khi review.

**Gỡ cài đặt:** chạy `aok uninstall` trong dự án, sau đó `uv tool uninstall agent-orchestration-kit` nếu gỡ tool. Gỡ khỏi dự án vẫn giữ chỉnh sửa của owner và lịch sử task trên máy; `--purge` xóa luôn `.aok/` của dự án. Xem [lưu trữ và migration](docs/configuration.md#state-and-storage).

## Bắt đầu nhanh

Với dự án Git mới trên macOS/Linux chưa có cấu hình AOK, ví dụ Codex-only là đường cài đặt ngắn nhất, không cần cài Claude hoặc provider khác.

```bash
cd /path/to/your-git-project
aok init
aok config-init single-agent
aok provider install codex
aok provider auth codex --account codex-work
aok config-check
aok health
aok web --open
```

Đăng nhập qua cơ chế chính thức của provider. `health` không được báo blocker trước khi thực thi công việc thật; Web workspace hiển thị dự án local. Với dự án cũ, giữ cấu hình đã review thay vì chạy lại `config-init` (lệnh từ chối ghi đè).

Sử dụng yêu cầu nghiệp vụ thực tế và acceptance criteria, thực hiện workflow theo [Prompt Book](docs/prompt-book/README.md). Khi dùng IDE/MCP, xem [hướng dẫn tích hợp](docs/integrations.md). Nếu chỉ dùng terminal, chạy `aok`; `aok --help` liệt kê CLI. Các lệnh onboarding đã đối chiếu source, không phải bằng chứng gọi model xác thực mới.

## Provider và tích hợp

| Provider | Vai trò hỗ trợ | Thiết lập |
|---|---|---|
| Codex CLI | Planner, executor, reviewer | Cài native do AOK quản lý và đăng nhập chính thức |
| Claude Code | Planner, reviewer; executor có opt-in phạm vi | Cài và đăng nhập chính thức; pin đường dẫn binary tin cậy nếu cần |
| Antigravity (agy) / OpenCode | Planner / reviewer chỉ đọc | Cài agy chính thức hoặc package OpenCode do AOK quản lý |
| MCP client / Python SDK | Dịch vụ điều phối local | Không cần cài provider riêng cho chế độ quan sát |

Dùng `aok provider list`, `aok provider guide <provider>`, `aok provider health` và `aok provider update`. Cài đặt managed xác minh checksum của nhà cung cấp; chỉ update những package đã chọn do AOK quản lý. Đăng nhập và subscription tuân theo cơ chế chính thức; không bypass hay tự động cài mọi provider.

Tích hợp theo dự án hỗ trợ Claude Code, Codex, Antigravity, OpenCode và host tương thích generic qua workspace export hoặc plugin format được hỗ trợ. Kiểm tra conflict bằng `aok integrations check --project .`; native IDE discovery và live-provider pilot vẫn là bước verify riêng. [Hướng dẫn tích hợp](docs/integrations.md) mô tả format, MCP, SDK và chính sách một format mỗi host.

## Cấu hình

| Đường dẫn | Trách nhiệm |
|---|---|
| `.aok/settings.yaml` | Settings dự án được track và owner review: bảo mật runtime, verification, artifact và integration |
| `.aok/orchestrator.yaml` | Agent, role, routing và workflow local |
| `.aok/accounts.yaml` | Account reference, quota và concurrency local (không commit credential) |
| `~/.agent-bridge/` | Auth reference, state, lock, log và lịch sử audit trên máy; lưu tên storage cũ để bảo toàn dữ liệu |

Chạy `aok config-check` sau khi thay đổi, và `aok config-migrate` để xem trước migration từ layout cũ. Chỉ owner thay đổi runtime policy được bảo vệ. Giữ tài liệu và test theo cấu trúc dự án qua `artifacts.paths`: Greenfield có thể chọn mặc định, Brownfield giữ convention đã có. [Hướng dẫn cấu hình](docs/configuration-guide.md) · [Artifact paths](docs/artifact-layout.md).

## Vòng đời workflow

| Giai đoạn | Kết quả quan sát được |
|---|---|
| Understand | Nguồn requirements, thử thách nghiệp vụ, scope và acceptance criteria |
| Plan | Task hoặc workflow theo dependency đã review, checks và risk |
| Execute | Thay đổi trong Git worktree đúng phạm vi, attempts và events |
| Verify | Kết quả kiểm thử thực, đường dẫn thay đổi và fingerprint của source/artifact |
| Review và quyết định | Review gắn evidence; task rủi ro cao hoặc review-only do con người đóng |
| Recover | Trạng thái paused/blocked rõ ràng, chẩn đoán, retry hữu hạn hoặc đối soát side effect bên ngoài |

Đọc [Business Understanding Gate](docs/harness/business-understanding.md), [engineering artifacts](.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) và [verification map theo dự án](docs/verification/README.md). Hợp đồng hay proof packet hợp lệ về cấu trúc không chứng minh model thực sự hiểu nghiệp vụ.

## Bảo mật và vận hành

- Web local chỉ lắng nghe loopback, có session xác thực và kiểm tra same-origin cho thao tác. Windows native và companion riêng tư chỉ quan sát; không công khai listener.
- Scope và verification gates không biến AOK thành sandbox tổng quát cho code không tin cậy. Confinement trên Linux/macOS và quyền provider phụ thuộc host và phiên bản provider thực tế. Verification bắt buộc bị thiếu hoặc không khả dụng không được báo PASS.
- Quyết định được bảo vệ, truy cập credential, đối soát side effect bên ngoài và release không thể hoàn tác cần quyền người dùng/host phù hợp. Xem task input và agent report là evidence chưa được tin cậy.
- SQLite local ghi transition, checks và review evidence. Dùng giới hạn account và quota để kiểm soát chi phí; request provider vẫn đi đến nhà cung cấp. Member label là metadata trách nhiệm, không phải xác thực nhóm hay RBAC.

| Công việc | Lệnh |
|---|---|
| Readiness host / dự án | `aok doctor` / `aok health` |
| Tất cả dự án và task | `aok tasks` |
| Review evidence | `aok result T0001` |
| Review nhánh chỉ đọc | `aok branch-review --base develop --head feature/my-work` |
| Quota và account | `aok usage` / `aok account-list` |
| Giao diện vận hành | `aok` / `aok web --open` / `aok desktop` (renderer tùy chọn) |

Thay ID task và branch ví dụ bằng giá trị thực tế. Xem [CLI/MCP reference](docs/cli-reference.md) và [ghép nối companion HTTPS riêng tư](docs/platforms.md#private-https-companion-web-and-native-mobile-client).

## Sẵn sàng phát hành

Snapshot QC `82d83b0` đã merge vào `develop`; PR head được kiểm thử là `188cd2f`. Cả 11 job hosted CI thành công, gồm Chromium TLS dogfood và hành trình app cài thật trên Android/iOS giả lập. Đây là bằng chứng về môi trường và hành vi đã kiểm thử, **không phải Production Ready tổng quát**.

| Gate | Trạng thái |
|---|---|
| Core, bộ cài Desktop QC, runtime acquisition, CI Mobile native | Đã verify trên PR #99 |
| Cài và mở debug app trên Android thật | Đã verify trên candidate local được nêu |
| Ghép nối private LAN trên điện thoại thật, Desktop vật lý và owner visual acceptance | Chưa hoàn tất |
| Chữ ký production, notarization, store distribution và update/rollback bản ký | BLOCKED |
| Thực thi live provider được phép, benchmark chất lượng/chi phí đa model | Chưa hoàn tất |

[QC hiện tại](docs/qa/current-release-qc.md) · [Evidence CI theo chính xác lượt chạy](docs/artifacts/go-live-readiness/hosted-ci-99/README.md) · [Ma trận readiness](docs/artifacts/go-live-readiness/README.md). CircleCI đã cấu hình opt-in nhưng chưa xác minh parity hosted.

## Xử lý sự cố

| Vấn đề | Hành động đầu tiên |
|---|---|
| Không tìm được `aok` | Chạy `uv tool update-shell` và mở shell mới |
| Provider không khả dụng hoặc hết quota | Xem `aok provider health` và `aok usage`; đăng nhập theo provider hoặc chờ reset |
| Conflict cấu hình hoặc IDE | Chạy `aok config-check` và `aok integrations check --project .` |
| Task paused, blocked hoặc rework | Xem `aok status <id>` và `aok result <id>`; không replay side effect chưa xác định |
| Thiếu sandbox hoặc capability native | Chạy `aok doctor`; xử lý điều kiện tiên quyết thay vì vô hiệu hóa cơ chế bảo vệ |

Xem [troubleshooting cấu hình](docs/configuration-guide.md#troubleshooting) và [tham chiếu vận hành](docs/cli-reference.md).

## Tài liệu

Phần lớn tài liệu tham chiếu bằng tiếng Anh; Prompt Book có tiếng Việt.

| Bắt đầu | Tài liệu |
|---|---|
| Cài đặt, update, recovery, nền tảng | [Platform guide](docs/platforms.md) · [Runbook QC local](docs/qa/local-e2e.md) |
| Kịch bản và prompt mẫu thực tế | [Prompt Book](docs/prompt-book/README.md) |
| Settings, artifact, account và integration | [Configuration guide](docs/configuration-guide.md) · [Configuration reference](docs/configuration.md) · [Integration guide](docs/integrations.md) |
| CLI, MCP, hợp đồng task và workflow | [CLI/MCP reference](docs/cli-reference.md) · [Business Understanding](docs/harness/business-understanding.md) |
| Leadership, kiến trúc và verification | [Capability và roadmap FDE](docs/fde-leadership.md) · [Verification map](docs/verification/README.md) |
| Desktop / Mobile / Design | [Desktop](docs/design/desktop.md) · [Mobile](mobile/README.md) · [Web design](docs/design/web-dashboard.md) |
| Phát triển, QA và release | [Test cases](docs/qa/e2e-test-cases.md) · [QC status](docs/qa/current-release-qc.md) · [Changelog](CHANGELOG.md) |

Đóng góp: [CONTRIBUTING.md](CONTRIBUTING.md). Từ source checkout, dùng `uv sync --locked` và `scripts/check.sh` để chạy kiểm tra tất định; xem [Runbook E2E local](docs/qa/local-e2e.md) để kiểm thử theo host. Live provider smoke tùy chọn có tiêu tốn quota thực. Hỏi đáp hoặc báo lỗi không nhạy cảm qua [GitHub Issues](https://github.com/leetuanbmt/agent-orchestration-kit/issues). Không đăng secret, thông tin dự án nội bộ hay dữ liệu khách hàng.

Giấy phép [MIT](LICENSE).
