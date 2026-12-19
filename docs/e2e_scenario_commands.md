# Bộ lệnh chạy độc lập từng scenario E2E

Runbook này dùng stack local `aes-lab`, tạo **một tenant và một admin ảo riêng cho từng scenario/lượt chạy**, không xóa dữ liệu toàn hệ thống. Phạm vi gồm 15 scenario Ubuntu và 9 scenario Windows. Với mỗi case, baseline và scenario được chạy riêng nhưng trong cùng tenant để đối chiếu điểm bình thường/bất thường. Cả hai cửa sổ đều chạy ML và điều tra LLM (Data Agent/NL2SQL, diễn giải và Security Agent); case tiếp theo tạo tenant/admin mới. Kết quả được lưu riêng theo từng phase.

> Chỉ chạy trên Ubuntu VMware/WSL2, Windows Sandbox hoặc VM lab được kiểm soát. Không chạy scenario trên máy trạm chính hay hệ thống bên ngoài lab.

## 1. Cô lập và chuẩn bị

### Quy tắc cô lập

- Dùng một tenant mới cho **mỗi scenario mỗi lần lặp**. Baseline của case và scenario mục tiêu cùng tenant; case khác không dùng lại tenant. Ví dụ lần lặp tiếp theo đổi hậu tố `_r01` thành `_r02`.
- Không cần xóa ClickHouse/PostgreSQL. Tenant mới tách dữ liệu, còn manifest và output giữ riêng trong thư mục evidence.
- Mỗi tenant nhận một user `admin` ảo riêng, ví dụ `admin+lab_t1046_many_ports_r01@example.invalid`. Tài khoản không có mật khẩu; `AUTH_REQUIRED=false` khiến backend tự dùng principal đó, không qua Google/OTP. Backend chỉ impersonate tenant đang đặt trong `.env.lab`; lệnh chuyển case bên dưới sẽ chọn tenant, tạo admin, rồi yêu cầu bạn cấu hình Collector cho đúng tenant.
- Chỉ cấu hình Collector của máy lab vào tenant đang chạy. Nếu đổi tenant trên cùng máy, cấp/cập nhật credential Collector cho tenant đó.
- **Không xóa `state.json`/checkpoint của Collector khi đổi tenant.** Checkpoint giúp không phát lại toàn bộ Security log cũ vào tenant mới. Sau khi đổi token, xác nhận Collector online và dữ liệu mới xuất hiện trong đúng tenant trước khi chạy scenario.
- Không chạy `scripts.create_tenant` cho lab này: script đó cấp tenant theo luồng Google invitation, không phải principal ảo của `.env.lab`.

### Khởi động stack lab

Giữ `.env.lab` hiện có; không chép đè file vì nó chứa cấu hình local/LLM riêng. Cần có `AUTH_REQUIRED=false`, `AUTH_DEV_USER_ID=0`, `AUTH_DEV_ROLE=admin`, `LLM_PROVIDER=deepseek`, `LLM_MODEL=deepseek-flash` và `DEEPSEEK_API_KEY` đã điền. Không đưa key vào runbook/transcript/báo cáo. Tại thư mục gốc repo:

```powershell
if (-not (Test-Path .env.lab)) { throw "Tạo/cấu hình .env.lab trước; không dùng .env production." }
$RepoRoot = (git rev-parse --show-toplevel).Trim()
Set-Location $RepoRoot
docker compose -p aes-lab --env-file .env.lab up -d --build
if ($LASTEXITCODE -ne 0) { throw "Không khởi động được stack aes-lab." }

# Tùy chọn nhưng nên chạy một lần để xác nhận LLM trước thực nghiệm.
# Lệnh này gọi provider hai lần và có thể phát sinh phí.
docker compose -p aes-lab --env-file .env.lab exec backend python scripts/check_llm.py
```

### Nạp lệnh chạy một case

Không cần copy/paste các hàm dài trong tài liệu. Sau khi stack đã chạy, nạp helper đúng một lần trong PowerShell:

```powershell
. .\scripts\lab_attack_ubuntu\lab_scenario_helpers.ps1
```

Helper tự đặt thư mục repo, tạo `evidence\scenario-runs` và bắt đầu transcript. Mỗi case gồm: tạo tenant/admin ảo → chờ Collector → chạy baseline → chấm ML → hỏi LLM → xem và duyệt SQL → hoàn tất câu trả lời/đánh giá an ninh → ghi JSON → tiếp tục scenario → lặp lại ML và LLM. Chấm ML bên trong container backend để dùng đúng database của `aes-lab`. Không chạy cả danh sách scenario cùng lúc; gọi một case, xem kết quả, rồi mới gọi case tiếp theo.

Không cần gọi `Set-LabCaseTenant` bằng tay: `Invoke-UbuntuScenario` và `Invoke-WindowsScenario` tự tạo tenant/admin trước khi chạy. Mỗi lệnh sẽ dừng ở các bước chờ Collector, ingest và ghi điểm để bạn kiểm tra.

Với Ubuntu victim, đặt IP riêng và tạo key riêng nếu chưa có. Không ghi đè key hiện hữu:

```powershell
$UbuntuTarget = "<UBUNTU_PRIVATE_IP>"
$LabPrivateKey = Join-Path $HOME ".ssh\aes_lab_runner"
if (-not (Test-Path $LabPrivateKey)) {
    ssh-keygen -t ed25519 -N "" -f $LabPrivateKey
}
```

Chép `$LabPrivateKey.pub` sang Ubuntu. Trên Ubuntu victim, setup dịch vụ lab và Zeek; thay `<AES_HOST_REACHABLE_IP>` bằng địa chỉ backend mà victim truy cập được:

```bash
sudo bash ./setup_ubuntu_victim.sh \
  --pubkey-file ./aes_lab_runner.pub \
  --aes-url http://<AES_HOST_REACHABLE_IP>:18000
```

Ubuntu VMware/VM cần truy cập backend qua host-only network. Mặc định `.env.lab` bind backend vào loopback; với VM, đặt `AES_BACKEND_BIND` thành IP host-only của máy Docker và `NEXT_PUBLIC_API_GATEWAY_URL` thành `http://<AES_HOST_ONLY_IP>:18000`, rồi chạy `docker compose -p aes-lab --env-file .env.lab up -d --build backend frontend`. Giữ network cô lập và firewall chỉ cho phép VM lab. Với WSL2, dùng địa chỉ backend mà WSL2 truy cập được. Collector cần nguồn `sshd_auth` và `zeek_conn` cho Ubuntu; cấu hình Collector đúng tenant qua UI khi helper nhắc.

Mở PowerShell **Run as Administrator** khi chạy Ubuntu scenario vì `--multi-ip` có thể cấu hình tạm địa chỉ mạng trên máy runner. Trước lượt live đầu, chạy dry-run để xem target/scenario; lệnh này không gửi traffic:

```powershell
uv run python scripts\lab_attack_ubuntu\run_ubuntu_lab_attack.py `
  --target $UbuntuTarget --authorized-key $LabPrivateKey `
  --scenarios baseline,t1046_many_ports --multi-ip --dry-run
```

## 2. Ubuntu: chạy một scenario và chấm ML

Gọi **một dòng cho một case**. Ví dụ chạy `t1046_many_ports`:

```powershell
Invoke-UbuntuScenario `
  -Tenant "lab_t1046_many_ports_r01" `
  -Scenario "t1046_many_ports" `
  -Technique T1046 `
  -SourceSystem zeek_conn `
  -Target $UbuntuTarget `
  -PrivateKey $LabPrivateKey
```

Lệnh này tự tạo tenant/admin, dừng để bạn cấu hình Collector, rồi chạy baseline. Sau khi xác nhận ingest, nó chấm ML và gửi câu hỏi điều tra tới LLM cho đúng cửa sổ baseline. LLM sẽ đưa SQL cần duyệt; đọc SQL trong PowerShell, nhập `DUYET` để cho chạy (hoặc từ chối). Kết quả được ghi vào JSON và transcript. Sau khi bạn xác nhận đã ghi nhận baseline, helper chạy scenario và lặp lại các bước ML/LLM. Mỗi lần gọi hoàn tất một case. Dùng tenant ID mới cho case tiếp theo; đừng gọi lặp lại tenant cũ.

### Ubuntu scenario commands

Chạy từng dòng riêng sau khi case trước kết thúc. Mỗi dòng tự tạo tenant/admin; baseline và scenario của dòng đó được giữ cùng tenant.

```powershell
# T1046 — ML dùng Zeek network flows
Invoke-UbuntuScenario -Tenant lab_t1046_many_ports_r01 -Scenario t1046_many_ports -Technique T1046 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1046_many_hosts_r01 -Scenario t1046_many_hosts -Technique T1046 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1046_failed_burst_r01 -Scenario t1046_failed_burst -Technique T1046 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1046_volume_spike_r01 -Scenario t1046_volume_spike -Technique T1046 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1046_baseline_dev_r01 -Scenario t1046_baseline_dev -Technique T1046 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey

# T1110 — ML dùng SSH authentication events
Invoke-UbuntuScenario -Tenant lab_t1110_single_ip_r01 -Scenario t1110_single_ip -Technique T1110 -SourceSystem sshd_auth -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1110_single_account_r01 -Scenario t1110_single_account -Technique T1110 -SourceSystem sshd_auth -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1110_password_spray_r01 -Scenario t1110_password_spray -Technique T1110 -SourceSystem sshd_auth -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1110_rate_spike_r01 -Scenario t1110_rate_spike -Technique T1110 -SourceSystem sshd_auth -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1110_fail_then_success_r01 -Scenario t1110_fail_then_success -Technique T1110 -SourceSystem sshd_auth -Target $UbuntuTarget -PrivateKey $LabPrivateKey

# T1078 — ML dùng Zeek SSH flows
Invoke-UbuntuScenario -Tenant lab_t1078_new_ip_r01 -Scenario t1078_new_ip -Technique T1078 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1078_off_hours_r01 -Scenario t1078_off_hours -Technique T1078 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1078_many_ips_r01 -Scenario t1078_many_ips -Technique T1078 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1078_activity_burst_r01 -Scenario t1078_activity_burst -Technique T1078 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
Invoke-UbuntuScenario -Tenant lab_t1078_fail_then_ok_r01 -Scenario t1078_fail_then_ok -Technique T1078 -SourceSystem zeek_conn -Target $UbuntuTarget -PrivateKey $LabPrivateKey
```

`t1046_many_hosts` chỉ hợp lệ khi manifest ghi `status: "ok"` và xác nhận đủ nhiều host; nếu báo `fallback_single_host`, sửa routing/`--multi-ip` rồi chạy lại trong tenant mới. `t1110_single_ip` cũng tạo Web-auth log, nhưng lệnh ML trên chỉ chấm SSH source `sshd_auth`; Web log không tự được Collector SSH nạp.

### ML baseline caveat

Baseline của runner Ubuntu dùng primary source IP. Một số scenario dùng secondary IP (`--multi-ip`), do đó baseline 3 phút không tạo lịch sử cho cùng entity/source IP của chúng. Các scenario T1046/T1110/T1078 vẫn có thể được chấm theo feature trong cửa sổ tấn công, nhưng rolling history/first-seen có thể ở trạng thái cold-start. Ghi rõ caveat này trong báo cáo; không diễn giải điểm ML như kết quả đã được warm-up đầy đủ. `t1046_volume_spike`, `t1046_baseline_dev` và `t1110_rate_spike` dùng primary IP nên baseline của chúng có cùng source IP.

## 3. Windows: chạy một scenario và chấm ML

Chỉ chạy phần này trong Windows Sandbox/VM cô lập. Dùng cùng helper đã nạp ở phần 1; không cần dán thêm hàm. Mỗi lệnh tạo tenant/admin ảo riêng. Với scenario khác `t1078_baseline_valid`, helper tự chạy một lượt đăng nhập hợp lệ làm baseline/warm-up, chấm điểm, rồi mới chạy scenario. Đây chỉ là một mẫu lịch sử ban đầu, không tương đương baseline nhiều ngày.

Xem trước một lệnh Windows mà không tạo logon event:

```powershell
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Scenario t1110_password_spray -DryRun
```

### Windows scenario commands

```powershell
# T1110
Invoke-WindowsScenario -Tenant lab_win_t1110_single_ip_r01 -Scenario t1110_single_ip -Technique T1110
Invoke-WindowsScenario -Tenant lab_win_t1110_single_account_r01 -Scenario t1110_single_account -Technique T1110
Invoke-WindowsScenario -Tenant lab_win_t1110_password_spray_r01 -Scenario t1110_password_spray -Technique T1110
Invoke-WindowsScenario -Tenant lab_win_t1110_rate_spike_r01 -Scenario t1110_rate_spike -Technique T1110
Invoke-WindowsScenario -Tenant lab_win_t1110_fail_then_success_r01 -Scenario t1110_fail_then_success -Technique T1110

# T1078
Invoke-WindowsScenario -Tenant lab_win_t1078_baseline_valid_r01 -Scenario t1078_baseline_valid -Technique T1078
Invoke-WindowsScenario -Tenant lab_win_t1078_off_hours_check_r01 -Scenario t1078_off_hours_check -Technique T1078
Invoke-WindowsScenario -Tenant lab_win_t1078_activity_burst_r01 -Scenario t1078_activity_burst -Technique T1078
Invoke-WindowsScenario -Tenant lab_win_t1078_fail_then_ok_r01 -Scenario t1078_fail_then_ok -Technique T1078
```

Thay ví dụ bằng một dòng scenario tương ứng trong runbook, chạy từng dòng riêng. Timestamp Windows là invocation window (bao gồm phần setup ngắn của script), không phải timestamp từng event. `t1078_off_hours_check` chỉ là tín hiệu ngoài giờ nếu giờ thực tế nằm ngoài giờ theo `ML_TIMEZONE`.

## 4. Kiểm tra UI bổ sung sau LLM

LLM helper chạy Data Agent/NL2SQL, phần diễn giải và Security Agent qua `/api/chat`. SQL execution vẫn cần bạn duyệt thủ công bằng cách nhập `DUYET` sau khi xem SQL; không tự động thực thi truy vấn do model sinh. Sau khi case hoàn tất:

1. Mở `http://localhost:15173`; lab tự dùng virtual admin/tenant hiện tại trong `.env.lab` (không có bước đăng nhập). Lọc theo `started_at`/`finished_at` trong manifest JSON hoặc file Windows JSON.
2. Làm mới Dashboard/Probe; lưu trạng thái trigger, technique, evidence và khoảng dữ liệu. Phân biệt “không trigger” với “không có telemetry”.
3. Kết quả điều tra LLM có sẵn trong `evidence\scenario-runs\<tenant>-baseline-llm.json` và `<tenant>-scenario-llm.json`; không cần hỏi lại cùng câu trong UI. Dùng UI nếu muốn mở lịch sử, xem run hoặc hỏi follow-up.
4. Principal dev trong `.env.lab` giới hạn scope vào tenant hiện tại; không cần Google/OTP. LLM dùng provider/model đã cấu hình và có thể phát sinh phí.
5. Với login hợp lệ, IP mới hoặc đăng nhập ngoài giờ, báo cáo là tín hiệu đáng ngờ khi phù hợp; bản thân chúng không chứng minh compromise.

Trong danh sách scenario, tenant đã có hậu tố `_r01`; lần lặp tiếp theo đổi thành `_r02`, `_r03`, ... rồi gọi lại `Invoke-UbuntuScenario` hoặc `Invoke-WindowsScenario` với ID mới. Hàm tự tạo admin mới. Không xóa DB và không tái dùng tenant cũ.

### Ghi lại kết quả từng case

Giữ PowerShell transcript đang mở trong `$TranscriptPath`; file này lưu lệnh và kết quả ML. Mỗi case có manifest/meta riêng trong `evidence\scenario-runs`. Với từng tenant, ghi thêm vào báo cáo:

- Tenant ID, admin ảo, OS/VM, Collector/source system và trạng thái online.
- Baseline: thời gian UTC, trạng thái manifest, số lượng sự kiện đã ingest và điểm ML.
- Scenario: thời gian UTC, trạng thái manifest, số lượng sự kiện đã ingest, điểm ML/trigger.
- LLM: `run_id`, `status`, provider/model, SQL đã duyệt, answer, assessment và evidence trong file `*-llm.json`.
- UI: SQL Probe/alert và evidence được Security Agent trích dẫn; bổ sung câu hỏi/follow-up nếu cần.
- Sai lệch hoặc thiếu dữ liệu; không xem “không có kết quả” là “không có tấn công” nếu Collector chưa ingest.

Có thể dùng một dòng cho mỗi lần chạy trong bảng báo cáo:

| Case / tenant / admin | Baseline: thời gian, ingest, điểm | Scenario: thời gian, ingest, điểm/trigger | Probe / Agent / RAG | Ghi chú |
|---|---|---|---|---|
|  |  |  |  |  |

Sau khi đã lưu kết quả của các case trong phiên PowerShell, đóng transcript:

```powershell
Stop-LabScenarioSession
```
