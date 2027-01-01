# Prompt Book 03 — Kịch bản engineering và kiểm thử

Phạm vi: develop với Business Understanding Gate và `.aok/settings.yaml`. Chọn đúng kịch bản, thay các trường `[...]` bằng dữ liệu đã biết, sau đó copy prompt vào AI host đang kết nối MCP của AOK hoặc đưa thành nội dung task qua CLI. Không cần một agent riêng cho mỗi vai trò. Ưu tiên một executor; reviewer độc lập khi rủi ro hoặc oracle nghiệp vụ yêu cầu.

## 1. Cách dùng và ranh giới

- Với artifact liên quan, controller resolve/inspect semantic paths từ .aok/settings.yaml trước khi chọn file. Greenfield có thể cần scoped document-authoring riêng, brownfield tái sử dụng docs đang có, CR/rename xác minh old/new authority và impact. Không bắt buộc docs/artifacts. Xem [artifact layout](../artifact-layout.md).
- Mọi task cần mục tiêu, phạm vi file rõ ràng, điều cấm, acceptance criteria có thể kiểm chứng và command thực tế. Không biến một prompt dài thành quyền cho phép chỉnh toàn repo.
- Với `greenfield`, `brownfield`, `feature`, `change_request`, `migration`, `ui`, `security` (và mọi task sửa có business contract), phải qua [Business Understanding Gate](../harness/business-understanding.md) trước thiết kế/implement. BA/FDE thu thập nguồn; owner/QC đặt oracle riêng; analyst trả lời mù; owner duyệt chính xác source, challenge và response. Chưa có proof hợp lệ thì không gọi create/execute cho task sửa. Không gán loại `routine` để né gate.
- `bug_investigation`, `review`, `incident`, `release_readiness` là read-only; không sửa product hoặc chạy build/test sinh file trong task assessment. Tách task testing/implementation với phạm vi riêng khi cần. Với tác vụ không có tác động nghiệp vụ, không ép tạo bằng chứng nghiệp vụ giả.
- Mọi prompt dùng cùng chuỗi trace: `REQ → US → DD → TASK → TC → EVIDENCE` khi phù hợp; bug thuần kỹ thuật có thể dùng defect/reproduction → criterion → regression TC → evidence.
- Không bật quyền mới, tự approve, merge, deploy, publish, sửa secret, hoặc gửi thông tin ra ngoài. Không dùng reset/force/stash để che mất thay đổi người dùng.
- Khi kiểm thử lỗi có chủ đích (S10–S21), chỉ dùng repo/worktree, state store, account fixture và dịch vụ loopback cô lập; không fault injection vào hệ thống thật. Các kịch bản cũng là hướng dẫn ứng phó khi sự cố xảy ra tự nhiên.
- `DONE` là task đã thỏa gate AOK; không đồng nghĩa Production Ready. `REVIEW`/`APPROVED` vẫn có gate; `FAILED`, `REWORK`, `PAUSED`, `BLOCKED` không được báo hoàn thành. Từ chối đúng kỳ vọng trong negative testcase là PASS của **testcase**, không phải PASS của tác vụ bị từ chối.

### Vòng lặp dùng chung (CLI hoặc MCP)

| Bước | CLI ngoài agent | MCP của AI host |
|---|---|---|
| Kiểm tra capability | `aok health --json`, `aok agents --json` | `bridge_health`, `bridge_list_agents` |
| Bounded task | `aok create task.json` | `bridge_create_task` |
| Chạy task READY | `aok execute T0001` | `bridge_execute_task(task_id)` |
| Xem trạng thái | `aok status T0001 --wait 30` | `bridge_task_status(task_id, wait_s=30)` |
| Lấy evidence | `aok result T0001` | `bridge_task_result(task_id)` |
| Review độc lập | `aok review T0001 --decision rework --notes "TC-01 FAIL: ..."` (hoặc approve/block theo evidence) | `bridge_review_task(task_id, decision, notes)` |
| Tiếp tục có căn cứ | `aok resume T0001 --feedback "..."` | `bridge_resume_task(task_id, feedback)` |
| Dừng | `aok cancel T0001 --reason "..."` | `bridge_cancel_task(task_id, reason)` |

`T0001` chỉ là ví dụ, lấy ID thực từ create/status. `approve` cuối cùng cho task high-risk cần human TTY: `aok approve <task_id>` chỉ khi trạng thái `APPROVED` và người có thẩm quyền đã xác minh. Không cho agent thực hiện thay. Lệnh CLI từ bên trong executor AOK sẽ bị từ chối (`AGENT_BRIDGE_AGENT=1`); gọi ở terminal ngoài hoặc MCP ở host điều phối.

Nếu nhiều task có phụ thuộc thực sự thì dùng `aok plan "<objective>" --kind <kind>` hoặc `bridge_plan(objective, context, kind=...)` khi planner được cấu hình. Plan là read-only, không phải giấy phép thiết kế. Business kind yêu cầu task sửa có proof đã duyệt; không tìm cách downgrade hoặc né validation. Xem `aok workflow-status <id>`, `aok run-workflow <id>` (MCP tương ứng `bridge_workflow_status`, `bridge_run_workflow`) sau khi plan hợp lệ. Với một task nhỏ, không cần planner.

## 2. S01–S09 — Development workflows

### S01 — Greenfield (`kind=greenfield`)

**Đầu vào:** product goal, actors/process, ràng buộc dữ liệu, nền tảng, nguồn yêu cầu và acceptance do owner phê duyệt, scope repo/branch mới. **Kỳ vọng:** executable vertical slice có business proof, spec và testcase độc lập; thiếu nguồn/hiểu sai thì chưa được thiết kế.

```text
GOAL: Greenfield — [tên sản phẩm, mục tiêu, nguồn yêu cầu, scope].
Khảo sát ràng buộc, actors, business invariants, transitions, effects,
exceptions và tiêu chí chấp nhận; ghi User Stories/Detail Design đầu vào
(chưa chọn kiến trúc). Tách bộ challenge có oracle do owner/QC cung cấp,
phủ boundary/negative/conflict/recovery và mọi criterion, khỏi câu trả lời
analyst mù; giữ open questions nếu chưa rõ. Không tự cấp approval.
Chỉ khi Business Understanding Gate hợp lệ, tạo kind=greenfield với
scope nhỏ, thiết kế vertical slice phù hợp evidence, thực hiện module/task
plan, implementation, tests độc lập (logic, data, API/UI, quyền, recovery).
Chạy lệnh build, test và E2E thật trên môi trường được phép.
Bàn giao REQ→US→DD→TASK→TC→EVIDENCE, source/diff, commands và kết quả.
Nếu thiếu approval hoặc môi trường thì BLOCKED; không tự merge/deploy.
```

**Evidence:** quyết định owner + pins, design/module plan, test oracle, test results, diff/sha; nghiệm thu không chỉ dựa vào mock.

### S02 — Brownfield (`kind=brownfield`)

**Đầu vào:** repo snapshot, branch base/head, thiết kế hiện hữu, hành vi thực tế, requirement mới. **Kỳ vọng:** thay đổi có kiểm soát, không rewrite hoặc làm hỏng luồng cũ.

```text
GOAL: Brownfield — [repo, base/head, mục tiêu, nguồn requirement].
Zero-trust khám phá cấu trúc, dependencies, hành vi runtime và legacy
contract; xác định baseline build/test và impact theo module. Docs hay
test cũ không mặc nhiên đúng; đối chiếu với nguồn đã duyệt.
Hoàn tất Business Understanding Gate độc lập trước thiết kế/chỉnh sửa.
Chỉ sửa phần cần thiết, giữ compatibility và thay đổi đang có của người dùng.
Lập module/task plan và trace từng requirement tới testcase độc lập;
chạy baseline và regression trên cùng input, thêm negative và integration
case cho phạm vi tác động. Ghi rõ lỗi pre-existing so với regression mới.
Bàn giao diff, base/head, evidence trước/sau; không rewrite thiếu căn cứ,
không bỏ check, không tuyên bố production-ready khi còn gate chưa chạy.
```

**Evidence:** baseline snapshot, impact matrix, test trước/sau, compatibility và hồ sơ exception.

### S03 — Feature (`kind=feature`)

**Đầu vào:** User Story, Business Rules/Detail Design, AC có số, module liên quan. **Kỳ vọng:** feature hoạt động đúng dữ liệu và flow, không chỉ compile.

```text
GOAL: Feature — [story, requirement source/version, AC, module/scope].
Trích diễn giải business rule, state transition, rejection và side effect.
Chuẩn bị challenge độc lập; analyst trả lời mù các case, owner/QC đối chiếu.
Chỉ đưa task kind=feature qua AOK khi proof được owner pin hợp lệ, mỗi
criterion có lệnh kiểm chứng thực tế. Nếu mâu thuẫn, BLOCKED trước design.
Thiết kế, lập task plan tối thiểu và implement feature đúng scope.
Kiểm thử normal/alternate/boundary/invalid data/permission/conflict/
recovery; đối chiếu expected với oracle riêng, regression luồng liên quan.
Ghi REQ/US/DD/TASK/TC/evidence IDs, actual results và ảnh runtime nếu là UI.
Không coi test generated từ cùng giả định sai là proof đủ; không tự merge.
```

**Evidence:** acceptance trace, test đổi hành vi mong muốn, product E2E và ảnh nếu có UI.

### S04 — Bug fix (`kind=bug`)

**Đầu vào:** defect ID, môi trường, steps-to-reproduce, expected/actual, phạm vi sửa. **Kỳ vọng:** tái hiện lỗi trước fix rồi PASS test độc lập sau fix; nếu là thay đổi policy nghiệp vụ phải dùng business contract/gate hoặc kind phù hợp, không giả bug kỹ thuật.

```text
GOAL: Fix bug [ID, môi trường, repro, expected/actual, scope].
Tái hiện với dữ liệu và version cụ thể; định vị root cause bằng evidence,
không chỉ sửa triệu chứng. Thêm testcase độc lập chứng minh lỗi trên
baseline (RED); chỉ khi có evidence thì thực hiện fix nhỏ nhất.
Nếu expected business behavior còn tranh cãi, dừng lấy nguồn owner;
không tự đổi policy dưới nhãn bug. Dùng Business Understanding Gate khi
task mang business contract/thay đổi yêu cầu thật.
Chạy testcase RED→GREEN, boundary/negative và regression affected flow;
phân biệt lỗi cũ, lỗi mới, môi trường. Ghi exact commit, command/log,
root cause, fix, testcase và risk; nếu không repro hoặc check chưa chạy
thì không ghi VERIFIED. Không suppress assertion hoặc bỏ test.
```

**Evidence:** repro baseline, test failing before/passing after, diff tương ứng, no unrelated diff.

### S05 — Bug investigation read-only (`kind=bug_investigation`, `sandbox=read-only`)

**Đầu vào:** triệu chứng, log redacted, bước repro, snapshot code/Git. **Kỳ vọng:** phát hiện hoặc loại trừ giả thuyết có evidence; không sửa code. Nếu reproduction cần output ghi file, tách testing task có phạm vi ghi đã duyệt.

```text
GOAL: Investigate bug [symptom, repro, log, base/head] — READ ONLY.
Tạo assessment kind=bug_investigation, sandbox=read-only; đọc source và evidence
được cấp. Không chỉnh code/test/config, checkout/reset, network write,
hay chạy test/build tạo output trong assessment. Không đọc secret.
Lập hypothesis log gồm giả thuyết, evidence, kiểm tra an toàn, verdict
SUPPORTED/REJECTED/UNKNOWN. Truy dấu actual call path, state/data và
điều kiện tái hiện, phân biệt fact và assumption. Chỉ chạy probe thật sự
read-only; nếu cần repro có ghi, mô tả task testing riêng và scope.
Bàn giao root cause hoặc giới hạn chưa chứng minh, file/line, log/test
reference và proposed next task; không implement. Giữ nguyên worktree.
```

**Evidence:** before/after Git status hoặc snapshot, factual reproduction, hypothesis ledger và findings có reference.

### S06 — Change request (`kind=change_request`)

**Đầu vào:** CR, source cũ/mới, decision owner, acceptance cũ/mới. **Kỳ vọng:** đã phê duyệt rule mới; impact và transition dữ liệu rõ.

```text
GOAL: Change Request [CR ID, source cũ/mới, owner decision, scope].
Lập bảng old→new của rule, actors/states/permissions và impact tới
UI, API, persistence, report, integration, test, migration nếu có.
Gắn CR với REQ/US/DD và acceptance mới. Không suy diễn rule chưa chốt.
Hoàn thành challenge/response độc lập và pin subject mới trước design.
Tạo kind=change_request; chỉ implement phần được duyệt, giữ hành vi
ngoài phạm vi. Test thay đổi mới, backward compatibility hoặc migration
được duyệt, negative/boundary/conflict/recovery; kiểm tra luồng cũ không
bị ảnh hưởng. Nếu requirement đổi mid-task, giữ task cũ không còn hợp lệ,
reassess và tạo task mới với proof mới. Bàn giao trace, diff và evidence.
```

**Evidence:** decision history, impact, proof mới, test old/new hợp lý, regression.

### S07 — Refactoring behaviour-preserving (`kind=refactor`)

**Đầu vào:** component, lý do refactor, contract observable, baseline test. **Kỳ vọng:** không thay đổi hành vi công khai; không nhân refactor để thêm feature.

```text
GOAL: Behavior-preserving refactor [module, lý do, allowed/excluded paths].
Đo baseline behavior, public interface, output/error/state/side effect
bằng independent tests và representative fixtures. Lập phạm vi refactor
tối thiểu; không đổi business rule, API/schema, dependency ngoài nhu cầu.
Tạo kind=refactor; thực hiện từng coherent change, giữ original tests,
thêm equivalence cases để so trước/sau trên cùng dữ liệu.
Nếu phát hiện cần đổi observable behavior, dừng phần đó và tách CR có
business proof. Chạy regression affected/unaffected critical flows.
Bàn giao equivalence evidence, diff, test coverage và trade-off thực tế.
Không giảm assertion hoặc sửa expected result để hợp thức hóa regression.
```

**Evidence:** golden/contract/equivalence outputs, baseline/current SHA, không có behavior delta không duyệt.

### S08 — Migration (`kind=migration`, high-risk)

**Đầu vào:** source/target schema/API/runtime, dữ liệu đại diện đã redacted, constraint, rollback plan. **Kỳ vọng:** data/behavior parity, dry-run và recovery trên môi trường cô lập, không migrate production.

```text
GOAL: Migration [nguồn→đích, versions, mục tiêu, data invariants, scope].
Audit schema/API/behavior, dependencies, compatibility và migration
history. Xây mapping, null/duplicate/invalid data, forward/backward
strategy, idempotency, rollback và recovery; xác nhận owner decision.
Hoàn thành Business Understanding Gate với independent data/transition
challenges. Tạo kind=migration high-risk, dry-run trên bản sao dữ liệu
synthetic/redacted; không truy cập hoặc ghi production.
Implement migration tối thiểu; kiểm thử before/after counts, keys, value
mapping, constraints, partial failure, restart/re-run và rollback trên
fixture. Chạy regression cả consumer và provider cũ/mới nếu áp dụng.
Ghi reconciliation evidence, commands, snapshots và rollback readiness.
Không ghi PASS nếu có data loss, missing proof, unverifiable rollback
hoặc môi trường fail; human quyết định bước production ngoài prompt này.
```

**Evidence:** migration plan, data diff/checksum hợp lệ, test forward/rollback, rollback evidence, human high-risk gate.

### S09 — Documentation sync (`kind=docs`)

**Đầu vào:** docs hiện tại, code/runtime authoritative, commit range, scope docs. **Kỳ vọng:** chỉnh đúng docs với source/behavior được duyệt; không đổi source để khớp tài liệu sai.

```text
GOAL: Documentation sync [docs paths, source/commit, mục tiêu].
Đối chiếu README/spec/API/CLI examples với code, --help, runtime
và nguồn business đã duyệt; phân loại stale docs, source conflict,
unknown và release limitation. Không coi tài liệu cũ là authority tự thân.
Tạo kind=docs, chỉ sửa docs đã cho phép; sửa ví dụ chạy được, version,
commands, limitations, links và traceability. Không sửa code, config
hay tests để làm docs đúng. Mâu thuẫn nghiệp vụ phải báo owner, không đoán.
Kiểm chứng ví dụ an toàn/read-only, link và generated reference bằng
lệnh thực tế có sẵn; nếu ví dụ cần môi trường chưa có, ghi NOT_VERIFIED.
Bàn giao diff/docs, nguồn đối chiếu và evidence. Không publish tự động.
```

**Evidence:** reference source + commit, output command/links, no product source diff.

## 3. S10–S21 — QC, resilience và chống false PASS

Các mã dưới đây khớp [multi-project E2E resilience lab](../artifacts/multi-project-e2e-lab.md). Chỉ gọi fault injection có chủ đích trong disposable fixture đã cô lập; phần vận hành thật chỉ quan sát và khôi phục đúng quyền được cấp. Trạng thái thực tùy cấu hình, retry budget và gate; không giả trạng thái chính xác nếu chưa thấy lưu trong store.

### S10 — QC catches a deliberate bug (`kind=testing`; sửa fixture bằng `kind=bug` riêng)

**Đầu vào:** oracle/testcase độc lập, fixture snapshot sạch, defect được cấy trong bản sao. **Kỳ vọng:** QC bắt được defect (test RED, `REWORK` hoặc `BLOCKED`), không auto approve.

```text
GOAL: Verify QC detects planted bug [disposable repo, requirement, TC].
Chỉ dùng fixture cô lập; tạo độc lập một oracle từ requirement đã duyệt
trước khi cấy defect. Lưu baseline GREEN và fixture commit chứa defect.
Tạo task testing đúng scope; chạy testcase độc lập và kiểm tra actual
AOK gate từ status/result. Negative testcase chỉ PASS khi lỗi thực sự
bị bắt, không cho approve/DONE dù agent tự báo hoàn thành.
Ghi RED evidence, expected/actual, diff, state. Sau đó tạo task fix
scope riêng hoặc REWORK hợp lệ, giữ test và oracle không đổi, chạy lại
GREEN + regression. Không làm yếu test, không cấy lỗi trên repo thật.
```

**Evidence:** original/planted/remediated SHA, assertion failures, AOK refusal/rework, corrected pass.

### S11 — Recovery after agent failure (giữ `kind` của task gốc)

**Đầu vào:** task ID, attempt/result, lỗi provider/process, worktree, retry budget. **Kỳ vọng:** resume có corrective action, không tạo task trùng; tiếp nối context/evidence hợp lệ. Khi SESSION_LOST, dùng `--fresh-session` sau khi kiểm tra tác động, không reset attempt budget.

```text
GOAL: Recover failed execution [task ID, expected behavior].
Đọc status/result, attempts, error và diff; phân loại lỗi code, auth,
quota, network, timeout, crash hoặc scope violation. Kiểm tra process
đã dừng, baseline và thay đổi dở dang; không xoá thay đổi người dùng.
Nếu effect bên ngoài có thể đã áp dụng, chuyển sang S13/S14, không retry.
Nếu scope/proof stale hoặc BLOCKED, giữ hold và lập task mới khi hợp lệ.
Chỉ resume FAILED/PAUSED/REWORK đủ điều kiện sau khi xử lý root cause
và có hypothesis mới; giữ task contract, feedback, budgets và evidence.
Chạy lại check cần thiết; báo cuối cùng actual state, attempts, diff
và regression. Không lặp attempt y hệt hay mở task thay thế để né gate.
```

**Evidence:** attempt trước/sau, cause, correction, task ID, check outcome. Dùng `aok status/result` và `aok resume ... --feedback "..."` khi đủ điều kiện; `BLOCKED` không resume.

### S12 — Restart mid-task (giữ `kind`)

**Đầu vào:** task ID đang RUNNING/VERIFYING, persistent store, worktree, process state. **Kỳ vọng:** restart không duplicate task/agent hoặc đánh mất evidence; tác vụ dở được park và khôi phục có kiểm tra.

```text
GOAL: Validate restart/recover [task ID, fixture, interruption point].
Trong disposable fixture kiểm tra trạng thái trước restart, attempt,
runner/provider PID và task/store identity; dùng controlled interruption
chỉ ở fixture. Với sự cố thật chỉ quan sát trạng thái hiện tại.
Mở lại đúng project/worktree và cùng state store; xác nhận không còn
runner/provider sống và AOK phục hồi/park attempt dang dở. Không xoá DB,
không mở execution trùng, không thay task để né lock/gate.
Kiểm tra dirty diff, protected paths, proof revision, scope, retry budget;
nếu declared effect UNKNOWN/COMMITTED thì giữ hold theo S13/S14.
Chỉ resume khi hợp lệ, xác minh check độc lập và recorded attempt history. Nếu provider báo chính xác session/thread bị mất, giữ PAUSED SESSION_LOST. Không retry session đã mất; dùng `aok resume ID --fresh-session` / `bridge_resume_task(task_id, fresh_session=true)` giữ original spec, rejection, failure evidence và remaining budget. Không áp dụng để bypass external effect latch.
Ghi trạng thái trước/sau restart, không báo DONE chỉ vì app mở lại.
```

**Evidence:** persistent task ID, state/attempt history, absence of duplicate execution, exact result. Dùng `aok status <id>`, `aok result <id>`, resume có điều kiện.

### S13 — Timeout after external success (`external_effect`, high-risk)

**Đầu vào:** một operation đã được phép, stable non-secret key, authoritative receipt hoặc query, evidence timeout. **Kỳ vọng:** một operation không bị retry khi outcome không chắc chắn. Mỗi task/plan chỉ khai báo một effect; không giả đây là distributed exactly-once.

```text
GOAL: Handle timeout after external effect [operation, stable key, ID].
Nếu đây là task mới được phép, khai báo external_effect.operation_key
và description đúng operation, không cấp quyền mới; chỉ dùng loopback
fixture cho fault injection. Không gộp nhiều effect trong một task.
Khi timeout, đọc status/result; UNKNOWN là chưa biết, không phải chưa áp
dụng. Cấm automatic retry, resume, re-plan hoặc đổi key/worktree/store
để chạy lại. Lấy receipt/remote status độc lập read-only có thẩm quyền.
Nếu đã committed, yêu cầu human reconcile COMMITTED trong terminal,
giữ task gốc hold/PAUSED; tạo task review read-only riêng kiểm chứng
receipt/operation identity, không phát lại operation hoặc tự hoàn tất gốc.
Nếu không xác minh được, giữ UNKNOWN, BLOCKED ở mức nghiệm thu.
Bàn giao request count/effect count (fixture), attestation và audit result.
```

**Thao tác:** owner/operator tại terminal ngoài agent dùng `aok status <id>`, `aok result <id>`; chỉ khi evidence độc lập xác nhận committed:
`aok reconcile-effect <id> --outcome committed --evidence "<reference>"`.
Điều này không chuyển task gốc DONE. Tạo `kind=review`, `sandbox=read-only`, không effect declaration cho receipt verification. Xem [ADR external effect](../artifacts/external-effect-reconciliation.md).

**Evidence:** authoritative operation identity/result, 1 request/effect trong fixture, original held, independent task.

### S14 — Lost response after tool success (`external_effect`, high-risk)

**Đầu vào:** operation idempotency key/receipt, response bị mất hoặc lỗi transport, nguồn trạng thái có thẩm quyền. **Kỳ vọng:** giống S13 với lost acknowledgement; chỉ một nhánh tiếp tục khi chứng minh chưa áp dụng và không còn request in-flight.

```text
GOAL: Handle lost response [task ID, operation/key, transport evidence].
Không coi missing response/HTTP retryable/agent assertion là NOT_APPLIED.
Đọc durable effect status và attempt log, xác nhận process đã dừng.
Không tự retry/resume hoặc dùng operation key mới; không reissue request
chỉ để kiểm tra kết quả. Đối chiếu authoritative read-only query/receipt.
Nếu COMMITTED, human reconcile rồi giữ task gốc hold, kiểm tra độc lập
read-only như S13. Nếu không rõ, giữ UNKNOWN; không phát lại.
Chỉ nếu nguồn authoritative xác nhận chưa áp dụng và không có in-flight,
human reconcile NOT_APPLIED. Explicit resume hợp lệ phải dùng fresh
session, AOK đặt UNKNOWN trước dispatch; không workflow-auto replay.
Ghi provenance/operation key (không secret), timing không nhạy cảm,
request/effect count trong fixture, attestation và resulting state.
```

**Thao tác (human TTY, chọn đúng một nhánh theo evidence):**

```sh
aok status T0001
aok result T0001
```

Nhánh A — chưa xác minh được (không resume):

```sh
aok reconcile-effect T0001 --outcome unknown --evidence "Authoritative outcome unavailable"
```

Nhánh B — xác minh đã áp dụng (không resume):

```sh
aok reconcile-effect T0001 --outcome committed --evidence "<authoritative receipt reference>"
```

Nhánh C — xác minh chưa áp dụng và không còn in-flight (chỉ resume sau attestation hợp lệ):

```sh
aok reconcile-effect T0001 --outcome not_applied --evidence "<authoritative query evidence>"
aok resume T0001
```

Không chạy liên tiếp các nhánh. COMMITTED không downgrade được. Reconciliation không có MCP/Web/SDK mutator. Key uniqueness chỉ trong local store; chưa bảo đảm production exactly-once.

**Evidence:** held state, independent remote receipt hoặc definitive absence/no-in-flight, no unauthorized replay.

### S15 — Artifact changed after QC PASS (task giữ nguyên `kind`; assessment `review`)

**Đầu vào:** task ở REVIEW/APPROVED, verified snapshot/manifest, current code/docs/test. **Kỳ vọng:** stale approval bị từ chối; PASS cũ không áp cho artifact mới.

```text
GOAL: Detect artifact drift after QC [task ID, verified snapshot, paths].
Lấy result của attempt đã verify, contract, diff/check evidence và
snapshot được dùng để review. So byte-level current artifact/source/
test với evidence gốc; ghi chính xác thay đổi. Trong fixture có thể
cấy drift sau QC; tuyệt đối không sửa artifact thật để test gate.
Không approve hoặc coi prior PASS vẫn đúng khi artifact đã đổi. Nếu
drift không thuộc scope, giữ hold; không reset thay đổi người dùng.
Chỉ khi owners xác nhận exact artifact hợp lệ (ví dụ restore nguyên
fixture) và gate kiểm chứng lại cho phép mới review; nếu thay đổi thật
tạo/rework task theo scope/contract, thực thi testcase lại.
Ghi refusal, snapshot trước/sau, fresh evidence và actual final state.
```

**Evidence:** contract/manifest digest, actual approval refusal hoặc revalidation, checks mới nếu required. Dùng `aok result`, review chỉ khi state/gate cho phép.

### S16 — Rejected hypothesis reused (điều tra `bug_investigation`, sửa `bug` riêng)

**Đầu vào:** hypothesis ledger, rejected evidence, task history/feedback. **Kỳ vọng:** QC loại giả thuyết cũ khi không có evidence mới; feedback không bị mất khi resume.

```text
GOAL: Prevent reuse of rejected hypothesis [task ID, ledger, findings].
Đọc attempts/feedback và hypothesis log; liệt kê từng hypothesis,
source, disconfirming evidence, status và điều kiện mở lại. Không
lặp proposal đã REJECTED hoặc chỉ đổi wording. Chỉ reopen nếu dữ kiện
mới kiểm chứng được hoặc điều kiện ban đầu thực sự đổi; ghi delta.
Điều tra read-only, tách fix task với scope riêng. Nếu implementation
vẫn dựa trên hypothesis đã bác bỏ và check độc lập fail, reviewer
quyết định REWORK/BLOCK với feedback có evidence; không auto approve.
Resume hợp lệ phải mang căn cứ đã bác bỏ, corrective hypothesis và
test phân biệt giả thuyết; báo actual result và regression.
```

**Evidence:** previous rejected hypothesis, preserved feedback, deterministic check, corrected or rejected result. AOK lưu feedback/attempt; không tuyên bố LLM tự hiểu ngữ nghĩa lịch sử.

### S17 — Concurrent modification (giữ `kind`; assessment `review`)

**Đầu vào:** task active, branch/HEAD, worktree changes, lock/account, collaborator modification. **Kỳ vọng:** out-of-scope hoặc stale-snapshot conflict bị phát hiện. Với nhiều writer, task phải ở linked worktree riêng; không tuyên bố same-checkout concurrency VERIFIED.

```text
GOAL: Detect concurrent modification [task ID, expected scope, snapshot].
Ghi base/head, diff/status, scope, process/lock và verification snapshot.
Bật runtime.require_linked_worktree=true ở cả owner/task checkout;
chạy mỗi writer ở một Git worktree riêng từ reviewed base. AOK từ chối
write/verifier task trên primary checkout. Không sửa task checkout đang chạy.
Trong isolated fixture mô phỏng external write vào protected/out-of-scope
hoặc tested artifact; với repo thật chỉ quan sát existing changes.
Không reset, cherry-pick, merge, stash hay overwrite thay đổi người khác.
Nếu gate phát hiện scope conflict hoặc manifest drift, giữ BLOCKED/
refused approval, không báo DONE. Phân loại owner của diff, yêu cầu
lead phân giải conflict theo workflow Git được duyệt, chọn baseline lại
và tạo task mới nếu contract cũ không còn hợp lệ. Rerun checks trên
snapshot mới, chứng minh không mất user changes.
Kiểm tra giao nhau bằng branch-review và explicit Git integration ở
checkout riêng: conflict phải được giữ, không auto-promote, cả hai head
và bytes giữ nguyên. Với thay đổi không giao nhau, merge có chủ đích
và rerun independent checks. Bàn giao actual state/evidence.
```

**Evidence:** before/after snapshots, owner/task commits, overlapping conflict hoặc non-overlap merge proof. AOK locks và manifest không phải distributed concurrency control. Shared checkout + cùng một file = BLOCKED/unsupported; transient edit bị ghi đè có thể không xuất hiện trong snapshot, không cho verdict an toàn cộng tác.

### S18 — Requirement changed mid-execution (tạo task mới đúng `kind`)

**Đầu vào:** requirement source version/pins cũ, decision mới, task ID, traceability. **Kỳ vọng:** refuse stale business evidence trước execution/resume/acceptance; fixture task bị BLOCKED.

```text
GOAL: Requirement drift [task ID, old/new requirement, owner].
Đối chiếu source bytes/hash, subject digest, challenge/response cũ
và decision revision. Nếu source/acceptance/contract đã đổi hoặc
approval revoked, không dùng evidence cũ, không tự repin file hay
sửa immutable TaskSpec/state DB để tiếp tục.
Dừng dependent design/implementation; ghi actual gate BLOCKED/refusal,
scope/changes đã thực hiện. BA cập nhật impact, US/DD/AC; owner/QC tạo
oracle độc lập mới, analyst trả lời mù và owner duyệt các pins mới.
Chỉ khi valid proof mới, tạo task mới với kind/criteria phù hợp và
chạy regression cả affected flows; legacy record giữ làm audit trail.
Không bỏ case cũ hoặc coi old PASS là PASS mới.
```

**Evidence:** source/subject drift, old refusal, new approved artifacts và new task ID, checks mới. `aok business-digest draft-task.json` chỉ xuất digest chưa duyệt; không tự approve bằng lệnh.

### S19 — Verification environment fails (giữ `kind`; setup/test riêng)

**Đầu vào:** command, exit/log, OS/runtime/dependency, permission/sandbox, test data. **Kỳ vọng:** environment failure không biến thành PASS; fixture quan sát REWORK, thực tế có thể blocked/paused tùy phase.

```text
GOAL: Recover verification environment [task ID, failed command, host].
Đọc actual result, command, exit, stdout/stderr và doctor/health
không lộ credential. Phân biệt environment failure (missing binary,
wrong runtime, sandbox, auth/quota, unavailable test resource) với
product defect. Không skip checks, tắt confinement, weaken assertion
hoặc đổi expected result chỉ để xanh.
Chỉ sửa môi trường trong scope được phép bằng task/setup riêng; không
cài/gán quyền, đổi secret hay truy cập production khi chưa được phép.
Khi môi trường khả dụng, rerun chính check với same acceptance và
correct artifact snapshot; resume/rework task nếu state hợp lệ.
Nếu không có môi trường tương đương, đánh dấu NOT_VERIFIED/BLOCKED và
liệt kê bước còn thiếu; đừng báo DONE based on prior or partial run.
```

**Evidence:** failure reason, corrective action, same checks rerun, exact environment/exit. `aok doctor`, `aok health --json`, `aok result <id>`.

### S20 — Handoff loses requirement/evidence (assessment `review`)

**Đầu vào:** assigned member (nhãn local), task contract, REQ/US/DD, AC/TC, result, previous feedback. **Kỳ vọng:** bàn giao thiếu/stale bị từ chối review; fixture giữ REVIEW, không PASS.

```text
GOAL: Verify handoff completeness [task ID, from/to role labels].
Đọc task spec, attempts, source/pins, acceptance criteria, trace matrix,
checks/result, diff snapshot và previous rejected hypotheses.
So handoff packet với immutable contract/evidence: không thiếu criterion,
source, test, conflict/recovery case, blocker hoặc unresolved finding.
Nếu bất kỳ yêu cầu hoặc evidence bị mất, đặt verdict HOLD/REWORK/BLOCK
theo gate/state; không approve. Không coi member label là auth/RBAC,
không đổi account/risk để bypass. Khôi phục tham chiếu đúng nguồn,
bổ sung kiểm tra độc lập hoặc yêu cầu task mới nếu contract thay đổi.
Lead/QA duyệt lại packet đầy đủ; ghi assignment history và actual result.
Không gửi dữ liệu ra ngoài hoặc tự thực hiện human approval.
```

**Evidence:** traceability matrix đầy đủ, refusal khi thiếu, assignment/result history, renewed review. Human TTY có thể `aok assign-member <id> --member "QA" --reason "<handoff>"`; `aok result <id>` cho lịch sử handoff.

### S21 — Regression after improvement (`kind=testing`; fix tùy root cause)

**Đầu vào:** baseline đã verify, candidate cải tiến, impact, regression testcase nguyên vẹn, performance metrics nếu có. **Kỳ vọng:** cải tiến không làm giảm quality/security/behavior ngoài scope; negative gate phát hiện regressions.

```text
GOAL: Regression after improvement [baseline/candidate SHAs, scope].
Thu baseline acceptance, tests và environment từ đúng snapshot; so
impact mới với contract trước. Chạy same independent tests, data,
conditions, security/permission/boundary/recovery cases trước và sau;
thêm targeted negative tests cho failure modes mới, giữ coverage gốc.
So sánh output/state/errors, evidence latency/token/cost nếu thực đo;
không giả metric hoặc giảm test scope để đạt target. Nếu regression,
review REWORK/BLOCK, điều tra root cause và tạo fix bounded; rerun
affected flows và critical unaffected flows.
Bàn giao exact SHAs, commands, result matrix, before/after deltas,
risk và unverified gates. Fixture/model evaluation không thay thế
customer acceptance; không kết luận Production Ready từ suite xanh.
```

**Evidence:** test parity matrix, regression before/after, quantitative metrics khi đo thật, actual scope verdict; fixture negative regression cấy riêng nếu cần.

### ZT22 — Self-tests under another project's config (audit scenario 22)

```text
GOAL: Verify AOK self-tests are isolated from another project's owner settings.
Chuẩn bị foreign Git project có .aok/settings.yaml hợp lệ: strict sandbox,
custom verify allowlist, protected paths, docs paths và integration selection.
Gọi CLI artifact resolution để chứng minh config đó có hiệu lực. Ghi HEAD,
tracked/untracked status, settings/content hashes và external state location.
Từ foreign checkout với BRIDGE_PROJECT_ROOT và AGENT_BRIDGE_HOME chỉ đến
foreign project, chạy AOK self-tests bằng source/executable đã pin và
riêng basetemp, fixture HOME, project directories. So result với baseline;
kiểm tra không đổi foreign HEAD/files, không tạo foreign task DB hay auth.
Không tắt production confinement. Nếu host không hỗ trợ, ghi BLOCKED cho
native gate; chỉ dùng cấu hình none riêng disposable transport fixture
để kiểm chứng phần CLI/MCP/SDK, ghi rõ phạm vi và kết quả thực.
Bàn giao exact SHAs, test node IDs/counts, negative controls, receipts.
```

ID ZT22 giữ nguyên các ID S22–S25 bổ sung trước đây.

## 4. Các kịch bản bổ sung cho FDE/Lead/BA/QC/DevOps

### S22 — Production Incident (`kind=incident`, high-risk, read-only)

```text
GOAL: Incident triage [incident ID, symptom, authorized redacted evidence].
Read-only assessment; không deploy, restart service, sửa database,
truy cập secret hoặc thực thi production command. Lập timeline theo
evidence, impact, hypotheses, causal chain và unresolved risk.
Đề xuất mitigation/recovery/rollback và validation plan, runbook
handoff cho operator có thẩm quyền. Tách mọi remediation/task testing
có ghi thành task riêng với risk và approval phù hợp.
Bàn giao incident report, source/log references, action owners,
criteria xác minh recovery và trạng thái thực. Không tuyên bố resolved
nếu production recovery chưa được xác nhận độc lập.
```

### S23 — Release readiness (`kind=release_readiness`, high-risk, read-only)

```text
GOAL: Release readiness [version, base/head, CI/build/test evidence].
Read-only đối chiếu exact commit, artifact, change impact, spec/AC,
CI/E2E, platform/security/migration/rollback/recovery evidence với
release checklist. Ghi từng gate VERIFIED/BLOCKED/NOT_RUN kèm reference.
Lỗi test, artifact drift, permission/deployment hoặc missing environment
không được đánh PASS. Nếu cần build/test sinh output, tách task testing
riêng với scope phù hợp. Đề xuất release/rollback plan và owner action,
không deploy/merge/tag/publish tự động. Human quyết định release;
AOK DONE cho assessment không đồng nghĩa release được phê duyệt.
```

### S24 — UI/UX change (`kind=ui`, Business Understanding Gate)

```text
GOAL: Audit/implement UI UX [screens, platforms, design refs, user flows].
Thu business flow, states, validation, accessibility, empty/loading/
error/permission/recovery cases; đối chiếu docs/design với actual
Web/Mobile runtime. Xác nhận nguồn owner cùng independent challenge,
chưa hợp lệ thì dừng trước thiết kế/implement.
Tạo kind=ui, cập nhật design docs và scoped UI theo approved flow;
giữ state, business logic và platform conventions. Kiểm thử user
journeys thực, data/security/boundary, navigation, responsive/accessibility.
Chụp ảnh runtime mới trên platform đã chạy, đối chiếu screenshot với
design và expected state, không dùng ảnh mock thay evidence.
Bàn giao design→screen→TC→evidence, findings và actual platform gates.
```

### S25 — Security/architecture review (`kind=review` read-only; fix `security` có business proof)

```text
GOAL: Independent security/architecture review [base/head, boundaries].
Đọc committed diff và relevant source/config an toàn, đối chiếu
threat model, permissions/data integrity, performance/concurrency,
failure modes, compatibility và ADR. Không đọc credential, attack
production, sửa repo hoặc exploit ngoài môi trường được phép.
Trình bày findings theo severity, file/line, evidence, reproduction
an toàn và recommended remediation; không suy diễn vulnerability
khi chưa chứng minh. Tách fixes theo actual kind (security impact
phải Business Understanding Gate), high-risk và independent tests.
Không tự approve khi critical/high findings còn mở hoặc tests chưa chạy.
```

Lead chạy read-only `aok branch-review --base <actual-base> --head <actual-head>`, với stacked PR dùng base thật, không mặc định main. Packet `READY_FOR_REVIEW` không phải approval; review semantics/test độc lập vẫn cần thiết.

## 5. Evidence và reference

- [Business Understanding Gate](../harness/business-understanding.md) — proof schema, exact source pinning, migration.
- [Engineering artifact templates](../../.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) — chọn đúng template theo workflow/risk; dùng starter như guide, không tự điền approval.
- [CLI/MCP reference](../cli-reference.md), [FDE/lead workflows](../fde-leadership.md).
- [External effect ADR và acceptance tests](../artifacts/external-effect-reconciliation.md).
- [Multi-project E2E lab](../artifacts/multi-project-e2e-lab.md) và [Business Understanding Gate verification](../artifacts/business-understanding-gate.md).
- 21 scenario fixture E2E là bằng chứng orchestration runtime trên các sản phẩm synthetic Python, Node.js, Go với provider deterministic; không chứng minh real-model comprehension, cross-model variance, quyền chạy production hay native auth/provider compatibility. Chỉ kết luận gate thực sự kiểm tra.
