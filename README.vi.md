<h1 align="center">agent-orchestration-kit</h1>

<p align="center">
  <b>Điều phối nhiều AI agent cho Claude Code và Codex CLI, dựa trên bằng chứng thay vì lòng tin.</b><br>
  Một MCP server cục bộ gán các role planner, executor và reviewer cho agent trên những account riêng,<br>
  giới hạn những gì chúng được sửa và tự chạy lại test của bạn trước khi bất cứ thứ gì được approve.
</p>

<p align="center">
  <a href="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="platform: macOS | Linux" src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey">
  <img alt="python: &gt;=3.12" src="https://img.shields.io/badge/python-%E2%89%A53.12-blue">
  <img alt="dependencies: mcp | pyyaml | textual" src="https://img.shields.io/static/v1?label=dependencies&message=mcp%20%7C%20pyyaml%20%7C%20textual&color=brightgreen">
  <a href="LICENSE"><img alt="license: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <img alt="version: 0.1.0 + unreleased" src="https://img.shields.io/badge/version-0.1.0%20%2B%20unreleased-blue">
</p>

<p align="center">
  <a href="#bắt-đầu-nhanh"><b>Bắt đầu nhanh</b></a> ·
  <a href="docs/configuration.md">Cấu hình</a> ·
  <a href="docs/cli-reference.md">Tham chiếu CLI và MCP</a> ·
  <a href="CONTRIBUTING.md">Đóng góp</a> ·
  <a href="README.md">English</a> · <b>Tiếng Việt</b>
</p>

<p align="center">
  <img alt="Dashboard terminal của aok với task, account và panel chi tiết task" src="docs/artifacts/documentation-backfill/screens/dashboard.svg" width="900">
</p>

> **Candidate QC chưa phát hành, chưa Production Ready.** Xem [ma trận readiness và evidence hiện tại](docs/artifacts/go-live-readiness/README.md) và [QA hiện tại](docs/qa/current-release-qc.md). PR #99 có 9/11 job CI PASS trong một đợt được duyệt; các chỉnh sửa local sau đó không được tính là CI PASS lần hai. [Android native emulator E2E](docs/artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md) đã PASS 10/10 trên candidate local mới; cài và mở bản debug trên Android thật PASS. Signing, pairing qua private LAN và provider thật vẫn là các gate riêng.


Khi để một AI agent vừa viết code vừa tự đánh giá, không ai kiểm tra lại công việc: agent báo
"xong" là xong, kể cả khi test chưa hề chạy hay nó đã sửa file ngoài phạm vi được giao. Khi việc
trải ra nhiều CLI và nhiều account subscription, bạn còn phải xoay xở với login, cửa sổ quota và
việc agent nào đang làm gì.

`agent-orchestration-kit` tách các việc đó ra. Một MCP server nhỏ, `aok`, chạy ngay trong
repository của bạn. Nó giao từng task cho một executor agent (Codex CLI hoặc Claude Code), giới hạn
những file agent được sửa, tự chạy lại các lệnh verification, và chỉ sau đó mới cho reviewer
approve. Mỗi agent chạy trên account riêng với giới hạn chạy song song và quota riêng, còn các
bước không thể đảo ngược vẫn do con người quyết định.

Kit dành cho developer đang dùng Claude Code và Codex CLI bằng tài khoản subscription, muốn có
một vòng giao việc lặp lại được và kiểm toán được trong từng repository, không cần dịch vụ hosted.

## Mục lục

- [Tính năng chính](#tính-năng-chính)
- [So sánh](#so-sánh)
- [Kiến trúc](#kiến-trúc)
- [Yêu cầu](#yêu-cầu)
- [Cài đặt](#cài-đặt)
- [Bắt đầu nhanh](#bắt-đầu-nhanh)
- [AOK Prompt Book: cài đặt và 21 kịch bản sử dụng](docs/prompt-book/README.md)
- [Cấu hình đường dẫn tài liệu dự án](docs/artifact-layout.md)
- [Cấu hình](#cấu-hình)
- [Role, adapter và provider](#role-adapter-và-provider)
- [Vòng đời workflow](#vòng-đời-workflow)
- [Mô hình bảo mật và giới hạn](#mô-hình-bảo-mật-và-giới-hạn)
- [Theo dõi](#theo-dõi)
- [Xử lý sự cố](#xử-lý-sự-cố)
- [Câu hỏi thường gặp](#câu-hỏi-thường-gặp)
- [Lộ trình](#lộ-trình)
- [Phát triển và kiểm thử](#phát-triển-và-kiểm-thử)
- [Tài liệu khác](#tài-liệu-khác)
- [Đóng góp và giấy phép](#đóng-góp-và-giấy-phép)

## Tính năng chính

**Điều phối**

- **Role, agent và account tách biệt.** `planner`, `executor` và `reviewer` được gán cho agent;
  mỗi agent dùng một adapter (`codex-cli`, `claude-cli`, `client`, hoặc `opencode-cli` /
  `agy-cli` chỉ đọc) và một account riêng.
- **Workflow do planner lập.** Một planner agent có thể chia mục tiêu thành các task đã được
  validate, chạy theo thứ tự phụ thuộc.
- **Tùy chọn reviewer.** Bạn review trong phiên Claude Code, một reviewer agent review ở chế độ
  chỉ đọc, hoặc chỉ các gate tất định quyết định.
- **Giới hạn số lần làm lại.** Mỗi task có ngân sách attempt; lỗi chuyển sang `REWORK`, rồi
  `BLOCKED` kèm chẩn đoán.

**Account, chạy song song và quota**

- **Account cô lập.** Mỗi account có auth home riêng (`CODEX_HOME`, `CLAUDE_CONFIG_DIR`, hoặc cả
  một `HOME` với agy) và `max_concurrency` được áp dụng trên mọi bridge process của máy.
- **Giới hạn theo từng account.** Ngưỡng 5 giờ, theo tuần và ngân sách USD (tùy chọn) cho
  từng account, kiểm tra trước mỗi lần chạy và giữ chỗ nguyên tử giữa các bridge; `aok
  usage` cho biết đã dùng bao nhiêu và khi nào reset.
- **Failover khi hết quota.** Tạm dừng vì quota không tốn attempt. Khi bật
  `routing.quota_fallback`, bridge chuyển task sang agent đủ điều kiện kế tiếp (không bao giờ
  chuyển khi lỗi AUTH).
- **Định tuyến theo quota.** `strategy: quota` trên một role đưa mỗi task mới tới agent đủ điều
  kiện có account còn nhiều quota nhất; account chưa biết quota xếp sau cùng.
- **Chờ slot bận.** Khi task kế tiếp của workflow gặp account đã bị bridge process khác chiếm hết
  slot, workflow thử lại với backoff trong tối đa `routing.slot_wait_s` (mặc định 30 phút) thay vì
  dừng lại.

**Kiểm chứng và an toàn**

- **Bridge quyết định đạt hay không.** Sau mỗi lượt chạy, bridge đối chiếu mọi file bị thay đổi
  với `allowed_paths` của task, xác nhận `HEAD` không đổi và tự chạy lại các lệnh verification.
- **Cổng duyệt của con người.** Task rủi ro cao và thay đổi ở path nhạy cảm (migration, auth,
  deploy, CI, secret) phải chờ `aok approve` trong một terminal interactive.
- **Audit trail.** Mọi lần chuyển trạng thái, attempt, quyết định định tuyến và review đều là một
  event trong SQLite.

**Theo dõi và cài đặt**

- **Dashboard.** Dashboard trong terminal, các lệnh CLI xuất bảng/JSON và dashboard web trên
  localhost bao quát mọi project trên máy, nơi bạn cũng có thể duyệt, chạy, tiếp tục và hủy task.
- **Cài đặt theo project.** `aok init` chỉ ghi file trong project; không bao giờ sửa
  `~/.claude`, `~/.codex` hay cấu hình MCP global.

## So sánh

| | Một agent tự viết và tự báo cáo | agent-orchestration-kit |
|---|---|---|
| Ai nói việc đã xong | Bản tóm tắt của chính agent | Bridge tự chạy lại các lệnh verification của bạn |
| File nào được sửa | Bất cứ file nào agent đụng tới | Mọi file thay đổi được đối chiếu với `allowed_paths`; `HEAD` không được đổi |
| Account | Một login cho mỗi CLI | Mỗi agent một auth home riêng, có slot chạy song song và giới hạn |
| Khi hết quota | Phiên dừng lại | Task `PAUSED` mà không tốn attempt; tùy chọn failover sang account khác |
| Bước không thể đảo ngược | Tùy agent | Con người chạy `aok approve` trong terminal |
| Lịch sử | Lịch sử chat | Mọi thay đổi trạng thái là một event trong `bridge.db` |

Kit không phải dịch vụ hosted hay sandbox tổng quát cho code không đáng tin cậy. Cửa sổ Desktop native tùy chọn dùng dashboard đã xác thực cục bộ, không thêm runtime thực thi riêng. Task ghi song song cần các worktree riêng (xem [Lộ trình](#lộ-trình)).

**Cách dùng điển hình**

- Claude Code lập kế hoạch và review, Codex thực thi: mặc định khi chưa có
  `.aok/orchestrator.yaml`.
- Chia việc cho nhiều subscription Codex hoặc Claude, mỗi account có giới hạn và thứ tự failover
  riêng.
- Pipeline chỉ dùng gate, nơi test và kiểm tra phạm vi quyết định, không cần reviewer LLM.
- Một model thứ hai (opencode hoặc agy) làm planner hoặc reviewer chỉ đọc.

## Kiến trúc

Claude Code chỉ giao tiếp với bridge qua MCP tool. Bridge khởi chạy mọi agent khác trong account
home riêng của chúng, chặn kết quả bằng gate và ghi lại mọi thứ.

```mermaid
flowchart LR
    you(["Bạn"]) --> cc["Phiên Claude Code<br/>(MCP client)"]
    cc -- "MCP tool qua stdio" --> bridge["aok serve"]
    human(["Con người trong terminal"]) -- "approve · reassign · account-login" --> cli["aok CLI / TUI"]
    bridge --> router["Router<br/>role → agent → account"]
    router --> adapters["Adapter<br/>codex-cli · claude-cli · opencode-cli · agy-cli"]
    adapters --> agents["Agent CLI<br/>mỗi account một auth home"]
    agents -- "sửa worktree" --> repo[("Git worktree")]
    bridge --> gates["Gate<br/>kiểm tra phạm vi · chạy lại verification"]
    gates --> repo
    bridge --> db[("bridge.db<br/>task · attempt · event")]
    router --> acct[("~/.agent-bridge<br/>account · slot · sổ usage")]
    cli --> db
    web["aok web"] --> db
    web -- "duyệt · chạy · tiếp tục · hủy" --> cli
```

| Thành phần | Vị trí |
|---|---|
| MCP server và CLI (`aok`) | Tool đã cài; `.mcp.json` chạy `aok serve` |
| Thiết lập của project | `.mcp.json`, `.claude/settings.json`, `.claude/rules/`, `.claude/skills/agent-orchestration/`, một block trong `CLAUDE.md`, `.aok/` |
| Trạng thái task, log, audit event | `~/.agent-bridge/projects/<project>/worktrees/<worktree>/bridge.db` (đổi bằng `AGENT_BRIDGE_HOME`), nằm ngoài worktree để agent không ghi được |
| Account dùng chung toàn máy và lock | `~/.agent-bridge/` (`accounts.json`, `accounts.db`, `homes/`, `locks/`) |

Khi không có `.aok/orchestrator.yaml`, kit dùng **thiết lập legacy**: phiên Claude Code lập kế
hoạch và review, Codex thực thi.

## Yêu cầu

- Thực thi trên macOS hoặc Linux; Windows native chỉ xem, thực thi thông qua WSL2 sau khi kiểm chứng môi trường.
- `git` và [uv](https://docs.astral.sh/uv/) (uv tự tải Python 3.12 trở lên).
- Project đích phải là một git repository.
- Tùy chọn: AI tool/MCP client tương thích. CLI và Python SDK chạy độc lập; xem [adapter tích hợp](docs/integrations.md).
- Ít nhất một agent CLI đã đăng nhập bằng subscription riêng; API key là tùy chọn (xem [Cài đặt trên Mac và VM](docs/setup-mac-and-vm.md)):
  - Codex CLI (đã kiểm chứng với 0.163.0; kiểm tra bằng `codex login status`), và/hoặc
  - Claude Code headless (đã kiểm chứng với 2.1.308; kiểm tra bằng `claude auth status`).
  - Tùy chọn, dùng làm planner/reviewer chỉ đọc: opencode, agy.

## Cài đặt

> **Đổi tên CLI:** chỉ cài lệnh `aok` và MCP server quản lý tên `aok`.
> Đóng các tiến trình CLI/MCP/TUI cũ, cài lại package `agent-orchestration-kit`,
> rồi chạy `aok init` trong từng dự án đã quản lý. Tạo lại host integrations đã export.
> Giữ nguyên thư mục state, lock, marker manifest, credential service và
> `AGENT_BRIDGE_HOME` để không mất dữ liệu. Không cung cấp alias lệnh cũ.


Xem [Hướng dẫn đa nền tảng](docs/platforms.md) và [CLI/MCP/Skills/Plugins/Python SDK](docs/integrations.md). Native Windows chạy ở chế độ chỉ xem; thực thi AI trong WSL2 sau khi kiểm chứng môi trường. Chạy `aok doctor` để kiểm tra khả năng thực thi.

```bash
git clone https://github.com/leetuanbmt/agent-orchestration-kit.git ~/tools/agent-orchestration-kit
uv tool install --editable ~/tools/agent-orchestration-kit   # đưa `aok` vào PATH
uv tool update-shell                                          # một lần, nếu ~/.local/bin chưa có trong PATH
```

Mở shell mới sau `update-shell`, rồi kiểm tra bằng `aok --help`.

Bản cài là editable: tool chạy trực tiếp từ thư mục checkout, nên rule và skill mà `init` sao
chép luôn khớp với phiên bản đang cài. Hãy giữ nguyên vị trí thư mục checkout.

- **Cập nhật:** `git -C ~/tools/agent-orchestration-kit pull`. Tool dùng code mới ngay. Rule và
  skill đã sao chép vào project vẫn giữ nguyên; muốn làm mới, chạy `aok init --force`
  trong project đó. `--force` ghi đè các chỉnh sửa cục bộ trên những file này, sau khi sao lưu
  chúng vào `.aok/backup-<UTC timestamp>/`.
- **Gỡ khỏi một project:** `aok uninstall` chỉ xoá những gì `init` đã thêm và giữ lại
  file bạn đã sửa (kèm cảnh báo); `--purge` xoá thêm `.aok/`. Lịch sử task vẫn nằm trong
  `~/.agent-bridge`.
- **Gỡ tool:** `uv tool uninstall agent-orchestration-kit`, rồi xoá thư mục checkout.

Nếu không cài tool, `scripts/setup.sh <dir> [--force]` và `scripts/uninstall.sh <dir> [--purge]`
làm việc tương tự từ thư mục checkout. Khi đó `.mcp.json` chạy
`uv run --project <kit> aok serve`, một đường dẫn tuyệt đối sẽ hỏng nếu kit bị di chuyển.

## Cổng evidence model-agnostic

Runtime giữ một nguồn trạng thái task duy nhất cho CLI/MCP. Task rủi ro thấp có thể dùng `workflow.review_policy: risk_based` với lệnh `trusted_verification` do owner duyệt để bỏ review LLM mà không bỏ kiểm tra máy. Task tác động nghiệp vụ phải khai báo đúng `kind` và `business` có nguồn. [Business Understanding Gate](docs/harness/business-understanding.md) yêu cầu challenge và response được owner duyệt riêng trước khi thiết kế/implement. Bộ [engineering artifact templates](.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) có User Stories/Detail Design cho BA, Module/Task Plan cho DEV, TestCase cho QC và các vai trò khác. Gate kiểm tra tính toàn vẹn bằng chứng, không tự chứng minh AI hiểu ngữ nghĩa nghiệp vụ. Task chỉ có test không thể đóng khi thiếu check; review-only chờ người duyệt. Contract và manifest input được kiểm lại trước khi duyệt; attempt cũ chưa ràng buộc bằng chứng phải verify lại. Khả năng native và tương đương giữa model vẫn cần pilot trên host thật.

> Claude Code: AOK chỉ sinh rule path-scoped `Edit(...)` cho các tool chỉnh file; `Write(path)` không được dùng để allow/deny. Chạy `aok init` sau khi cập nhật kit để bỏ rule cũ do AOK quản lý; giữ quyền owner tự cấu hình.

## Bắt đầu nhanh

Bốn lệnh để thiết lập một project; bước thứ năm là nhờ Claude Code thực hiện thay đổi.

Đo trên macOS với người dùng mới và cache uv trống: clone, `uv tool install`, `init`,
`config-check` và `health` mất tổng cộng 18,5 giây. Đăng nhập agent CLI và trust thư mục trong
Claude Code là bước tương tác, tính thêm; trước khi làm, `health` chỉ rõ login còn thiếu và
lệnh để sửa.

**1. Thiết lập project.**

```bash
cd /path/to/project          # một git repository
aok init            # .mcp.json, .claude/settings.json, rules, skill, block CLAUDE.md theo host đã chọn, .aok/settings.yaml
claude                       # một lần: trust thư mục để server aok kết nối được
claude mcp list              # kỳ vọng: aok ... Connected
```

`init` làm những việc sau:

- `.mcp.json` nhận `{"command": "aok", "args": ["serve"]}`, không chứa đường dẫn riêng của
  máy, nên có thể commit. Claude Code phải tìm thấy `aok` trong `PATH`.
- `.mcp.json` và `.claude/settings.json` có sẵn được gộp theo từng key; các server và deny rule
  khác được giữ nguyên. `CLAUDE.md` nhận một block có đánh dấu (`<!-- agent-bridge:start/end -->`).
- Mọi file bị thay đổi đều được sao lưu trước vào `.aok/backup-<UTC timestamp>/`.
- Nếu đích đã có một file khác, hoặc một server `aok` khác, `init` sẽ dừng trừ khi có
  `--force`.
- Manifest cài đặt nằm ở `<git-dir>/agent-bridge/install-manifest.json`, ngoài tầm với của agent.
- Project thiết lập bằng kit `codex-bridge` cũ được nâng cấp: server, các mục settings, block
  `CLAUDE.md` và thư mục trạng thái được thay thế; file rule và skill `codex-*` chưa sửa bị xoá
  (file đã sửa được giữ lại kèm cảnh báo). Permission rule bạn tự viết cho tool
  `mcp__codex-bridge__*` phải đổi tên thủ công.

**2. Chọn thiết lập (tùy chọn).** Bỏ qua bước này để dùng thiết lập legacy (Claude Code lập kế
hoạch và review, Codex thực thi bằng login global). `init` không tạo `.aok/orchestrator.yaml`, và
`project-account-*` cùng `project-agent-*` từ chối chạy cho tới khi file này tồn tại, nên hãy chạy
`config-init` trước khi thêm account. Chạy các lệnh này trong terminal của bạn:
`config-init <name>` ghi vào `.aok/`, nơi chỉ người mới được sửa, nên từ chối chạy khi không có
terminal.

```bash
aok config-init                # liệt kê các ví dụ đi kèm
aok config-init orchestrator   # ghi .aok/orchestrator.yaml và .aok/accounts.yaml; không bao giờ ghi đè
aok config-check               # validate
aok agents                     # ai plan, execute, review; ai đang sẵn sàng
```

**3. Kiểm tra tình trạng.**

```bash
aok health          # adapter, login, quota, số task; exit 1 khi không OK
```

**4. Nhờ Claude Code thực hiện thay đổi.** Ví dụ: *"Thêm validate đầu vào cho handler signup
kèm một test."* Skill `agent-orchestration` đã cài sẽ điều khiển một trong hai luồng:

```text
you plan:     bridge_create_task → bridge_execute_task → bridge_task_status(wait_s)
                → bridge_task_result → bridge_review_task (→ bridge_resume_task for rework)
agent plans:  bridge_plan → bridge_workflow_status(wait_s) → bridge_run_workflow
                → bridge_workflow_status (DONE / INCOMPLETE / WAITING)
```

**5. Theo dõi tiến độ** bằng `aok` (dashboard terminal), `aok web --open` hoặc `aok desktop` khi đã cài renderer tùy chọn. [Cài đặt Desktop và giới hạn](docs/design/desktop.md). Terminal hẹp dùng F1/F2/F3 để chuyển Tác vụ, Chi tiết và Tài khoản. Xem
[Theo dõi](#theo-dõi).

<img alt="Dashboard điều phối với tác vụ cần xử lý, đang chạy và quota tài khoản" src="docs/artifacts/documentation-backfill/screens/web-overview-light.png" width="900">

## Chọn runtime provider

`aok doctor` hiển thị trạng thái phần lõi, Git, provider, MCP và sandbox. Chỉ cài provider cần dùng: `aok provider list` và `aok provider guide <provider>`.
Codex/OpenCode có cài đặt gói native được xác minh: `aok provider install codex` hoặc `aok provider install opencode`; không cần Node/npm.
Claude Code/AGY dùng installer/login chính thức; `aok provider adopt <provider> <đường-dẫn-tuyệt-đối>` để pin binary ngoài PATH.
Dùng `aok config-init single-agent` cho Codex hoặc `aok config-init single-claude` cho Claude (write opt-in, Bash tắt).
`aok provider auth claude` / `aok provider auth codex` đăng nhập chính thức vào account được chọn; `aok provider health` kiểm tra xác thực, `aok provider update` chỉ cập nhật gói AOK đã quản lý.
`aok provider plan` chỉ xem release/checksum; `install` là thao tác rõ ràng, không tự update/login; `use` chuyển về version đã cài; `forget` chỉ xóa pin, không xóa binary.
Ảnh dưới đây được chụp từ AOK đã cài đặt với tài khoản fixture; không phải bằng chứng xác thực tài khoản thật hay thực thi model thật.

<img alt="aok doctor: host, xác thực provider, MCP cục bộ và sandbox" src="docs/artifacts/documentation-backfill/screens/cli-doctor.svg" width="800">
<img alt="aok provider list" src="docs/artifacts/documentation-backfill/screens/cli-provider.svg" width="800">
<img alt="aok provider health" src="docs/artifacts/documentation-backfill/screens/cli-provider-health.svg" width="800">

Auth/subscription/API billing và native inference là các gate riêng.

## FDE và Engineering Leadership 2027

Tái sử dụng agents cho BA, DEV, QA, DevOps và FDE, trong khi Lead kiểm soát phân công, review và phê duyệt. Giao trách nhiệm cục bộ, review thay đổi giữa hai commit, kiểm chứng trước delivery.

```bash
aok assign-member T0001 --member "QA Linh" --reason "Verify negative cases"
aok branch-review --base feature/previous --head feature/current
aok result T0001
```

[Product vision, kiến trúc, capability matrix và roadmap](docs/fde-leadership.md).
Nhãn thành viên chỉ là metadata cục bộ, không phải danh tính đã xác thực hay quyền remote.

## Cấu hình

Ba file tùy chọn trong thư mục `.aok/` của project, mỗi cài đặt chỉ có một file sở hữu:

| File | Mục đích |
|---|---|
| `.aok/accounts.yaml` | Các account project này dùng (home riêng, hoặc `login:` trỏ tới một login toàn máy) và limit của chúng. Bị git-ignore (vì chứa đường dẫn home riêng của máy). |
| `.aok/orchestrator.yaml` | Agent, role, định tuyến, các stage của workflow. Bị git-ignore. |
| `.aok/settings.yaml` | Cài đặt bridge: sandbox, sandbox verification, timeout, quy tắc path, allowlist verification. Được commit, nên mọi thay đổi trong file này cần review như thay đổi bảo mật. |

Layout cũ (account trong `orchestrator.yaml`) vẫn load được; `config-check` liệt kê những gì cần
chuyển và `aok config-migrate` (chỉ người chạy) sẽ chuyển chúng. Để đổi một thiết lập mà
không sửa file, chạy `aok config-set <key> <value> --apply` (ví dụ
`config-set roles.executor.default codex-a --apply`; chỉ người chạy, không có `--apply` thì chỉ
xem trước).
[Hướng dẫn cấu hình](docs/configuration-guide.md) (tiếng Anh) đi qua từng bước cho các thiết lập
thường gặp.

```yaml
# .aok/accounts.yaml
accounts:
  codex-work:  {provider: openai,    home: ~/.codex-accounts/homes/work}
  claude-main: {provider: anthropic, home: ~/.claude-accounts/main, max_concurrency: 1}
```

```yaml
# .aok/orchestrator.yaml
version: 1
agents:
  claude:          {adapter: client}                         # the MCP caller
  claude-headless: {adapter: claude-cli, account: claude-main, model: sonnet}
  codex-a:         {adapter: codex-cli,  account: codex-work}
roles:
  planner: claude-headless
  executor: {agents: [codex-a], strategy: ordered}
  reviewer: claude                                           # you review via bridge_review_task
routing:
  quota_fallback: {enabled: false, min_remaining_pct: 10}
workflow:
  stages: [plan, execute, test, review]
  max_rework: 2
```

Các ví dụ đi kèm (`aok config-init <name>`): `orchestrator`, `claude-executor`,
`single-agent`, `gates-only`, `other-reviewers` và `account-limits`. Bảng ai plan, execute và
review trong từng ví dụ nằm ở
[docs/configuration.md](docs/configuration.md#shipped-examples) (tiếng Anh).

Account do con người đăng nhập, theo project (`aok account-login <name>`) hoặc dùng
chung toàn máy (`aok account-add <name> --provider …`). Quota fallback mặc định tắt;
bật nó nghĩa là cho phép bridge chuyển task sang account khác khi quota xuống thấp (không bao
giờ chuyển khi lỗi AUTH).

Tài liệu đầy đủ: mọi key và giá trị mặc định, account, quota, quota fallback và nơi lưu trạng
thái có trong [docs/configuration.md](docs/configuration.md) (tiếng Anh).

## Role, adapter và provider

| Adapter | Provider | Ghi được | Cơ chế cô lập | Account home |
|---|---|---|---|---|
| `codex-cli` | `openai` | Có (mặc định) | OS sandbox của Codex (`workspace-write` / `read-only`), không có mạng | `CODEX_HOME` |
| `claude-cli` | `anthropic` | Chỉ khi `allow_write: true` | Permission rule của CLI; OS sandbox cho Bash | `CLAUDE_CONFIG_DIR` |
| `client` | — | Không | Chính MCP caller; bridge không bao giờ khởi chạy nó | — |
| `opencode-cli` | `opencode` | Không (config từ chối) | Chặn tool qua config; không có OS sandbox | Chỉ login global |
| `agy-cli` | `google` | Không (config từ chối) | `--mode plan --sandbox`; không có OS sandbox | Cả một `HOME` |

- `executor` phải ghi được, nên chỉ có thể là `codex-cli` hoặc `claude-cli` với `allow_write`.
- `planner` và `reviewer` chỉ cần quyền đọc; `client` nghĩa là chính bạn, thông qua
  `bridge_review_task`.
- **Định tuyến.** Task được ghim bằng `agent` hoặc `account` sẽ chạy ở đó. Nếu không, khi task
  khởi động lần đầu, bridge chọn agent `default` của role, rồi đến agent đủ điều kiện đầu tiên
  theo thứ tự trong role; sau đó task giữ agent và session đó. `strategy: quota` xếp hạng agent
  đủ điều kiện theo quota còn lại, và account đang bận khiến workflow chờ slot. Mọi quy tắc nằm
  ở [Routing](docs/configuration.md#routing) (tiếng Anh).

## Vòng đời workflow

Một task, từ yêu cầu đến báo cáo:

```mermaid
sequenceDiagram
    autonumber
    actor You as Bạn
    participant C as Phiên Claude Code
    participant B as aok
    participant X as Executor agent
    actor H as Con người (terminal)

    You->>C: mô tả thay đổi
    C->>B: bridge_create_task(spec, allowed_paths, verification_commands)
    B-->>C: READY (đã kiểm tra quy tắc path)
    C->>B: bridge_execute_task
    B->>X: chạy trong account home của agent
    loop cho tới khi task rời RUNNING / VERIFYING
        C->>B: bridge_task_status(wait_s=55)
    end
    X-->>B: kết thúc
    B->>B: kiểm tra phạm vi + chạy lại verification
    alt có kiểm tra thất bại
        B-->>C: REWORK (còn ngân sách) hoặc BLOCKED
        C->>B: bridge_resume_task(feedback)
    else mọi gate đều qua
        B-->>C: REVIEW
        C->>B: bridge_task_result (patch, checks, violations)
        C->>B: bridge_review_task(approve / rework / block)
        alt rủi ro cao hoặc path nhạy cảm
            B-->>H: chờ ở APPROVED
            H->>B: aok approve TASK_ID
        end
        B-->>C: DONE
    end
    C-->>You: báo cáo kèm bằng chứng
```

Các trạng thái: `BACKLOG → READY → RUNNING → VERIFYING → REVIEW → APPROVED → DONE`, cùng với
`REWORK`, `FAILED`, `PAUSED`, `BLOCKED` và `CANCELLED`. `DONE`, `CANCELLED` và `BLOCKED` là trạng
thái kết thúc; `cancel` vẫn đóng được task `BLOCKED` mà bạn đã tự hoàn tất phần việc.

| Chuyển | Ai | Điều kiện |
|---|---|---|
| `BACKLOG → READY` | Bridge | Mọi task trong `depends_on` đã `DONE` |
| `READY` / `REWORK` / `FAILED` / `PAUSED` → `RUNNING` | Client hoặc trình điều khiển workflow | `bridge_execute_task`, `bridge_resume_task`, `bridge_run_workflow` |
| `RUNNING → VERIFYING` | Bridge | Agent kết thúc bình thường |
| `RUNNING → FAILED` | Bridge | Timeout hoặc crash (`BLOCKED` khi hết ngân sách attempt) |
| `RUNNING` / `VERIFYING → PAUSED` | Bridge | Quota, auth, mạng, thiếu CLI hoặc runner bị gián đoạn (nhận tín hiệu dừng hoặc runner chết); không tốn ngân sách attempt |
| `VERIFYING → REVIEW` | Bridge | Không vi phạm phạm vi, mọi lệnh verification đều qua, agent báo `completed` |
| `VERIFYING → REWORK` | Bridge | Có kiểm tra thất bại (`BLOCKED` khi hết ngân sách); agent báo `blocked` mà không thay đổi gì thì bỏ qua các kiểm tra (`verification.skipped`); thay đổi ngoài phạm vi do attempt trước để lại vẫn bị tính cho tới khi được khôi phục |
| `REVIEW → APPROVED` / `REWORK` / `BLOCKED` | Client hoặc reviewer agent | `bridge_review_task` hoặc lượt chạy của reviewer |
| `REVIEW → APPROVED` | Bridge | Không có stage `review` và mọi gate đều qua |
| `APPROVED → DONE` | Bridge, hoặc con người với task rủi ro cao | Kiểm tra lại quality gate |
| Mọi trạng thái chưa kết thúc hoặc `BLOCKED` → `CANCELLED` | Client | `bridge_cancel_task` |

Mỗi task chạy tối đa `max_rework + 1` lần (mặc định 3). Runner chết giữa chừng được phát hiện ở
lần khởi động bridge kế tiếp: task chuyển sang `PAUSED` (`INTERRUPTED`) và `bridge_resume_task`
tiếp tục đúng session đó. Runner bị dừng bằng SIGTERM, SIGINT, SIGHUP hoặc SIGALRM (ví dụ timeout
của bên gọi `execute`, `resume`, `plan` hoặc `run-workflow`) cũng đưa task về trạng thái đó rồi
mới thoát với mã 128 + số hiệu tín hiệu, và trả lại attempt; `serve` cũng dừng theo cách này.
Chỉ SIGKILL mới để task ở `RUNNING` tới lần khởi động sau.

## Mô hình bảo mật và giới hạn

Kit thu hẹp những gì agent được làm và kiểm chứng những gì agent đã làm. Nó không phải một
sandbox hoàn chỉnh cho code không đáng tin cậy.

**Bridge áp dụng cho mọi adapter:**

- **Path.** Kiểm tra khi tạo task (đường dẫn tuyệt đối, `..`, `~`, symlink thoát ra ngoài, path
  protected, glob bao trùm cả project như `**/*`) và sau mỗi lượt chạy (hash snapshot, diff toàn
  worktree, `HEAD` không được đổi). Path protected (`.env*`, key, `.git/`, `.aok/`, `.mcp.json`,
  `.claude/settings*.json`) không bao giờ được cho phép; lượt chạy nào sửa một path như vậy, git
  hook của repo hoặc `.git/config` sẽ bị BLOCKED chờ con người (`PROTECTED: …`). File bị
  git-ignore được theo dõi qua kích thước và mtime: thay đổi được liệt kê trong `ignored_files`,
  file protected thì chặn, và khi workflow không có stage `review` thì mọi thay đổi ngoài
  `allowed_paths` đều là vi phạm (trừ cache của công cụ).
- **Verification.** Bridge tự chạy lại, chỉ dùng argv (không toán tử shell, không dùng đường dẫn
  làm chương trình), file thực thi phải nằm trong allowlist, có timeout. Dưới Landlock (Linux) hoặc Seatbelt (macOS),
  lệnh kiểm tra chỉ ghi được vào worktree, một `TMPDIR` riêng và `verify_writable`
  (`verify_sandbox` trong `.aok/settings.yaml`: mặc định `auto`, `strict` chặn thêm TCP, `none` để tắt); sau đó
  worktree được diff lại và những gì lệnh kiểm tra thay đổi được xét như thay đổi của agent. Không
  tiến trình nào do agent hay lệnh kiểm tra khởi động sống lâu hơn nó (process group bị kết thúc).
- **Bằng chứng.** Lệnh git lỗi sẽ làm task tạm dừng (`EVIDENCE_ERROR`) thay vì cho ra diff rỗng.
  Patch được lưu giữ từng file từ đầu và ghi rõ phần bị lược. Attempt kết thúc sớm (quota, crash,
  timeout, runner chết) mà để lại thay đổi ngoài task sẽ chặn task (`SCOPE: …`), để lần resume
  không lấy chúng làm trạng thái gốc. File mà một attempt trước đã đụng tới được xét so với trạng
  thái gốc đầu tiên của task: thay đổi ngoài phạm vi nó để lại vẫn bị tính (`left by an earlier
  attempt: …`), còn file đã được trả về trạng thái lúc task bắt đầu thì không còn bị tính.
- **Duyệt.** Executor không tự approve được. Client hoặc reviewer agent approve; bridge chỉ tự
  approve khi workflow không có stage `review`. Task rủi ro cao, đụng path nhạy cảm, hoặc sửa chỉ
  dẫn cho agent (`CLAUDE.md`, `AGENTS.md`, `.claude/**`, `.codex/**`, `.envrc`, `.vscode/**`) cần
  con người duyệt trong terminal interactive. Muốn approve hoặc đóng task, mọi file mà attempt đã
  đụng vào phải còn đúng nội dung đã được kiểm chứng.
- **Process.** Agent và lệnh verification khởi chạy từ argv list trong process group riêng; khi
  timeout hoặc bị huỷ, bridge gửi SIGTERM rồi SIGKILL. Runner kiểm tra lệnh huỷ mỗi giây, ở bất kỳ
  process nào (kể cả CLI `execute`): nó kill agent hoặc lệnh kiểm tra đang chạy, bỏ các kiểm tra
  còn lại và giải phóng account, và `cancel` chờ việc đó xong rồi mới trả về. Process group mồ côi của runner đã chết bị kill ở lần khởi động
  sau, chỉ khi PID là process `codex`, `claude`, `opencode` hoặc `agy`.
- **Environment và output.** Biến có dạng credential (`*_API_KEY`, `*_TOKEN`, `*_SECRET*`,
  `*PASSWORD*`, `AWS_*`, và luôn luôn `SSH_AUTH_SOCK`, `*_DSN`, `*DATABASE_URL*`, `*CREDENTIALS*`,
  `KUBECONFIG`, `DOCKER_AUTH_CONFIG`, `*SECRET*`, `*_KEY`, `*_PAT`, `NETRC`, `*_AUTH`) bị xoá trước
  khi agent hoặc lệnh verification chạy. `env_deny` của project được cộng thêm vào mặc định, không
  thể bỏ chúng. Output được lưu đều đi qua bước che secret.
- **Chống đệ quy.** Mọi process agent và mọi lệnh verification nhận `AGENT_BRIDGE_AGENT=1`; server,
  CLI và Python API `Bridge` đều từ chối khởi động khi có biến này.
- **Audit.** Mọi lần chuyển trạng thái, attempt, quyết định định tuyến, review, thay đổi account
  và trạng thái workflow đều là một event trong `bridge.db`.

**Theo từng adapter:**

- **Codex CLI** chạy trong OS sandbox của nó (`workspace-write` hoặc `read-only`; không thể cấu
  hình `danger-full-access`), không có mạng, `/tmp` và `$TMPDIR` không ghi được, bỏ qua
  `~/.codex/config.toml`. Lượt plan và review chạy `read-only`. Lệnh của nó không đọc được kho
  credential của bridge và mọi `credential_paths` (một permission profile của Codex, đã probe
  trên macOS và Linux với Codex 0.169).
- **Claude CLI** dùng `--strict-mcp-config` (không MCP server), `--setting-sources ""`
  (không nạp settings của user/project), `--permission-mode dontAsk` và quyền Read/Glob/Grep.
  Với `allow_write: true`, Edit/Write vẫn giới hạn trong path của task, chặn path protected.
  Rule ghi đường dẫn tuyệt đối của project, nên `cd` trong Bash không làm rule lệch; đường dẫn
  project chứa dấu cách, dấu phẩy, ngoặc đơn, dấu nháy hoặc ký tự glob không viết được thành rule và lượt chạy Claude bị từ chối.
  Read/Edit giữ các permission rule hiện có, kể cả rule chặn đọc credential.
  Với `allow_bash: true`, Bash và tiến trình con chạy trong OS sandbox của Claude Code:
  không đọc được path credential (home của mọi account, registry homes, thư mục credential CLI
  global và file account/orchestrator riêng của project), chỉ ghi vào thư mục làm việc và
  `$TMPDIR`, không có mạng. Sandbox phải khả dụng; không được retry ngoài sandbox hay loại
  trừ lệnh. macOS Keychain vẫn truy cập được: `security` và `/usr/bin/security` chỉ bị chặn
  bằng permission rule, là trở ngại nhỏ chứ không phải ranh giới bảo mật. Các file khác mà
  user đọc được vẫn đọc được.
  Nên dùng Codex làm executor cho công việc không đáng tin cậy, vì các tool Read của Claude và
  chính tiến trình claude không bị OS sandbox giới hạn, và Bash trong sandbox vẫn truy cập được Keychain.
- **opencode và agy** chỉ đọc. opencode chạy với edit, bash, webfetch và thư mục bên ngoài bị
  chặn qua `OPENCODE_CONFIG_CONTENT`; agy chạy `--mode plan --sandbox` và vẫn giữ các tool trình
  duyệt mà CLI không tắt được. Probe không ghi file nào với cả hai; cả hai đều không có OS sandbox.
- **Tùy chọn `claude_hook_settings`** trong `.aok/settings.yaml` truyền một file settings chỉ chứa
  hook cho mọi lượt chạy Claude. Các hook này là code được tin cậy, chạy không có sandbox; tùy
  chọn này mặc định tắt.

**Credential.** Mỗi account dùng auth home riêng, tạo bằng một lần đăng nhập mới, không bao giờ
sao chép token của profile khác. Bridge chỉ đọc các event `rate_limits` của Codex trong
`<home>/sessions/**/rollout-*.jsonl`; không bao giờ đọc `auth.json` hay các file credential
khác của CLI. Token hoặc API key Claude nằm ngoài home được lưu trong macOS Keychain
(`credential: keychain`) hoặc, trên Linux, trong `~/.agent-bridge/credentials/<name>`
(`credential: file`, một file `0600` mà bridge từ chối nếu người khác đọc được). Đừng bao giờ để
token trong shell profile: `token_env` vẫn chạy, nhưng `config-check` cảnh báo. Bridge xóa các
biến `AGENT_BRIDGE_CLAUDE_*_TOKEN` khỏi môi trường của chính nó khi khởi động, redact đúng giá trị
của mọi secret đã nạp khỏi output được lưu, và trên Linux tự đặt non-dumpable. Agent Claude và
check trên macOS bị chặn đọc kho này (và mọi `credential_paths` trong `.aok/settings.yaml`), agent
Codex cũng vậy; check trên Linux vẫn đọc được (Landlock chỉ chặn ghi), và mọi process chạy dưới
user của bạn cũng vậy. Xem
[Credentials on Linux](docs/setup-mac-and-vm.md#credentials-on-linux).

**Mô hình tin cậy.** Mọi thứ kit chạy đều chạy với quyền user của bạn. Bước duyệt của con người
chống lại sai sót và việc model vượt quyền; nó không phải ranh giới chống lại code chạy dưới tên
bạn. Bất cứ thứ gì chạy được với quyền user của bạn đều ghi được database của bridge hoặc xoá
`AGENT_BRIDGE_AGENT`, nên các bước chỉ dành cho con người dựa vào việc agent bị giới hạn (sandbox
của Codex, permission rule của Claude, sandbox của verification), không dựa vào một bước kiểm tra
quyền bên trong bridge.

**Giới hạn đã biết:**

- Deny rule trong `.claude/settings.json` chỉ định hướng cho Claude Code, không phải ranh giới bảo
  mật. Việc kiểm tra terminal interactive cho lệnh chỉ dành cho con người có thể bị vượt qua nếu
  agent tự cấp một pseudo-terminal.
- Lệnh verification bị giới hạn bằng Landlock (Linux 5.13+) hoặc Seatbelt (macOS). Profile trên
  macOS chỉ ở mức best effort: nó giới hạn việc ghi và chặn các đường thoát đã biết qua launch
  services, nhưng cho phép mọi thứ khác. Khi thiếu backend, cả `auto` và `strict` đều từ chối
  chạy, và `health` báo NOT OK. Strict trên Linux cần Landlock ABI 4+ để chặn TCP. Chỉ chủ sở hữu
  mới chọn `none` trên host thực thi được hỗ trợ; Windows native vẫn bị chặn thực thi. Landlock
  chỉ giới hạn ghi, và chế độ `auto` vẫn có mạng.
- File ignore không phải cache và đầu vào được watch dùng fingerprint nội dung. Agent thay đổi file
  ignore nằm ngoài `allowed_paths` là vi phạm (trừ cache của công cụ); file ignore chỉ do lệnh
  verification để lại thì được liệt kê cho reviewer thay vì bị từ chối.
- Codex và Claude vẫn ghi file session của riêng chúng (`~/.codex/sessions`, `~/.claude.json`).
- Các file trong `.aok/` bị git-ignore và được bảo vệ khỏi AOK-managed writes; hãy coi chúng là bản
  sao tiện dụng, không phải đầu vào đáng tin cậy.
- Lock chỉ điều phối tiến trình AOK, không chặn editor hoặc tiến trình ngoài. Snapshot không phát
  hiện edit cùng file bị ghi đè trước khi chụp snapshot cuối. Khi cộng tác, đặt
  `runtime.require_linked_worktree: true` trong cấu hình dự án và dùng linked Git worktree riêng
  cho từng task ghi; checkout chính từ chối task ghi/verifier. Giữ checkout task độc quyền, review
  committed range và tích hợp Git có chủ đích; không tự merge. `VERIFIED` là bằng chứng kiểm tra
  snapshot, không phải chứng minh chống ghi đè nhiều writer trong cùng checkout.
- Quota của Claude chỉ biết được sau lượt chạy đầu tiên của account qua bridge; quota của Codex là
  snapshot từ session gần nhất, không phải truy vấn trực tiếp.
- Hành vi sandbox của Codex mới chỉ được kiểm chứng trên macOS.
- Chưa hỗ trợ: opencode hoặc agy làm executor, nhiều reviewer bỏ phiếu, và stage riêng cho role
  tùy chỉnh. Muốn thêm CLI khác cần viết một lớp con `Adapter` mới.

Chi tiết hơn: [docs/REPORT.md](docs/REPORT.md) (phiên bản CLI đã kiểm chứng, các probe và danh
sách giới hạn đầy đủ, tiếng Anh).

## Theo dõi

### Dashboard trong terminal

Chạy `aok` (hoặc `aok tui`) trong project. Dashboard làm mới task mỗi 3 giây và dò account riêng mỗi 30 giây. Trên execution host được hỗ trợ, dashboard có thể chạy hoặc tiếp tục task; khi thoát chỉ pause run do nó sở hữu. Windows native chỉ quan sát.

- **Search**, **Needs you** và **Tasks** trong pane tác vụ: thứ tự phân biệt phê duyệt con người,
  runner dừng, blocked, failed, paused, review và rework. Auto-approval không phải yêu cầu con người;
  runner đã dừng không được tính là active.
- **Evidence** ở giữa: tác vụ đã chọn, recorded checks, scope, diff và review.
- **Agents và Accounts** ở pane tài khoản: quota/login/slot đã ghi nhận, profile và CLI handoff.
  Dưới 112 cột dùng F1/F2/F3 chuyển pane và giữ nguyên ID đang chọn.

Nhấn **Enter** trên một dòng để xem các thao tác phù hợp; footer chỉ hiện các phím dùng được
cho dòng đang chọn.

<img alt="Thao tác cho task ở REVIEW" src="docs/artifacts/documentation-backfill/screens/dashboard-actions.svg" width="900">
<img alt="Đang chọn một account" src="docs/artifacts/documentation-backfill/screens/dashboard-account.svg" width="900">
<img alt="Terminal 80 cột: F1/F2/F3 chuyển pane" src="docs/artifacts/documentation-backfill/screens/dashboard-compact.svg" width="600">

| Phím | Thao tác |
|---|---|
| `Tab` / `Shift+Tab`, `↑` `↓` | Chuyển giữa các panel và dòng (dùng chuột cũng được) |
| `F1` / `F2` / `F3` | Tác vụ / chi tiết evidence / tài khoản |
| `F4` / `F5` | Dự án đã đăng ký / hướng dẫn provider và health |
| `Enter` | Thao tác cho task hoặc account đang chọn |
| `/` | Tìm task theo id, trạng thái, agent hoặc mục tiêu |
| `p` / `a` / `v` | Xem patch / approve task đang chờ con người / review task ở `REVIEW` |
| `c` / `m` | Huỷ task / chuyển sang agent khác (session mới) |
| `l` / `u` / `x` / `d` | Trên account: đăng nhập / mở shell bằng account đó (agy: hiện dòng `eval`) / đánh dấu sẵn sàng / xoá |
| `n` | Thêm account toàn máy (trên dòng home codex-switch: thêm home đó) |
| `s` | Settings; `e` trong đó mở `.aok/orchestrator.yaml` (hoặc `.aok/settings.yaml`) bằng `$EDITOR` |
| `?` / `q` | Danh sách phím / thoát |

### Các lệnh CLI xem nhanh

Các lệnh này in bảng trong terminal và in JSON khi có `--json` hoặc khi output được pipe:

```bash
aok health        # adapter, quota mỗi account, số task
aok agents        # role, agent và tình trạng sẵn sàng
aok usage         # giới hạn theo account: đã dùng, còn lại, thời điểm reset
aok account-list  # account và trạng thái login; --all thêm profile và CLI chưa dùng
aok list          # task của project này, mới nhất trước
aok tasks         # task của mọi project và worktree trên máy
aok status T0001  # trạng thái và thao tác tiếp theo
aok result T0001  # verification, review và evidence
```

<img alt="aok list" src="docs/artifacts/documentation-backfill/screens/cli-list.svg" width="900">
<img alt="aok account-list" src="docs/artifacts/documentation-backfill/screens/cli-accounts.svg" width="900">
<img alt="aok result: verification và review evidence" src="docs/artifacts/documentation-backfill/screens/cli-result.svg" width="900">
<img alt="Provider trong terminal" src="docs/artifacts/documentation-backfill/screens/dashboard-providers.svg" width="900">

[Ảnh runtime hiện tại](docs/artifacts/documentation-backfill/README.md) là CLI/Textual/Chromium thật
trên project fixture cô lập, không phải kết quả model thật hay duyệt visual của owner. Chụp lại bằng
`uv run python scripts/screenshots.py .workspace/docs-captures --web` từ checkout của kit; cài Node/Playwright pinned và giữ đường dẫn browser cache khi dùng HOME tạm. Không ghi đè evidence lịch sử.

### Companion Web / Mobile qua HTTPS riêng tư

`aok companion` chia sẻ dashboard chỉ đọc của các worktree đã chọn, sử dụng chứng chỉ TLS được thiết bị tin cậy và mã ghép nối dùng một lần. Không cho phép chạy Agent, phê duyệt hay mở terminal từ xa. Xem [hướng dẫn kết nối](docs/platforms.md#private-https-companion-web-and-native-mobile-client) và [app Android/iOS](mobile/README.md). Không mở listener ra Internet.

### Cửa sổ Desktop native tùy chọn

Có [quy trình tạo bộ cài QC native](distribution/USER-GUIDE.md) cho macOS (DMG), Windows (EXE), và Linux portable. Bản QC tự chứa Python, chưa có chữ ký phát hành production; Windows vẫn chỉ giám sát. Chỉ cài artifact có kết quả smoke tương ứng đã xác minh.

`aok desktop` dùng renderer native tùy chọn và dashboard loopback đã xác thực. Xem
[hướng dẫn cài đặt và giới hạn](docs/design/desktop.md). Lệnh bình thường cần phiên đồ họa;
Windows vẫn chỉ quan sát. Ảnh dưới là **kiểm thử QtWebEngine offscreen thực tế**, không phải
kiểm chứng desktop vật lý hoặc macOS/Windows.

<img alt="AOK Desktop QtWebEngine offscreen ở chế độ read-only" src="docs/artifacts/go-live-readiness/linux-offscreen/desktop-offscreen-overview.png" width="900">

### Dashboard web

`aok web [--port N] [--open]` phục vụ dashboard trên trình duyệt tại `127.0.0.1` (port
mặc định 8765; `--port 0` tự chọn port trống; Ctrl+C để dừng). URL được in ra là link dùng một
lần: mở nó sẽ cấp cho trình duyệt này một session cookie và link hết hiệu lực. Đừng chia sẻ link;
nếu link đã được dùng hoặc đã quá mười phút, hãy chạy lại lệnh.

<img alt="Trang tổng quan của dashboard web: task đang chờ bạn kèm lệnh để sao chép, việc đang chạy với thời gian đã dùng, và năng lực của các tài khoản cùng chính sách chuyển dự phòng khi hết quota" src="docs/artifacts/documentation-backfill/screens/web-overview-light.png" width="900">

Dashboard bao quát mọi dự án aok biết trên máy này cùng các git worktree của chúng. Thanh
bên liệt kê các view và các dự án; chọn một dự án sẽ thu phạm vi mọi view về dự án đó. Các view:

- **Inbox (mặc định).** Queue intervention/review theo thứ tự ưu tiên, nhận diện đúng project/checkout;
  inspector Evidence/Activity/Decision giữ queue trên desktop rộng, modal ở màn hình hẹp.
  Chọn tab hay task không tự submit quyết định.
- **Tổng quan.** Những gì đang chờ bạn, theo thứ tự ưu tiên của bridge, mỗi mục có lệnh để sao
  chép (phím `[` và `]` mở mục trước hoặc sau); các task đang chạy với thời gian đã dùng so với
  timeout; từng tài khoản với trạng thái, số slot đang bận và quota còn lại; chuyển dự phòng khi
  hết quota có đang bật hay không; và các dự án.
- **Tác vụ và Bảng.** Bảng có ô tìm kiếm và tab trạng thái (bộ lọc dự án và worktree chỉ hiện khi
  có nhiều hơn một; cột nào chỉ lặp một giá trị sẽ bị ẩn), và board với các cột Cần xử lý, Đang
  duyệt, Đang chạy và Trong hàng đợi, việc đã xong được thu gọn bên dưới.
- **Workflow và Cài đặt.** Thành viên workflow, trạng thái phụ thuộc và evidence thực; handoff cấu hình/provider trên host.
- **Tài khoản.** Mỗi tài khoản một dòng: sẵn sàng, hết quota hoặc cần đăng nhập, từng cửa sổ quota
  là một thanh đo kèm thời điểm đặt lại, số slot đang dùng và các agent trên tài khoản đó; chính
  sách chuyển dự phòng của từng dự án và các lần chuyển tự động gần đây, mỗi dòng mở task tương ứng.
- **Ngăn chi tiết task.** Trạng thái, thanh tiến trình vòng đời, việc tiếp theo kèm lệnh, kết quả
  từng lệnh kiểm tra (đạt hoặc không), vi phạm phạm vi, file thay đổi, báo cáo do agent cung cấp, review,
  các lần chạy và log trực tiếp; các trường thô nằm trong *Chi tiết kỹ thuật*. Task đang chọn nằm
  trong URL nên mở lại được bằng link. Mục Thao tác cho phép duyệt task ở REVIEW (phê duyệt, làm
  lại hoặc chặn, kèm ghi chú), chạy task READY, tiếp tục task ở REWORK, FAILED hoặc PAUSED với
  phản hồi tùy chọn, và hủy bất kỳ task nào chưa kết thúc kèm lý do.

Dashboard làm mới mỗi 3 giây; khi không kết nối được bridge, nó báo rõ và giữ dữ liệu cuối cùng
trên màn hình. Theme sáng, tối hoặc theo hệ thống và tiếng Anh hoặc tiếng Việt nằm trong view Cài
đặt; trên điện thoại thanh bên mở từ nút menu và mỗi task là một dòng gọn. Trạng thái
luôn có ký hiệu và nhãn, không chỉ dựa vào màu. [Ảnh hiện hành](docs/artifacts/documentation-backfill/README.md) chưa thay cho owner visual acceptance. Quy tắc thiết kế và các bước kiểm tra accessibility
nằm trong [docs/design/web-dashboard.md](docs/design/web-dashboard.md) (chỉ có bản tiếng Anh).

<img alt="View Tài khoản với theme tối: quota và trạng thái routing đã ghi nhận" src="docs/artifacts/documentation-backfill/screens/web-accounts-dark.png" width="900">
<img alt="Inbox: hàng đợi và evidence theo đúng project/checkout" src="docs/artifacts/documentation-backfill/screens/web-inbox-review.png" width="900">
<img alt="Workspace workflow thực tế: task đã đăng ký và bằng chứng" src="docs/artifacts/documentation-backfill/screens/web-workflows-light.png" width="900">

<img alt="Ngăn chi tiết task với thanh vòng đời, bước tiếp theo và bằng chứng xác minh trước khi duyệt" src="docs/artifacts/documentation-backfill/screens/web-drawer-light.png" width="640"> <img alt="Trang tổng quan trên điện thoại với nút menu" src="docs/artifacts/documentation-backfill/screens/web-mobile-light.png" width="240">

Dashboard web mở từng `bridge.db` bằng SQLite `mode=ro` và chỉ đọc trạng thái và quota của tài
khoản từ database đó và cấu hình dự án (không bao giờ gọi thử CLI hay đọc thư mục home của tài
khoản). Các thao tác của nó chạy đúng các lệnh CLI bạn sẽ gõ (`aok review`, `execute`,
`resume`, `cancel`); phê duyệt của con người cho task rủi ro cao, việc chuyển agent và các lệnh tài
khoản vẫn chỉ làm trong terminal. Mỗi thao tác cần session cookie, body JSON và request cùng
origin; `aok web --read-only` ẩn các thao tác và từ chối chúng. Nó chỉ lắng nghe trên
`127.0.0.1` và từ chối các header `Host` khác. Mô hình đe dọa nằm trong
[docs/design/web-dashboard.md](docs/design/web-dashboard.md#threat-model) (chỉ có bản tiếng Anh).

## Xử lý sự cố

| Triệu chứng | Nguyên nhân và cách xử lý |
|---|---|
| `aok: command not found` | Chạy `uv tool update-shell` rồi mở shell mới. |
| `not a git repository` hoặc `Target must be a git work tree` | Bridge chỉ chạy trong git repository; chạy `git init` hoặc chuyển thư mục. |
| `claude mcp list` hiện `aok: ⏸ Pending approval` | Mở `claude` trong thư mục một lần và trust nó. |
| Lỗi `config-check` | Thông báo nêu đúng field; sửa `.aok/orchestrator.yaml`. |
| `health` báo NOT OK | Thiếu adapter CLI hoặc CLI chưa đăng nhập, một file protected khác với `HEAD` hoặc vẫn giữ nội dung một task bị dừng đã ghi vào (`protected_dirty`), hoặc thiếu sandbox verification được yêu cầu (`verify_unconfined`, xem `verify_sandbox`). `health` liệt kê từng nguyên nhân kèm cách sửa trong `problems`, và dấu QUOTA/AUTH của account trong `warnings`; con người đăng nhập hoặc kiểm tra file đó. |
| `no eligible executor agent (…)` | Mọi executor đều bị tắt, bận hoặc không sẵn sàng; lý do được liệt kê theo từng agent. |
| Task `PAUSED` với `QUOTA` hoặc `AUTH` | Chờ cửa sổ quota reset hoặc sửa login; sau đó chạy `aok account-clear <name>` nếu dấu vẫn còn, rồi resume. Khi bật quota fallback, resume có thể chuyển task sang account khác. |
| Task `PAUSED` với `INTERRUPTED` | Runner bị dừng bằng tín hiệu hoặc đã chết; `bridge_resume_task` tiếp tục session, `cancel` huỷ nó. |
| Task `PAUSED` với `SESSION_LOST` | Phiên provider đã mất; dùng `aok resume <id> --fresh-session` hoặc MCP/SDK `fresh_session=true`. Không reset contract, evidence, attempt budget hoặc bypass external-effect latch. |
| Event `agent_review_failed` | Reviewer agent gặp lỗi; task chờ ở `REVIEW` để gọi `bridge_review_task`. |
| Workflow `WAITING` | `detail.waiting` và trạng thái task cho biết cần xử lý gì; xử lý xong thì chạy lại `bridge_run_workflow`. |
| `ConflictError … already writing` | Mỗi worktree chỉ một tiến trình ghi; chờ, hoặc dùng worktree khác. |
| `account … busy in another bridge process` | Slot chạy song song của account đang được dùng ở nơi khác. Task không ghim sẽ được định tuyến sang agent khác, và workflow chờ slot tối đa `routing.slot_wait_s` (mặc định 1800 s); task ghim vào account này vẫn ở `READY` và không mất attempt, nên chạy lại khi có slot trống. |
| `REWORK` với `outside allowed paths` | Executor sửa file ngoài phạm vi task; đọc patch rồi yêu cầu rework. File mà một attempt trước để lại khiến mọi attempt sau không vào được `REVIEW` (`left by an earlier attempt: …`) cho tới khi được khôi phục. |
| `health` cảnh báo storage legacy | Migrate bằng `aok storage status`, rồi `storage migrate --apply` ([chi tiết](docs/configuration.md#migrating-and-maintaining-state)). |

## Câu hỏi thường gặp

**Có cần API key không?** Không. Mọi agent có thể chạy bằng login subscription trong auth home
riêng. API key là tùy chọn: account Claude có thể dùng API key của Console thay cho token
subscription, và account Codex có thể đăng nhập bằng `account-login --with-api-key` (xem
[Accounts](docs/configuration.md#accounts)). Các account này tính phí theo token và không báo
cửa sổ 5 giờ hay tuần, nên hãy giới hạn bằng `budget_usd`.

**Agent có tự approve việc của mình được không?** Không. Executor không approve được. Client,
reviewer agent hoặc (khi không có stage `review`) bridge sau khi mọi gate đều qua mới approve;
việc rủi ro cao phải chờ con người trong terminal.

**Dùng được mà không có Codex không?** Được. Ví dụ [`claude-executor`](examples/claude-executor.yaml)
chạy Claude Code headless làm executor. Codex vẫn là executor nên dùng vì nó chạy trong OS sandbox.

**Nhiều task chạy cùng lúc được không?** Giữa các project và worktree thì được, tối đa
`max_concurrency` của từng account. Trong một worktree, mỗi lúc chỉ một task được ghi; xem
[Lộ trình](#lộ-trình).

**Chạy bộ test có tốn quota không?** Không. `scripts/check.sh` dùng agent CLI giả. Chỉ các smoke
test tùy chọn mới gọi CLI thật.

**Đây có phải sandbox cho code không đáng tin cậy không?** Không. Kit thu hẹp những gì agent
được làm và kiểm chứng những gì agent đã làm; xem [mô hình tin cậy](#mô-hình-bảo-mật-và-giới-hạn).

**Dữ liệu của tôi nằm ở đâu?** Trạng thái task, log và audit event nằm trên máy bạn, trong
`~/.agent-bridge/`. Kit không thêm telemetry; các agent CLI vẫn giao tiếp với provider của chúng
như bình thường.

## Lộ trình

Các mục dưới đây chưa được triển khai. Chúng được liệt kê để người dùng biết hướng đi.

- **Đã lên kế hoạch:** task ghi song song, mỗi task trong một git worktree riêng, kết quả gộp vào
  một branch để con người merge ([bản kế hoạch nháp](docs/plans/parallel-worktrees.md), tiếng Anh).
- **Đang cân nhắc:** nhiều reviewer bỏ phiếu; stage cho role tùy chỉnh; đưa lỗi CI và comment
  review của pull request về lại executor phụ trách task; thông báo khi task cần con người.

Ý tưởng và bình chọn xin gửi qua [GitHub Issues](https://github.com/leetuanbmt/agent-orchestration-kit/issues).

## Phát triển và kiểm thử

```bash
uv sync                          # .venv cục bộ của project với Python 3.12+
scripts/check.sh                 # toàn bộ test với CLI giả (tất định, không tốn quota)
scripts/check.sh --with-health   # thêm yêu cầu `aok health` báo OK
scripts/check.sh --e2e           # thêm bộ test end-to-end trong tests/qa (thêm khoảng 3 phút)
```

Bộ test end-to-end điều khiển CLI `aok` thật, MCP server qua stdio và dashboard web trong
Chromium (Node Playwright; bỏ qua nếu không có) với các agent CLI giả, mỗi test trong một `HOME`
và git repository dùng một lần. Các test case và kết quả mới nhất:
[docs/qa/e2e-test-cases.md](docs/qa/e2e-test-cases.md); phát hiện:
[docs/qa/e2e-qa-report.md](docs/qa/e2e-qa-report.md) (tiếng Anh).

Smoke test tùy chọn với CLI thật sẽ tốn quota của bạn:

```bash
CODEX_SMOKE=1 uv run pytest -m real_codex                                        # hai lượt Codex thật
CLAUDE_SMOKE=1 uv run pytest tests/e2e/test_real_claude_smoke.py                 # một lượt review bằng Claude thật
OPENCODE_SMOKE=1 AGY_SMOKE=1 uv run pytest tests/e2e/test_real_other_smoke.py    # review bằng opencode / agy thật
```

Các CLI giả trong `tests/fakes/` (`codex`, `claude`, `opencode`, `agy`) nói đúng giao thức JSONL và
stream-json thật. Bộ test bao phủ các cấu hình đi kèm, định tuyến, ghim agent, affinity, quota
fallback, giới hạn rework, reviewer lỗi, validate config, cô lập account, slot chạy song song,
ánh xạ legacy, nâng cấp schema, migrate storage, account toàn máy và các dashboard.

## Tài liệu khác

| Tài liệu | Nội dung |
|---|---|
| [docs/setup-mac-and-vm.md](docs/setup-mac-and-vm.md) | Cài đặt từng bước trên Mac và trên VM Linux từ xa, với token subscription hoặc API key của Claude (tiếng Anh) |
| [docs/configuration.md](docs/configuration.md) | Mọi key của `orchestrator.yaml` và `.aok/settings.yaml`, account, quota, quota fallback, nơi lưu trạng thái và migration (tiếng Anh) |
| [docs/cli-reference.md](docs/cli-reference.md) | MCP tool kèm tham số, mọi lệnh CLI và các lệnh chỉ dành cho con người (tiếng Anh) |
| [docs/REPORT.md](docs/REPORT.md) | Báo cáo build: phiên bản CLI đã kiểm chứng, probe bảo mật, giới hạn đã biết (tiếng Anh) |
| [docs/audits/executive-summary.md](docs/audits/executive-summary.md) | Audit kiến trúc, bảo mật và độ tin cậy kèm bản tái hiện (tiếng Anh) |
| [CHANGELOG.md](CHANGELOG.md) | Lịch sử phát hành |

## Đóng góp và giấy phép

Mọi đóng góp đều được hoan nghênh: báo lỗi, sửa tài liệu và adapter mới. Đọc
[CONTRIBUTING.md](CONTRIBUTING.md) (tiếng Anh) để biết cách thiết lập, lệnh test và quy ước. Tóm
lại: chạy `scripts/check.sh`, thêm mục vào `CHANGELOG.md` dưới *Unreleased*, và giữ README này
đồng bộ với [README.md](README.md).

Nếu kit hữu ích với bạn, một star sẽ giúp người khác tìm thấy nó.

Phát hành theo [giấy phép MIT](LICENSE) © leetuanbmt.
