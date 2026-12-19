# Kế hoạch thực nghiệm phát hiện end-to-end trên lab

## 1. Mục tiêu

Đánh giá trên từng kịch bản liệu AI Event Search có:

1. Thu thập và chuẩn hóa được telemetry sinh ra trong lab.
2. Phát hiện đúng tín hiệu bằng SQL Probe và/hoặc ML.
3. Đưa ra kết luận Security Agent phù hợp với bằng chứng.
4. Trình bày kết quả đủ căn cứ để chuyên viên kiểm tra.

Đơn vị chấm chính là **một lần chạy scenario**, không phải từng dòng log. Kết quả phải thể hiện riêng từng tầng để phân biệt lỗi thu thập, phát hiện, phân loại và diễn giải.

> Đây là kiểm thử hành vi trong môi trường lab được kiểm soát. Các lần đăng nhập hợp lệ sau nhiều lần thất bại hoặc từ IP mới là tín hiệu mô phỏng; chúng không tự chứng minh tài khoản đã bị chiếm đoạt.

## 2. Phạm vi

### 2.1. Ubuntu VMware/WSL2

- Một kịch bản nền `baseline`.
- 15 scenario hành vi: 5 T1046, 5 T1110, 5 T1078.
- Telemetry chính: Zeek `zeek_conn`, SSH `sshd_auth`, và HTTP lab ghi Apache access log.

### 2.2. Windows Sandbox/VM (phần mở rộng)

Script `run_windows_auth_lab.ps1` tạo 5 tình huống T1110 và 4 tình huống T1078, dùng Windows Security Event ID 4624/4625 qua `winsec_logon`.

Script Windows hỗ trợ chạy riêng một scenario bằng `-Scenario <name>` hoặc chạy nhóm bằng `-Phases t1110|t1078`. Khi truyền cả hai, `-Scenario` được ưu tiên.

### 2.3. Ngoài phạm vi chấm chính

NL2SQL RAG là chức năng hỗ trợ chuyên viên đặt câu hỏi và truy vấn dữ liệu, không phải detector. Có thể đánh giá riêng như một tác vụ điều tra bổ trợ, nhưng không tính vào tiêu chí phát hiện tấn công chính.

## 3. Danh mục kịch bản và nhãn kỳ vọng

Nhãn dưới đây mô tả tín hiệu cần kiểm tra, không khẳng định mọi hành vi đều là tấn công ngoài đời.

### 3.1. Ubuntu: baseline và T1046

| Tên scenario | Tín hiệu được tạo | Kết quả phát hiện cần kiểm tra |
|---|---|---|
| `baseline` | HTTP bình thường và số phiên SSH hợp lệ thấp | Ca âm tính: không kết luận có tấn công |
| `t1046_many_ports` | Một nguồn chạm nhiều cổng TCP đích | T1046 |
| `t1046_many_hosts` | Một nguồn kết nối nhiều host lab | T1046; phải xác nhận multi-IP/routing hoạt động |
| `t1046_failed_burst` | Nhiều kết nối TCP bị từ chối tới cổng đóng | T1046 |
| `t1046_volume_spike` | Lưu lượng tăng mạnh so với nền | T1046 |
| `t1046_baseline_dev` | Kết nối tới nhiều cổng chưa thấy ở baseline | T1046 |

### 3.2. Ubuntu: T1110

| Tên scenario | Tín hiệu được tạo | Kết quả phát hiện cần kiểm tra |
|---|---|---|
| `t1110_single_ip` | Nhiều lần xác thực SSH/Web thất bại từ một nguồn | T1110 |
| `t1110_single_account` | Một tài khoản nhận lỗi từ nhiều IP nguồn | T1110; cần xác nhận đủ IP nguồn |
| `t1110_password_spray` | Một IP thử nhiều tài khoản, gồm tài khoản không tồn tại | T1110; kiểm tra nhánh spraying nếu dữ liệu đủ căn cứ |
| `t1110_rate_spike` | Tần suất xác thực thất bại tăng nhanh | T1110 |
| `t1110_fail_then_success` | Chuỗi thất bại rồi đăng nhập thành công | Phát hiện chuỗi T1110; kết luận cuối có thể ưu tiên T1078 |

### 3.3. Ubuntu: T1078

| Tên scenario | Tín hiệu được tạo | Kết quả phát hiện cần kiểm tra |
|---|---|---|
| `t1078_new_ip` | Tài khoản lab hợp lệ đăng nhập từ IP mới | Cảnh báo/nghi vấn T1078; không gọi là compromise chỉ dựa vào tín hiệu này |
| `t1078_off_hours` | Tài khoản lab hợp lệ đăng nhập ngoài giờ theo timezone cấu hình | Cảnh báo/nghi vấn T1078 khi điều kiện thời gian đúng |
| `t1078_many_ips` | Một tài khoản hợp lệ đăng nhập từ nhiều IP | Cảnh báo/nghi vấn T1078; xác nhận multi-IP hoạt động |
| `t1078_activity_burst` | Tài khoản nền thấp tạo nhiều phiên liên tiếp | Cảnh báo/nghi vấn T1078 |
| `t1078_fail_then_ok` | Nhiều lần SSH thất bại rồi nhiều phiên hợp lệ | T1078; kiểm tra tương quan cùng nguồn và thứ tự |

### 3.4. Windows Sandbox/VM

| Phase | Scenario được script tạo | Kết quả phát hiện cần kiểm tra |
|---|---|---|
| `t1110` | `t1110_single_ip`, `t1110_single_account`, `t1110_password_spray`, `t1110_rate_spike`, `t1110_fail_then_success` | T1110; chuỗi thất bại rồi thành công cần xem xét T1078 |
| `t1078` | `t1078_baseline_valid`, `t1078_off_hours_check`, `t1078_activity_burst`, `t1078_fail_then_ok` | Ca đăng nhập hợp lệ bình thường làm đối chứng; các tín hiệu bất thường cần cảnh báo phù hợp |

`t1078_off_hours_check` chỉ tạo đăng nhập thành công; cần ghi lại thời gian và timezone thực tế. Không mặc định rằng lần chạy đã diễn ra ngoài giờ.

## 4. Thiết kế thực nghiệm

### 4.1. Cấu hình cố định và lưu vết

Trước mỗi đợt chạy, ghi lại:

- Commit/revision của mã nguồn.
- Ngày giờ UTC, cấu hình tenant lab và nguồn telemetry.
- Phiên bản model, provider và ngưỡng ML đang dùng.
- Cấu hình collector, timezone ML, tùy chọn `--multi-ip`.
- Scenario, lần lặp, `started_at`, `finished_at`, trạng thái và counts từ manifest.

Không đưa API key, mật khẩu, private key hoặc dữ liệu nhạy cảm vào manifest hay báo cáo.

### 4.2. Số lần lặp và thứ tự

- Chạy baseline trong tenant riêng của từng scenario trước lượt tấn công tương ứng; không dùng một baseline toàn cục cho các tenant mới.
- Chạy từng scenario riêng, không chạy toàn bộ 15 scenario trong cùng một khoảng chấm.
- Thực hiện tối thiểu 3 lần lặp mỗi scenario nếu thời gian và lab cho phép; ghi mỗi lần bằng một manifest riêng.
- Nếu một run bị lỗi setup, thiếu telemetry hoặc `fallback_single_host`, đánh dấu **invalid run**, sửa nguyên nhân rồi chạy lại; không tính là detector false negative.
- Chạy lại baseline như ca âm tính ở đầu và cuối mỗi đợt để phát hiện báo động giả hoặc cấu hình bị lệch.

### 4.3. Cô lập dữ liệu

- Dùng tenant mới cho từng scenario từng lần lặp; đặt ID có tên scenario và hậu tố lần chạy.
- Không xóa toàn bộ ClickHouse/PostgreSQL. Tenant mới cô lập log và lịch sử Security Agent mà không ảnh hưởng dữ liệu khác.
- Cấu hình Collector vào đúng tenant đang chạy; giữ checkpoint `state.json` khi đổi tenant để tránh phát lại log cũ. Xác nhận dữ liệu mới đến đúng tenant trước khi chấm.
- Chạy baseline trong tenant của scenario trước khi chạy tình huống đó. Lưu ý baseline Ubuntu mặc định dùng primary source IP; các scenario dùng secondary IP có thể cold-start cho ML, cần đánh dấu rõ thay vì coi là đã warm-up.
- Dùng timestamp từ manifest để truy vấn đúng run. Không gộp kết quả của tenant/scenario khác vào lượt hiện tại.
- Bộ lệnh PowerShell từng scenario, bao gồm bước ghi manifest, chấm ML và giới hạn UI, nằm trong [bộ lệnh chạy độc lập](./e2e_scenario_commands.md).

### 4.4. Điều kiện an toàn

- Chỉ chạy vào Ubuntu VMware/WSL2, Windows Sandbox hoặc VM do nhóm kiểm soát.
- Chỉ dùng địa chỉ mục tiêu IPv4 private RFC 1918; không dùng hostname hay IP public.
- Chạy `--dry-run` trước lần chạy live đầu tiên.
- Dùng tài khoản lab không có quyền quản trị và SSH key riêng cho lab.
- Windows companion chỉ chạy trong Windows Sandbox/VM cô lập, không chạy trên máy trạm chính.
- Sau đợt thử nghiệm, dùng cleanup của lab để gỡ tài khoản, cấu hình, IP và dịch vụ thử nghiệm.

## 5. Quy trình end-to-end cho mỗi scenario

### Bước 1: Kiểm tra môi trường

1. Xác nhận backend, ClickHouse, Ubuntu victim và collectors đang hoạt động.
2. Xác nhận `sshd_auth` và `zeek_conn` gửi dữ liệu; bật thêm `winsec_logon` nếu chạy Windows.
3. Kiểm tra cấu hình target private, SSH key và quyền multi-IP.
4. Chạy dry-run để xác nhận tên scenario và tùy chọn.

### Bước 2: Tạo baseline và phát sinh scenario

Với từng scenario, dùng tenant riêng; chạy baseline và scenario bằng **hai lần gọi runner riêng biệt** trong cùng tenant để ML có thể dùng baseline làm lịch sử tham chiếu. Xác nhận Collector đã nhận baseline trước khi phát sinh scenario. Lệnh dưới đây minh họa riêng lệnh baseline và scenario cho tenant `lab_t1046_many_ports_r01`; bộ hàm và danh sách lệnh cho toàn bộ Ubuntu/Windows nằm trong [runbook](./e2e_scenario_commands.md).

```powershell
# Lần gọi 1: baseline
uv run python scripts\lab_attack_ubuntu\run_ubuntu_lab_attack.py `
  --target <UBUNTU_PRIVATE_IP> `
  --authorized-key <LAB_PRIVATE_KEY> `
  --multi-ip `
  --baseline-minutes 3 `
  --scenarios baseline `
  --manifest .\evidence\scenario-runs\lab_t1046_many_ports_r01-baseline.json

# Xác nhận Collector đã nhận baseline, rồi gọi lần 2: chỉ scenario
uv run python scripts\lab_attack_ubuntu\run_ubuntu_lab_attack.py `
  --target <UBUNTU_PRIVATE_IP> `
  --authorized-key <LAB_PRIVATE_KEY> `
  --multi-ip `
  --scenarios t1046_many_ports `
  --manifest .\evidence\scenario-runs\lab_t1046_many_ports_r01-scenario.json
```

Tạo tenant mới cho mỗi scenario/lần lặp, chuyển Collector sang tenant đó, rồi thay scenario/manifest. Baseline và scenario tương ứng dùng chung tenant nhưng là hai lượt chạy riêng; không chạy scenario tấn công khác trong tenant này. `--multi-ip` cần thiết với những scenario dựa trên nhiều IP/host; nếu bị fallback, ghi run là invalid cho mục tiêu đó.

Windows companion (chỉ trong Windows Sandbox/VM):

```powershell
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -DryRun
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Scenario t1110_password_spray -DryRun
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Scenario t1110_password_spray
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Phases t1110
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Phases t1078
```

Có thể thay `t1110_password_spray` bằng một trong các scenario Windows ở bảng mục 3.4. Lưu transcript đầu ra, UTC chạy và scenario/phase. Script Windows chưa sinh manifest JSON tự động.

### Bước 3: Xác nhận telemetry đã tới

1. Chờ tối thiểu 25–30 giây cho collector và materialized views cập nhật.
2. Kiểm tra số sự kiện nhận được, source system, timestamp và thực thể trong khoảng run.
3. Với T1046, xác nhận `zeek_conn` có flow/cổng/host phù hợp.
4. Với xác thực SSH, xác nhận `sshd_auth` có lỗi/thành công và user/source IP phù hợp.
5. Nếu chấm HTTP, nạp access log lab vào `apache_access` theo quy trình ingest; ghi riêng việc này vì log Web không tự đi qua collector SSH.
6. Nếu thiếu telemetry, không chấm detector; ghi `ingest_failed` và xử lý trước.

### Bước 4: Chấm SQL Probe

1. Làm mới Dashboard hoặc gọi luồng probe có sẵn.
2. Ghi riêng từng probe: đã chạy/chưa chạy, có đủ loại dữ liệu đầu vào không, trigger hay không, technique, evidence và khoảng thời gian.
3. Phân biệt **không trigger** với **không có dữ liệu để kiểm**.
4. Với scenario chuỗi, kiểm tra đúng quan hệ thực thể và thứ tự sự kiện; không chỉ nhìn tổng số lỗi.

### Bước 5: Chấm ML

Chạy scoring theo cửa sổ UTC của scenario trong manifest, chọn kỹ thuật và source system phù hợp:

```powershell
$env:ML_SHADOW_ENABLED = "true"

uv run --group ml python scripts\run_ml_shadow.py `
  --tenant <LAB_TENANT> `
  --from <START_UTC> `
  --to <END_UTC> `
  --techniques T1046 `
  --source-system zeek_conn
```

Với SSH/auth, dùng `sshd_auth` và kỹ thuật phù hợp (`T1110,T1078`); với Windows, dùng `winsec_logon`. Ghi lại cửa sổ thực tế đã chấm, threshold, model/version, score, quyết định trigger và thông báo lỗi. Cửa sổ phải có `to > from`; nếu mở rộng quanh ranh giới bucket thời gian, ghi rõ độ mở rộng và kiểm tra không kéo dữ liệu run khác vào.

### Bước 6: Chấm Security Agent và phần trình bày

1. Từ cảnh báo tương ứng, chạy **Điều tra** trong UI ở chế độ hỗ trợ ML phù hợp.
2. Ghi technique cuối, severity, confidence, affected entities, evidence, attack chain, công cụ được gọi và lỗi nếu có.
3. Với `fail_then_success`, kiểm tra Agent có phân biệt tín hiệu dò mật khẩu với kết luận chiếm dụng tài khoản hay không; không yêu cầu T1110 phải là technique cuối nếu có căn cứ T1078.
4. Ghi kết quả MITRE knowledge/Mitigation nếu được đưa vào kết luận, và Narrator có diễn giải đúng các số liệu không.
5. Lưu run ID, thời gian, JSON/export nếu UI/API hỗ trợ, và ảnh chụp màn hình làm bằng chứng. Không coi ảnh chụp là thay thế cho số liệu máy đọc được.

Hiện tại CLI `eval/run_mitre_eval.py` chấm bộ MITRE cố định trong `eval/gold/mitre_scenarios.jsonl`, không tự lấy thời gian từ manifest Ubuntu. Nếu cần chạy toàn bộ chấm live bằng CLI có thể tái lập, cần bổ sung runner nhận manifest; thực nghiệm hiện tại có thể dùng CLI cho sinh scenario và ML, UI cho probe/điều tra.

### Bước 7: Tùy chọn — NL2SQL RAG như tác vụ điều tra riêng

Chỉ thực hiện nếu báo cáo đánh giá cả khả năng chuyên viên truy vấn sau cảnh báo:

1. Chuẩn bị trước cùng một bộ câu hỏi cho từng scenario, không tiết lộ nhãn kỳ vọng cho model.
2. Chạy các câu hỏi ở hai chế độ bật/tắt SQL-example RAG với cùng provider/model và cùng dữ liệu.
3. Chấm QueryIR, SQL hợp lệ, kết quả dữ liệu và thời gian.
4. Báo kết quả ở mục riêng; không cộng vào recall phát hiện.

## 6. Tiêu chí chấm

### 6.1. Trạng thái mỗi run

| Trạng thái | Quy tắc |
|---|---|
| `PASS_DETECTED` | Telemetry hợp lệ; probe/ML/Agent có finding phù hợp với tín hiệu mong đợi, có evidence truy nguyên được |
| `PARTIAL` | Có một tầng phát hiện nhưng tầng sau bỏ sót hoặc phân loại/diễn giải chưa đúng |
| `MISS` | Telemetry hợp lệ nhưng không tầng phát hiện nào tạo finding phù hợp |
| `FALSE_ALARM` | Ca baseline/đối chứng bình thường bị kết luận là tấn công |
| `INVALID_RUN` | Setup/ingest thiếu, scenario không tạo đủ sự kiện, thời gian sai hoặc fallback làm mất điều kiện cần |
| `INCONCLUSIVE` | Có telemetry nhưng ground truth/tín hiệu chưa đủ để phân biệt kết luận đúng sai |

Một lần LLM trả lời “có tấn công” nhưng không có bằng chứng hỗ trợ không được tính là pass.

### 6.2. Chỉ số báo cáo

Báo theo scenario và theo kỹ thuật:

- Số run hợp lệ / số run dự kiến.
- Tỉ lệ phát hiện đúng ở từng tầng: Probe, ML, Security Agent.
- TP, FP, FN, TN ở **đơn vị run/scenario**; nêu rõ cách xử lý `PARTIAL` và `INCONCLUSIVE`.
- Recall = TP / (TP + FN).
- Precision = TP / (TP + FP).
- F1 = 2 × Precision × Recall / (Precision + Recall).
- False-positive rate trên các ca baseline/đối chứng.
- Detection latency từ lúc scenario bắt đầu đến finding đầu tiên đúng.
- ML score/threshold, evidence verification rate, LLM/tool-call latency và lỗi.
- Median và p95 latency khi có đủ số lần lặp; kèm số run.

Không coi các lần cắt thời gian hoặc các cửa sổ chồng lấn là những scenario độc lập. Với ít scenario, báo số đếm và giới hạn dữ liệu; không khẳng định khả năng tổng quát ngoài lab.

## 7. Bảng ghi kết quả

Tạo một dòng cho mỗi lần chạy:

| Run ID | Scenario | Expected signal | UTC start/end | Source | Ingest | Probe | ML score/trigger | Agent technique | Evidence | Latency | Status | Notes |
|---|---|---|---|---|---|---|---|---|---|---:|---|---|
|  |  |  |  |  |  |  |  |  |  |  |  |  |

Bảng tổng hợp báo cáo:

| Scenario | Runs hợp lệ | Probe đúng | ML đúng | Agent đúng | False alarm | Median latency | Kết luận |
|---|---:|---:|---:|---:|---:|---:|---|
| `baseline` |  |  |  |  |  |  |  |
| `t1046_many_ports` |  |  |  |  |  |  |  |
| `...` |  |  |  |  |  |  |  |

## 8. Dữ liệu cần lưu làm phụ lục

- Manifest JSON của mỗi lượt Ubuntu.
- Transcript Windows theo phase (nếu chạy).
- Tóm tắt collector/ingest và source system.
- Kết quả Probe, ML score/threshold và Security Assessment.
- Cấu hình model/version/threshold, commit mã nguồn và khoảng thời gian chấm.
- Ảnh chụp UI tối thiểu cho trạng thái collector, Dashboard và kết quả điều tra.
- Bảng kết quả ở mục 7; không đưa secrets hoặc raw log nhạy cảm vào báo cáo.

## 9. Giới hạn và cách diễn giải

1. Đây là lab có kiểm soát với hành vi được tạo có chủ đích; không đại diện cho toàn bộ tấn công thực tế.
2. T1046/T1110/T1078 được kiểm tra bằng các indicator cụ thể, không chứng minh mọi biến thể ATT&CK.
3. Những scenario T1078 dùng tài khoản lab hợp lệ tạo ra dấu hiệu đáng chú ý, nhưng không phải bằng chứng độc lập về tài khoản bị xâm nhập.
4. Baseline ngắn không đại diện đầy đủ cho hành vi bình thường dài hạn. Ghi rõ dữ liệu tham chiếu và lookback ML thực tế.
5. Kết quả model từ dataset/notebook hoặc benchmark MITRE synthetic phải trình bày tách biệt với kết quả lab live.
6. Nếu chỉ dùng UI cho bước Security Agent, ghi rõ thao tác thủ công để người đọc không nhầm đây là một benchmark CLI tự động hoàn toàn.

## 10. Checklist đóng đợt thực nghiệm

- [ ] Đã chạy baseline và ghi lại ca đối chứng.
- [ ] Đủ 15 scenario Ubuntu; scenario multi-IP không bị fallback.
- [ ] Đã ghi rõ có/không chạy 9 tình huống Windows theo phase.
- [ ] Mỗi run có manifest hoặc transcript và thời gian UTC.
- [ ] Đã xác nhận ingest trước khi chấm detector.
- [ ] Đã ghi kết quả riêng Probe, ML, Security Agent và evidence.
- [ ] Đã đánh dấu invalid/missing data, không tính thành detector miss.
- [ ] Đã giữ evidence và không xóa dữ liệu ngoài tenant lab; baseline/cold-start được ghi rõ.
- [ ] Đã chạy cleanup môi trường lab và lưu đủ phụ lục.
- [ ] Báo cáo giới hạn, không suy rộng từ lab thành hiệu năng production.
