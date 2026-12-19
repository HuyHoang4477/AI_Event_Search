# Báo cáo tổng hợp thực nghiệm E2E (AES Lab)

- Tổng số phase đã ghi nhận: **30** (Hợp lệ: **30**, Invalid: **0**)
- Phân bố kết cục: `MISS`=5, `PARTIAL`=3, `PASS_BENIGN`=15, `PASS_DETECTED`=7

## 1. Tổng hợp độ chính xác nhận diện theo từng tầng

| Tầng | TP | FP | FN | TN | Precision | Recall | F1 | FPR (Baseline) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **SQL Probe (Rule)** | 9 | 0 | 6 | 15 | 100.0% | 60.0% | 75.0% | 0.0% |
| **ML Detector** | 7 | 0 | 8 | 15 | 100.0% | 46.7% | 63.6% | 0.0% |
| **Signal Hợp nhất (`Probe ∪ ML`)** | 10 | 0 | 5 | 15 | 100.0% | 66.7% | 80.0% | 0.0% |
| **Security Agent (LLM+RAG)** | 7 | 0 | 7 | 15 | 100.0% | 50.0% | 66.7% | 0.0% |
| **E2E Combined** | 7 | 0 | 8 | 15 | 100.0% | 46.7% | 63.6% | 0.0% |

### Phân tách theo từng kỹ thuật MITRE ATT&CK

| Kỹ thuật | Số kịch bản | SQL Probe | ML Detector | Signal (`Probe ∪ ML`) | Security Agent | Baseline FPR |
|---|---:|---:|---:|---:|---:|---:|
| **T1046** | 5 | 4/5 (80.0%) | 3/5 (60.0%) | 5/5 (100.0%) | 3/5 (60.0%) | 0/5 (0.0%) |
| **T1110** | 5 | 4/5 (80.0%) | 4/5 (80.0%) | 4/5 (80.0%) | 3/5 (60.0%) | 0/5 (0.0%) |
| **T1078** | 5 | 1/5 (20.0%) | 0/5 (0.0%) | 1/5 (20.0%) | 1/5 (20.0%) | 0/5 (0.0%) |

## 2. Chất lượng NL2SQL, Grounding & Độ trễ (Latency)

- **Valid SQL Rate (qua 4 lớp Guardrail):** 30/30 (100.0%)
- **Evidence Verification Rate (`verify_evidence`):** 53/61 bằng chứng khớp (86.9%)
- **MITRE RAG Mitigation Citations:** **27** mã `Mxxxx` trích dẫn trên **7** lượt đánh giá an ninh
- **Narrator Zero-Hallucination Rate (`unverified_numbers == 0`):** 24/30 (80.0%)
- **Token Usage (tổng 30 phase có LLM):** **850,637** tokens (726,500 prompt + 124,137 completion; 115 calls; trung bình **28,355** tokens/phase)

| Giai đoạn | Số mẫu | Median (p50, ms) | p95 (ms) |
|---|---:|---:|---:|
| Telemetry Wait | 30 | 5045.0 | 5051.6 |
| SQL Probes | 30 | 67.0 | 82.5 |
| ML Scoring | 30 | 2469.5 | 2943.8 |
| NL2SQL Plan | 30 | 3762.0 | 6837.1 |
| ClickHouse Execute | 30 | 9.0 | 10.0 |
| Narrator | 30 | 3941.5 | 13099.5 |
| Security Agent | 30 | 175.5 | 28462.5 |
| Tổng LLM Pipeline | 30 | 11370.5 | 37082.7 |

## 3. Chi tiết từng lượt chạy (Scenario × Phase)

| Tenant | Phase | Scenario | Expected | Events | Probe | ML Score / Thr | Agent | Tokens | Unverified # | Verdict |
|---|---|---|---|---:|---|---|---|---|---:|---|
| `lab_t1046_baseline_dev_12191009_f357` | baseline | `baseline` | `none` | 31 | `none` | 0.000 / 0.15 (ok) | `none` (-) | 12,300 | 0 | **PASS_BENIGN** |
| `lab_t1046_baseline_dev_12191009_f357` | scenario | `t1046_baseline_dev` | `T1046` | 102 | `T1046` | 0.388 / 0.15 (ok) | `none` (-) | 14,229 | 0 | **PARTIAL** |
| `lab_t1046_failed_burst_12190942_bf03` | baseline | `baseline` | `none` | 27 | `none` | 0.000 / 0.15 (ok) | `none` (-) | 20,561 | 0 | **PASS_BENIGN** |
| `lab_t1046_failed_burst_12190942_bf03` | scenario | `t1046_failed_burst` | `T1046` | 127 | `T1046` | 1.000 / 0.15 (HIT) | `T1046` (low) | 63,900 | 0 | **PASS_DETECTED** |
| `lab_t1046_many_hosts_12190935_b28a` | baseline | `baseline` | `none` | 33 | `none` | 0.000 / 0.15 (ok) | `none` (-) | 12,118 | 0 | **PASS_BENIGN** |
| `lab_t1046_many_hosts_12190935_b28a` | scenario | `t1046_many_hosts` | `T1046` | 125 | `none` | 0.783 / 0.15 (HIT) | `none` (low) | 61,002 | 0 | **PARTIAL** |
| `lab_t1046_many_ports_12190855_bfb0` | baseline | `baseline` | `none` | 31 | `none` | 0.000 / 0.15 (ok) | `none` (-) | 11,988 | 0 | **PASS_BENIGN** |
| `lab_t1046_many_ports_12190855_bfb0` | scenario | `t1046_many_ports` | `T1046` | 104 | `T1046` | 0.388 / 0.15 (ok) | `T1046` (low) | 54,601 | 0 | **PASS_DETECTED** |
| `lab_t1046_volume_spike_12191002_62d7` | baseline | `baseline` | `none` | 32 | `none` | 0.000 / 0.15 (ok) | `none` (-) | 20,175 | 0 | **PASS_BENIGN** |
| `lab_t1046_volume_spike_12191002_62d7` | scenario | `t1046_volume_spike` | `T1046` | 215 | `T1046` | 0.452 / 0.15 (HIT) | `T1046` (high) | 61,844 | 0 | **PASS_DETECTED** |
| `lab_t1078_activity_burst_12191125_7e91` | baseline | `baseline` | `none` | 39 | `none` | 0.835 / 0.65 (ok) | `none` (-) | 12,417 | 1 | **PASS_BENIGN** |
| `lab_t1078_activity_burst_12191125_7e91` | scenario | `t1078_activity_burst` | `T1078` | 37 | `none` | 0.832 / 0.65 (ok) | `none` (-) | 12,266 | 2 | **MISS** |
| `lab_t1078_fail_then_ok_12191130_3744` | baseline | `baseline` | `none` | 40 | `none` | 0.865 / 0.65 (ok) | `none` (-) | 12,817 | 0 | **PASS_BENIGN** |
| `lab_t1078_fail_then_ok_12191130_3744` | scenario | `t1078_fail_then_ok` | `T1078` | 39 | `T1078` | 0.865 / 0.65 (ok) | `T1078` (medium) | 55,112 | 1 | **PASS_DETECTED** |
| `lab_t1078_many_ips_12191119_1f3f` | baseline | `baseline` | `none` | 46 | `none` | 0.835 / 0.65 (ok) | `none` (-) | 12,293 | 1 | **PASS_BENIGN** |
| `lab_t1078_many_ips_12191119_1f3f` | scenario | `t1078_many_ips` | `T1078` | 34 | `none` | 0.835 / 0.65 (ok) | `none` (-) | 15,045 | 0 | **MISS** |
| `lab_t1078_new_ip_12191107_68bf` | baseline | `baseline` | `none` | 39 | `none` | 0.862 / 0.65 (ok) | `none` (-) | 15,764 | 1 | **PASS_BENIGN** |
| `lab_t1078_new_ip_12191107_68bf` | scenario | `t1078_new_ip` | `T1078` | 25 | `none` | 0.862 / 0.65 (ok) | `none` (-) | 15,248 | 1 | **MISS** |
| `lab_t1078_off_hours_12191114_5c8c` | baseline | `baseline` | `none` | 47 | `none` | 0.886 / 0.65 (ok) | `none` (-) | 12,418 | 0 | **PASS_BENIGN** |
| `lab_t1078_off_hours_12191114_5c8c` | scenario | `t1078_off_hours` | `T1078` | 7 | `none` | 0.886 / 0.65 (ok) | `none` (-) | 11,757 | 0 | **MISS** |
| `lab_t1110_fail_then_success_12191051_c573` | baseline | `baseline` | `none` | 20 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 14,744 | 0 | **PASS_BENIGN** |
| `lab_t1110_fail_then_success_12191051_c573` | scenario | `t1110_fail_then_success` | `T1110` | 29 | `T1078` | 0.999 / 0.80 (HIT) | `T1078` (medium) | 77,845 | 0 | **PASS_DETECTED** |
| `lab_t1110_password_spray_12191037_f214` | baseline | `baseline` | `none` | 20 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 22,760 | 0 | **PASS_BENIGN** |
| `lab_t1110_password_spray_12191037_f214` | scenario | `t1110_password_spray` | `T1110` | 48 | `T1110` | 0.999 / 0.80 (HIT) | `T1110.003` (medium) | 47,375 | 0 | **PASS_DETECTED** |
| `lab_t1110_rate_spike_12191044_6a3a` | baseline | `baseline` | `none` | 20 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 12,440 | 0 | **PASS_BENIGN** |
| `lab_t1110_rate_spike_12191044_6a3a` | scenario | `t1110_rate_spike` | `T1110` | 80 | `T1110` | 0.879 / 0.80 (HIT) | `T1110.001` (high) | 49,442 | 0 | **PASS_DETECTED** |
| `lab_t1110_single_account_12191031_7c33` | baseline | `baseline` | `none` | 20 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 21,206 | 0 | **PASS_BENIGN** |
| `lab_t1110_single_account_12191031_7c33` | scenario | `t1110_single_account` | `T1110` | 48 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 19,583 | 0 | **MISS** |
| `lab_t1110_single_ip_12191022_0ae6` | baseline | `baseline` | `none` | 20 | `none` | 0.999 / 0.80 (ok) | `none` (-) | 12,242 | 0 | **PASS_BENIGN** |
| `lab_t1110_single_ip_12191022_0ae6` | scenario | `t1110_single_ip` | `T1110` | 50 | `T1110` | 0.999 / 0.80 (HIT) | `-` (-) | 65,145 | 0 | **PARTIAL** |
