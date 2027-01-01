# 01. Cài đặt, cấu hình và vận hành AOK

Hướng dẫn này áp dụng cho `develop` có canonical `.aok/settings.yaml`; các bản cũ cần migration trước khi đổi runtime settings. Các lệnh sử dụng tên chính thức `aok`; không có alias CLI cũ. AOK là một runtime Python cục bộ, độc lập với IDE; không cần cài tất cả AI provider và không cần server Web riêng.

> **Mục tiêu onboarding:** cài AOK → chọn đúng execution host → cài và đăng nhập đúng một provider đủ dùng → thiết lập repo → kiểm tra `doctor/config-check/health` → chạy một task nhỏ có test thật. Chỉ thêm agent, account hoặc review thứ hai khi có lý do.

## 1. Chọn nền tảng và cách sử dụng

| Nền tảng | CLI / TUI | Web dashboard | AI execution, MCP, SDK |
|---|---|---|---|
| macOS, Linux | Cài và vận hành trực tiếp | Localhost, hành động theo gate | Execution host nếu provider, auth, sandbox, Git đạt preflight |
| Windows native | Cài, setup và quan sát | Chỉ xem | Native execution, approval, login qua bridge và recovery bị chặn; MCP/SDK observer |
| Windows + WSL2 | CLI/TUI chạy trong distro Linux | Trình duyệt Windows kết nối localhost WSL khi host forwarding phù hợp | Cài mọi runtime, repo và auth trong WSL2; kiểm chứng kernel/confinement trên máy thật |
| Web có local host | Không cần CLI trong browser | Dashboard kết nối AOK trên chính host | Host thực thi, không phải browser |
| Browser độc lập / public SaaS | Không tự cài/execution | Chưa có backend hosted | **BLOCKED**, chưa có remote/multi-tenant control plane |

Không dùng Windows native như execution host bằng cách bỏ qua policy. Không public port Web, không chia sẻ live SQLite/credential home giữa Windows và WSL, không dùng chung credential của người khác. Xem [ma trận nền tảng](../platforms.md).

## 2. Cài AOK

### 2.1. macOS / Linux / WSL2

Điều kiện: Git và [uv](https://docs.astral.sh/uv/) đã cài từ nguồn chính thức, có Python 3.12+ (uv có thể quản lý Python), quyền cài tool của người dùng. Không cần sudo để cài AOK.

Khuyến nghị người dùng bình thường cài package **không editable**, ghim commit đã review. Ví dụ dùng develop để QC local. Với rollout, thay develop bằng commit/tag đã review và ghi exact SHA; không dùng bản cũ chưa hỗ trợ .aok/settings.yaml.

```sh
git --version
uv --version
uv tool install "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@develop"
uv tool update-shell
```

Mở terminal mới nếu `aok` chưa có trong PATH:

```sh
aok --help
aok doctor --no-auth
aok provider list
```

`doctor --no-auth` chỉ discovery, không kiểm tra login của provider. `provider list` không tải mạng, không chạy model, không đăng nhập. Nếu thiếu Git/uv, cài đúng bản chính thức của hệ điều hành trước. Không paste token Git vào URL hoặc lệnh.

Cài từ wheel đã review là lựa chọn tương đương. Trong checkout AOK đã ghim commit, chạy:

```sh
uv sync --locked
uv build --wheel
uv tool install ./dist/agent_orchestration_kit-0.1.0-py3-none-any.whl
```

Tên wheel trên tương ứng version 0.1.0 của baseline. Nếu dùng một checkout để **phát triển AOK** thay vì cài cho người dùng, `uv sync --locked` rồi chạy `uv run aok --help`. Cài editable chỉ phù hợp khi chấp nhận tool thay đổi theo checkout; không trộn nó với bản non-editable cùng tên.

### 2.2. Windows native và WSL2

Native PowerShell: cài Git/uv, dùng cùng lệnh `uv tool install` và `uv tool update-shell`, mở PowerShell mới; `aok doctor --no-auth` phải cho biết giới hạn observer. Setup repo, đọc tasks và `aok web --read-only` vẫn sử dụng được; không chạy executor.

Để thực thi, người dùng cài WSL2 theo hướng dẫn Windows (có thể cần quyền quản trị và restart):

```powershell
wsl --install -d Ubuntu
wsl --list --verbose
```

Hoàn tất thiết lập distro và xác nhận VERSION là 2. Mở Ubuntu, cài Git/uv và AOK **trong distro**, sau đó cài provider trong distro. Khuyến nghị repo nằm tại `~/work/` trên Linux filesystem; không đặt auth home hoặc state DB dùng chung với native Windows. Kiểm tra `aok doctor` trên WSL thật và chỉ tiếp tục khi execution capabilities phù hợp. Việc native Windows observer pass không đồng nghĩa WSL2 native execution pass.

## 3. Chọn provider: cài đúng một provider đủ dùng

| Tên lệnh `provider` | ID trong accounts | Adapter | Quyền trong AOK |
|---|---|---|---|
| `codex` | `openai` | `codex-cli` | Planner/reviewer đọc; executor sandboxed writer |
| `claude` | `anthropic` | `claude-cli` | Đọc; ghi phải opt-in `allow_write`, Bash tắt mặc định |
| `agy` (Antigravity) | `google` | `agy-cli` | Chỉ đọc; không dùng làm executor |
| `opencode` | `opencode` | `opencode-cli` | Chỉ đọc; không dùng làm executor |

### 3.1. Cài và cập nhật runtime

```sh
aok provider list
aok provider guide codex
aok provider plan codex --version latest
aok provider install codex --version latest
aok provider list
```

`plan` tra release và checksum mà chưa cài; `install` là thao tác người dùng chủ động, có thể tải mạng. Review release tag và digest, dùng `--version` với đúng tag đã duyệt thay vì `latest` cho rollout cần tái lập. Native package được quản lý trên host/kiến trúc phù hợp cho Codex và OpenCode, chỉ khi upstream cung cấp package/checksum được hỗ trợ.

Claude Code và Antigravity vẫn cần installer chính thức của vendor nếu chưa có. Dùng:

```sh
aok provider guide claude
aok provider install claude
aok provider guide agy
aok provider install agy
```

Hai lệnh install sau có thể báo đã phát hiện runtime vendor hoặc yêu cầu người dùng cài theo URL chính thức; **không** phải toàn bộ provider đã cài tự động. Với OpenCode, `aok provider guide opencode` giải thích hỗ trợ và `aok provider install opencode` chỉ dùng khi muốn planner/reviewer đó. Đọc kết quả `provider list`: executable có mặt không đồng nghĩa authenticated hay thực thi đúng.

Nếu vendor đã cài binary ở vị trí riêng và AOK không trust được, người dùng kiểm tra nguồn rồi pin tuyệt đối (thay đường dẫn mẫu bằng executable thật, nằm ngoài repo):

```sh
aok provider adopt claude /absolute/path/to/claude
aok provider health claude
```

`adopt` xác lập pin; nếu binary thay đổi hoặc mất, AOK fail closed. Không adopt executable từ worktree, không pin wrapper không rõ nguồn. `aok provider forget claude` chỉ bỏ pin, không xóa binary. Update vendor-managed bằng installer/updater chính thức, sau đó xác nhận lại pin nếu cần.

```sh
aok provider update codex
aok provider update
```

Update chỉ tác động runtime đã được AOK quản lý; không cài provider mới, không update thay cho vendor, không đăng nhập. Sau update kiểm tra `aok doctor --no-auth` và chạy pilot. Rollback runtime đã cài bằng `aok provider use codex <tag-đã-cài>` (đổi placeholder thành tag có thật).

### 3.2. Authentication và subscription

Chỉ người dùng thật đăng nhập bằng terminal interactive, dùng cơ chế của provider. Không upload OTP, khóa, token hoặc nội dung auth home vào chat/task/log/Git. Native subscription login và API key tính phí riêng, không tự chuyển đổi được. AOK không proxy subscription, không cung cấp quota của provider, không vượt rate limit.

Ví dụ sau khi project đã khai báo account ở mục 4:

```sh
aok provider auth codex --account codex-work
aok account-verify codex-work
aok provider health codex
```

Hoặc nếu chọn Claude-only:

```sh
aok provider auth claude --account claude-work
aok account-verify claude-work
aok provider health claude
```

`--account` phải trỏ account có thật, đúng provider. Không truyền account thì `provider auth` chọn project/machine account theo tên <provider>-work hoặc tạo machine login riêng nếu cần; login machine không tự đăng ký làm executor của mọi project. OpenCode dùng global login của nó. Trên host không có browser, tùy provider hỗ trợ, người dùng có thể dùng `aok provider auth codex --account codex-work --device-auth`.

`aok provider health` kiểm tra trạng thái auth của runtime tin cậy, không gọi model hay probe dựa trên secret checkout. Nếu credential-backed account báo `NOT_CHECKED`, dùng `aok account-verify <account>`. Claude API key/setup-token có cơ chế Keychain (macOS) hoặc private file; dùng lệnh `aok account-set-token <account>` qua prompt của người dùng, không truyền secret qua argv. Xem [account và credential](../configuration-guide.md#claude-with-a-long-lived-token-or-an-api-key).

## 4. Thiết lập repository

`aok init` tạo `.aok/settings.yaml` nếu chưa có cấu hình. Dự án còn JSON cũ: dùng `aok config-migrate` preview rồi human `aok config-migrate --apply` để backup, chuyển sang YAML và loại bỏ file legacy. Nếu cả hai file active tồn tại, AOK từ chối ambiguity; không tự xóa giá trị chưa review.

### 4.1. Existing project (brownfield)

Thực hiện từ worktree đúng, kiểm tra branch/base và thay đổi sẵn có trước. Nếu branch trước chưa merge, tạo branch mới từ branch phụ thuộc đó, không mặc định `main`. Không reset, checkout đè, xóa hay stash thay đổi khi chưa biết tác động. Ví dụ trên branch base đã chọn, khi worktree sạch:

```sh
cd /path/to/project
git status --short
git rev-parse HEAD
git switch -c chore/aok-setup
aok init
git status --short
git diff --check
git diff
aok config-check
```

`init` merge thiết lập MCP và Claude Code, đóng gói skill và rule theo project, thêm `.aok/`; không sửa config toàn cục. File đã sửa được backup/giữ hoặc báo xung đột. Không dùng `--force` khi chưa review conflict; kiểm tra cả file untracked trước khi commit. Nếu đã có harness, coi nó như cấu hình cần audit, không thay toàn bộ. Chỉ commit file project cần chia sẻ, không commit account/auth/token.

### 4.2. Greenfield

Khởi tạo repo mới riêng, commit baseline hợp lệ với Git identity của mình, rồi chạy `aok init`. Ví dụ shell Linux/macOS/WSL:

```sh
mkdir my-new-project
cd my-new-project
git init -b main
printf '# My new project\n' > README.md
git add README.md
git commit -m "chore: establish project baseline"
aok init
aok config-init
```

Nếu repo đã có Git/history, không chạy `git init` hay tạo lại file. `aok init` không tạo cấu hình orchestrator; `config-init` không tham số liệt kê mẫu, chưa ghi file.

### 4.3. Lựa chọn mẫu theo workflow

Chạy một **trong** các lựa chọn (terminal interactive). Chỉ chạy `config-init <example>` nếu cả hai file account/orchestrator chưa tồn tại. Với setup có sẵn, `config-check` và `config-migrate` preview trước khi sửa, không ghi đè.

| Nhu cầu | Mẫu | Runtime cần |
|---|---|---|
| Bắt đầu với một Codex account | `single-agent` | Codex |
| Chỉ Claude Code | `single-claude` | Claude, scoped write |
| Codex, chỉ gate tất định | `gates-only` | Codex (login mặc định của mẫu; cấu hình account riêng nếu cần) |
| Codex plan/review, Claude implement | `claude-executor` | Codex + Claude |
| Claude headless plan/review, 2 Codex executors | `orchestrator` | Claude + Codex với các account đã khai báo |
| AGY planner, Codex executor, OpenCode reviewer | `other-reviewers` | AGY + Codex + OpenCode; model phải khả dụng thật |
| Account/quota và failover theo vai trò | `account-limits` | Theo danh sách account của mẫu |

Khuyến nghị khởi động nhỏ, một provider. Ví dụ Codex-only trên execution host:

```sh
aok config-init single-agent
aok config-check
aok provider auth codex --account codex-work
aok account-verify codex-work
aok agents
aok health
```

Claude-only: dùng `aok config-init single-claude` và login `claude-work` ở mục 3. Không cần Codex nếu chọn Claude-only đúng mẫu. AGY-only không đủ executor ghi theo adapter hiện tại; mẫu `other-reviewers` có cả Codex writer và OpenCode reviewer. Trong mẫu đó các account là `gm` (AGY), `codex-work` (Codex), `oc` (OpenCode); người dùng đăng nhập từng account nếu chọn thật. Bỏ các role không có runtime khả dụng bằng chỉnh cấu hình có review, không yêu cầu AOK giả PASS. Xem [ví dụ cấu hình](../configuration.md#shipped-examples).

### 4.4. Cấu hình, thêm account, giảm chi phí

| File | Trách nhiệm / ownership |
|---|---|
| `.aok/settings.yaml` | Runtime/sandbox/verification/business pins dưới `runtime`; chọn host workspace/plugin dưới `integrations`; semantic paths dưới `artifacts.paths`. File duy nhất cho project settings, tracked và owner review. |
| `.aok/accounts.yaml` | Account của project, home/login reference, concurrency, quota. Không chứa secret, không commit. |
| `.aok/orchestrator.yaml` | Agent, account mapping, adapter, role, workflow, routing. Local, không commit theo mặc định của kit. |
| `.aok/logs/` | Bản export log redacted do human yêu cầu; ignore Git. Live DB/logs vẫn ở kho riêng ngoài worktree. |
| `.aok/backup-*/` | Backup migration/setting, private, ignore Git. |
| `~/.agent-bridge/` (hoặc `AGENT_BRIDGE_HOME`) | Machine registry, auth homes, state/mutex/log ngoài repo. Owner quản lý. |

Các lệnh sau dành cho cấu hình orchestrator **đã tồn tại** và tên mới chưa bị dùng, do người dùng chạy:

```sh
aok project-account-add codex-review --provider openai
aok account-login codex-review
aok project-agent-add agent-codex-review --account codex-review --role reviewer
aok project-agent-add agent-codex-review --account codex-review --role reviewer --apply
aok project-account-limits codex-review --five-hour-pct 80 --weekly-pct 90
aok config-set accounts.codex-review.max_concurrency 1
aok config-set accounts.codex-review.max_concurrency 1 --apply
aok config-check
aok agents
aok health
aok usage --json
```

Hai lệnh thiếu `--apply` của `project-agent-add` và `config-set` chỉ preview. `--apply` backup cấu hình rồi ghi, người dùng duyệt. `project-account-add` ghi account riêng, chưa cấp quyền agent; lệnh thêm agent thực hiện bước riêng. `max_concurrency` giới hạn slot account, không tự tăng quota. Auth home phải tuyệt đối hoặc `~/...`, độc lập và ngoài project. Nếu registry đã có login `work`, dùng `aok project-account-add shared --login work` thay vì tạo/copy token mới (thay tên cho phù hợp).

Giảm token/chi phí bằng rule ngắn, scope hẹp, một executor mặc định, kiểm chứng máy thay cho review LLM lặp. `workflow.review_policy: risk_based` chỉ bỏ reviewer LLM cho low-risk khi lệnh verification **chính xác** nằm trong `trusted_verification` do owner duyệt; danh sách mặc định rỗng. Không biến mọi test thành trusted, không giảm loại test để đạt mục tiêu token. Multi-agent chỉ khi có kiểm tra độc lập hoặc công việc song song thực sự; không cho hai writer sửa cùng worktree. Dùng `aok usage` và phân biệt `actual/estimated/unavailable`; không suy giá subscription từ token và không tự chuyển quota fallback khi auth lỗi.

## 5. Cách gọi AOK từ CLI, TUI, Web, MCP, skills và SDK

### 5.1. CLI / TUI / Web

Trong repo đã setup:

```sh
aok health
aok list
aok tui
```

Thoát TUI theo UI của terminal. Lệnh `aok` không tham số tương đương TUI trong terminal interactive. Web chỉ nghe loopback, không phải backend remote hay một browser executor:

```sh
aok web --open
# Chế độ chỉ xem nếu chỉ theo dõi/observer:
aok web --read-only --port 0
```

Hai lệnh Web là lựa chọn riêng; dừng server trước khi mở lại nếu cần. Dùng URL/session đăng nhập một lần do lệnh trả về, không chia sẻ cho người khác. `--port 0` chọn cổng trống. Trình duyệt không tự đọc mọi file, không chạy terminal/Git tùy ý, không tự đăng nhập provider; tất cả action được host giới hạn. Trên WSL2 dùng local forwarding đúng host. Public HTTPS, remote execution, multi-tenant/RBAC không phải capability đã triển khai.

### 5.2. MCP và AI host adapter

`aok serve` là MCP stdio cục bộ. Không mở HTTP public. Với Claude Code, `aok init` thêm server `aok` vào `.mcp.json`, skill vào `.claude/skills/`; Claude Code cần PATH đúng và người dùng trust project theo UI host. Sau khi khởi động host, kiểm tra tool `bridge_health` thật sự khả dụng.

Chọn host và format trong `.aok/settings.yaml` (OpenCode/generic/plugin cần bật nếu muốn); dùng `aok integrations check --project .` trước và sau merge workspace. Với Claude Code, Codex, Antigravity, OpenCode hoặc host khác, xuất một **pack project-bound** vào thư mục mới, không overwrite global settings. Ví dụ shell POSIX, chạy tại root project (chọn chỉ host sử dụng, hoặc format khác nếu cần):

```sh
aok integrations list
# Workspace export:
aok integrations export codex /tmp/project-codex --project .
aok integrations export antigravity /tmp/project-agy --project .
aok integrations export claude /tmp/project-claude --project .
## Enable OpenCode in .aok/settings.yaml first, if needed
# aok integrations export opencode /tmp/project-opencode --project .
# aok integrations export generic /tmp/project-generic --project .
# HOẶC plugin export cho host hỗ trợ, không cài cả hai format của cùng host:
# aok integrations export claude /tmp/project-claude-plugin --project . --format plugin
# aok integrations export codex /tmp/project-codex-plugin --project . --format plugin
# aok integrations export antigravity /tmp/project-agy-plugin --project . --format plugin
```

Thư mục cha phải có thật, output chưa tồn tại; trên Windows native đổi `/tmp/...` sang path staging có thật. Kiểm tra SHA-256 manifest và nội dung rồi cài/merge workspace config thủ công hoặc theo local-plugin workflow chính thức của host. Không thay file host khác đã có, không ghi đè config/skill/rule cũ. Pack chứa đường dẫn tuyệt đối của repo và `BRIDGE_PROJECT_ROOT`, không publish pack này; regenerate khi move repo.

- Claude workspace: `.claude/skills`, `.claude/agents`, `.mcp.json`; plugin có manifest `.claude-plugin/plugin.json`.
- Codex workspace: `.agents/skills`, `.codex/agents/*.toml`, `.codex/config.toml`; plugin portable skills/MCP không chứng minh custom-agent discovery.
- Antigravity workspace: `.agents/skills`, `.agents/agents`, `.agents/mcp_config.json`; hỗ trợ staged Agent Plugins 1.0.
- OpenCode workspace V2: `.agents/skills`, `.opencode/agents`, `opencode.json`; không xuất plugin.
- Generic: skill và MCP stdio config để import thủ công.

Sau cài phải xác minh **bằng host thật**: có discover skill/agent và MCP tools, gọi `bridge_health`, `bridge_list_agents`, thực hiện một scoped smoke task, kiểm tra result/test. Export PASS không đồng nghĩa host discovery, login hoặc execution PASS. Xem [tích hợp](../integrations.md) và [tham chiếu MCP](../cli-reference.md#mcp-tools). Nếu không có MCP tool trong phiên đang dùng, không bịa tool call; dùng CLI hoặc hướng dẫn người dùng kết nối.

### 5.3. Python SDK và API

Cài AOK vào môi trường Python 3.12+ của ứng dụng tích hợp, ví dụ từ uv project đã tạo:

```sh
uv add "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@develop"
```

SDK gọi cùng service/gate với local CLI/MCP, không cấp quyền account administration hoặc human approval. Ví dụ **technical bug fix đã xác nhận không đổi nghiệp vụ** (thay objective, file, test bằng project thật; đường dẫn mẫu phải tồn tại và lệnh đã được owner chấp thuận):

```python
import asyncio

from bridge.sdk import BridgeClient, TaskSpec, State


async def run(project: str):
    async with BridgeClient(project) as client:
        task = await client.create_task(TaskSpec(
            kind="bug",
            objective="Fix the reproduced isolated calculation regression",
            allowed_paths=["src/calc.py"],
            acceptance_criteria=["The existing independent regression test passes"],
            verification_commands=["python -m pytest tests/test_calc.py"],
            risk_level="medium",
        ))
        task_id = task["task_id"]
        await client.execute_task(task_id)
        result = await client.task_status(task_id, wait_s=20)
        while result["state"] in {State.RUNNING, State.VERIFYING}:
            result = await client.task_status(task_id, wait_s=20)
        return await client.task_result(task_id)


print(asyncio.run(run("/path/to/project")))
```

Không chạy song song SDK owning client với CLI/MCP owning client cùng project. Giữ async context mở cho đến khi hoàn tất polling; đóng context giúp stop/park run còn hoạt động, không phải cơ chế service detach. `BridgeClient(project, observer=True)` chỉ xem, không recovery/mutate; native Windows mặc định observer. API external hiện có là local MCP stdio + Python SDK; HTTP dashboard không phải API public. Business task cần contract và owner-pinned evidence như các chương workflow.

## 6. Smoke test, chẩn đoán và recovery

### 6.1. Checklist đầu tiên

```sh
aok doctor --no-auth
aok integrations list
aok provider list
aok config-check --json
aok agents --json
aok health --json
aok account-list --all --json
aok usage --json
aok list --json
```

`health/config-check` trả exit 1 khi not OK; đọc lỗi và xác minh từng điều kiện thay vì bỏ qua. `doctor`/provider health không phải test execution model. Sau đó chạy một technical task nhỏ với `kind` đúng, `allowed_paths` hẹp và lệnh verification thật đã có, trên repo/pilot cô lập. Người dùng quyết định kết quả, không chạy tác vụ business chưa gate. Từ task ID thực tế, xem:

```sh
aok status <task-id>
aok result <task-id>
aok logs <task-id>
# Human TTY, only for a finished attempt and after reviewing local destination:
aok logs <task-id> --export
```

Dấu `<...>` là placeholder, thay bằng ID thật trước khi chạy. Đối chiếu diff, command checks, contract, manifest và current source. Review-only không có test PASS chỉ vì `REVIEW`; `APPROVED` cũng chưa phải `DONE` đối với high-risk. Nếu missing native provider auth, unsupported confinement hoặc evidence chưa có, báo BLOCKED/PAUSED với nguyên nhân, không tự hạ mức gate.

### 6.2. Xử lý khi có lỗi

| Tình huống | Cách xử lý |
|---|---|
| `aok` không tìm thấy | Kiểm tra uv tool/PATH, mở shell mới; chạy `aok doctor --no-auth` lại. |
| Provider missing / trust pin stale | `aok provider list`, `guide`; owner xác minh official installer/runtime trước cài hoặc pin lại. |
| Auth/quota/provider failure | `aok account-verify <account>`, `aok usage`, login lại do người dùng khi cần; không chuyển account vượt policy. |
| Invalid config / reload failed | `aok config-check`, sửa đúng file ownership; có backup trước `--apply`. MCP reload khi idle; reconnect host khi upgrade code. |
| Health cảnh báo sandbox | `auto` thiếu confinement thì fail closed. Strict Linux TCP cần Landlock ABI 4+; macOS Seatbelt best-effort. Chỉ thêm cache path thực sự cần vào `verify_writable` sau review; không set `verify_sandbox: none` để giả PASS. |
| Concurrent edit / stale evidence / requirement đổi | Giữ nguyên evidence cũ, tái kiểm chứng exact source và owner approval mới trước task mới; không sửa manifest, không approve stale result. |
| Run bị ngắt/restart | Khởi động lại host, `aok health`, `aok list`, `aok result <task-id>`; supported host kiểm tra stored process identity. Không kill PID đoán mò; observer không recovery. |
| Read-only task bị yêu cầu edit | Tạo task implement riêng phù hợp scope/authority. Không bypass read-only. |
| Task paused nhưng external effect có thể đã xảy ra | **Không auto retry/resume.** Đối chiếu hệ thống bên ngoài, phân biệt unknown, not_applied, committed. Chỉ owner dùng `aok reconcile-effect <task-id> --outcome <outcome> --evidence <ref>`; committed được giữ để xác minh riêng. |

Chỉ sau khi đã xác định điều kiện hợp lệ mới dùng `aok resume <task-id> --feedback "<new evidence>"`. External effect yêu cầu NOT_APPLIED và fresh session, không retry khi unknown/committed. Hủy task chủ động bằng `aok cancel <task-id> --reason "<reason>"`, không coi hủy là undo tác động ngoài hệ thống. `aok approve <task-id>` là human-only đối với task high-risk/sensitive đang APPROVED, không cho AI tự gọi.

Nếu di chuyển repo hoặc xử lý storage cũ, dùng `aok storage status` và các lệnh preview trong [tham chiếu storage](../cli-reference.md#storage). Không sửa SQLite, lock, process identity hay xóa auth home để vượt gate.

### 6.3. Update / uninstall

Dừng active runs theo cơ chế AOK, lưu trạng thái và kiểm tra exact ref đã review; update bản cài package non-editable bằng:

```sh
uv tool install --force "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@<new-audited-ref>"
aok doctor --no-auth
```

Đổi placeholder thành Git ref đã review trước khi chạy. Trong từng project:

```sh
aok init
git status --short
git diff
aok config-check
aok health
```

Installer có journal và backup, cập nhật managed file chưa chỉnh sửa; conflict báo để owner tự hòa giải. Không ghi đè bằng `--force` như bước mặc định. Đóng/reconnect MCP host theo phiên bản mới, regenerate và review adapter packs cũ.

Gỡ AOK khỏi **project đã chọn** bằng `aok uninstall` (giữ chỉnh sửa người dùng). `--purge` xóa thêm `.aok/` và chỉ dùng khi người dùng thật sự muốn. Gỡ tool trên máy bằng `uv tool uninstall agent-orchestration-kit`. Lịch sử task vẫn ở state store; cleanup/migrate/relink có cơ chế riêng, preview trước apply. Không xóa Git history hoặc credential ngoài yêu cầu.

## 7. Prompt copy ngay: onboarding / health / troubleshooting

Dán vào **phiên Agent của người dùng** đã kết nối AOK MCP hoặc vào coding agent chạy terminal trên repo. Không dán vào executor con mà AOK khởi chạy; executor bị cấm tự gọi AOK đệ quy. Các prompt dưới đây không cấp thêm quyền cho model.

**P-INSTALL — Chuẩn bị và đề xuất onboarding, read-only**

```text
Audit AOK readiness for the current repository and host. Inspect actual Git root,
current branch, dirty files, platform capabilities, existing AOK/AI configuration,
provider paths and health. Use aok doctor --no-auth, aok provider list, aok
integrations list; if already initialized, use config-check, agents and health.
Do not install, login, modify files, print credentials or run a task. Recommend
the smallest supported setup (one writer provider), give exact commands for a
human to execute, specify observer/blocked capabilities and existing conflicts.
Report observed facts with command/exit status; detected is not verified.
```

**P-HEALTH — Kiểm tra trước khi giao task**

```text
Check this repository's AOK configuration, available agents/accounts, remaining
limits, execution capability and task state using existing local CLI or MCP.
Do not acquire or disclose credentials, call model providers unnecessarily,
change config, reset data, approve tasks or retry failing work. Distinguish
configuration validity, authentication status and verified native execution.
Return READY or BLOCKED, concrete evidence, and the smallest safe next action.
```

**P-RECOVERY — Khi task bị REWORK / PAUSED / FAILED / BLOCKED**

```text
Investigate <TASK_ID> read-only: get status, result and relevant evidence; check
current worktree/source/contract drift, quota/auth, verification command outcomes,
process recovery evidence and external_effect state. Identify root cause and
recommend a safe next action. Do not weaken verification, edit stored specs or
SQLite, approve, reset, kill guessed processes, rerun a possibly successful
external effect, or change expected business outcomes. A human reconciles an
uncertain effect and authorizes any sensitive action. Preserve evidence and
clearly identify what is unverified.
```

## 8. Verification boundary và tài liệu chuẩn

Ở baseline lịch sử đã ghi trong prompt book: core/runtime package CI và ba lab repo Python/Node/Go đã qua 9/9 hosted jobs; 21/21 fixture scenarios, 19 artifact files, 42 package/template checks, 28 focused gate/timeout tests. Điều đó **không** chứng minh đã đăng nhập/execution thật mọi AI provider, native discovery mọi host, WSL2 runtime thật, user/customer acceptance, model hiểu nghiệp vụ, cross-model token/cost parity hay Production Ready. Pilot native độc lập trên host/provider dùng thực tế vẫn là điều kiện riêng; tuyệt đối không giả PASS bằng fixture.

Đối chiếu [QC hiện tại](../qa/current-release-qc.md): PR #99 đã merge `develop` sau đợt CI cuối 11/11 job PASS, QA 119/119, browser TLS dogfood PASS, Android hosted native 10/10 và iOS simulator 9/9 PASS; candidate local Android cài/mở debug trên thiết bị thật PASS, private LAN pairing chưa kiểm chứng. Không chuyển verdict baseline lịch sử thành current PASS. Mac dùng riêng cho E2E dưới `.workspace/`, xem [runbook](../qa/local-e2e.md). Claude dùng rule `Edit(path)` cho mọi tool chỉnh file; `aok init` sau cập nhật để bỏ rule `Write(path)` cũ do AOK quản lý.

Tài liệu tham chiếu: [đa nền tảng](../platforms.md), [CLI/MCP](../cli-reference.md), [configuration guide](../configuration-guide.md), [configuration reference](../configuration.md), [integrations](../integrations.md), [Business Understanding Gate](../harness/business-understanding.md), [báo cáo gate và artifacts](../artifacts/business-understanding-gate.md).
