# Kế hoạch tích hợp Machine Learning vào AI Event Search

> **Trạng thái:** Đang kiểm chứng — chưa triển khai ML runtime vào AES.  
> **Notebook nghiên cứu:** `notebooks/Unified_SOC_AllInOne_Colab.ipynb`  
> **Model registry:** `notebooks/Unified_SOC_ML/03_model_registry/`  
> **Mục tiêu:** triển khai theo từng domain, bắt đầu bằng shadow mode và chỉ bật cảnh báo sau khi đạt tiêu chí nghiệm thu.

> **Tiến độ hiện tại:** đã cài nhóm dependency `ml`, audit artifacts và chạy đánh giá holdout theo IP/dataset cho Network. Chưa có scorer tích hợp vào AES. Kết quả leave-one-dataset-out chưa đạt chất lượng để đưa model vào beta scoring; xem mục 2.

---

## 1. Mục tiêu và nguyên tắc

Tích hợp scoring ML vào nền tảng hiện có, hiện dùng ba SQL probes (`T1046`, `T1110`, `T1078`) và Security Agent. Model chỉ bổ sung bằng chứng; không thay thế các probes đã có cho đến khi có kết quả đánh giá và quyết định riêng.

Nguyên tắc bắt buộc:

1. **Feature parity:** feature runtime phải tái tạo đúng cách tiền xử lý, thứ tự cột, đơn vị, cửa sổ và quy tắc null của model đã train. Không suy diễn feature mapping chỉ từ tên ECS.
2. **Shadow trước khi cảnh báo:** ban đầu lưu và đo kết quả ML, không để ML tự nâng severity hay ảnh hưởng kết luận của analyst.
3. **Bằng chứng kiểm chứng được:** Security Agent chỉ được trích score, số lượng và thời gian detection lấy từ truy vấn đã xác minh trong ClickHouse.
4. **Cách ly tenant theo thiết kế hiện tại:** mọi bảng tenant-scoped phải có `tenant_id`, quyền SELECT tối thiểu, deny-default row policy và policy tenant cụ thể. API dùng tài khoản tenant tương ứng.
5. **Artifact có thể tái lập:** lưu model, preprocessing, metadata, feature schema, phiên bản thư viện và checksum như một đơn vị phát hành.
6. **Chạy lại an toàn:** scoring, retry và backfill không tạo detection trùng hoặc incident mới mỗi lần chạy.

## 2. Đánh giá hiện trạng notebook và registry

Notebook là prototype nghiên cứu đa domain, không phải runtime production. Các điểm sau cần được xử lý trong plan:

- Network có nhánh kết hợp rule và ML (`rule OR score >= threshold`); một số detection ghi `detection_scope="window_10s"`. Registry lại ghi cửa sổ 30 giây cho model Network được chọn trong bản plan cũ. Cần chốt model, chế độ hybrid hay ML-only, và cửa sổ dựa trên benchmark tương ứng.
- README của registry ghi DNS Rules là lựa chọn tốt nhất trong benchmark hiện tại. Vì vậy DNS ML không được coi là domain bật sẵn; cần chứng minh ML cải thiện tiêu chí đã chốt trên dữ liệu phù hợp.
- README báo latency Network/Web xấp xỉ 629–649 ms và Process có FPR 36,36%. Cần xác nhận cách đo, kích thước đầu vào và khả năng tái lập trước khi dùng các số này làm SLO.
- Cloud IsolationForest là unsupervised; metadata có `contamination=0.03` và threshold `0.5`, nhưng runtime chưa có quy ước được xác nhận về chiều score, phép chuyển score và ngưỡng cảnh báo.
- Metadata Web và Process mô tả 250 chiều TF-IDF, nhưng thư mục model hiện không có `tfidf.joblib`. Chưa thể chạy inference đúng với artifacts hiện tại.
- Detection trong notebook dùng entity khác nhau theo domain: IP nguồn cho DNS/Web/Cloud, hostname cho Process; Cloud trong notebook dùng IP nguồn. Correlation theo chuỗi `entity_key` và bucket 15 phút chưa chứng minh các giá trị cùng biểu diễn một thực thể.
- Một số detection mẫu dùng `tenant_id="default_soc"`; production phải lấy tenant từ batch/dữ liệu thật.
- Detection ID và incident ID trong notebook sinh ngẫu nhiên; cách này không đủ idempotent cho job retry hoặc backfill.

Các kết luận trên là căn cứ để kiểm chứng trước khi chọn domain pilot, không phải xác nhận chất lượng hay độ chính xác production của model.

### Kết quả tự thẩm định tự động trên artifacts hiện có

Repo có notebook đã lưu output, `05_reports/all_domains_benchmark.csv` và parquet/jsonl detection mẫu. Đã đọc các artifacts này; chưa chạy lại notebook hoặc tải lại dataset. Các kết quả dưới đây là đánh giá code/data protocol, không phải analyst xác nhận sự cố:

| Domain | Bằng chứng hiện có | Đánh giá tự thẩm định |
|---|---|---|
| Network | Notebook có train/validation/test theo thứ tự thời gian trong từng dataset/nhãn; threshold được tune trên validation. Tuy nhiên notebook chọn model tốt nhất bằng F1 trên test rồi export model đó. Các cửa sổ cũng không được holdout theo source/entity. Output notebook tạo detection `window_10s`, trong khi metadata artifact hiện tại ghi `window_size_seconds=30`. | **Chưa duyệt production.** Cần đánh giá lại bằng test lockbox chưa dùng để chọn model, holdout theo dataset/source hoặc thời gian phù hợp, và xác nhận artifacts được export từ đúng cửa sổ. Metrics đang báo cáo có thể lạc quan do dùng test để chọn model. |
| DNS | Benchmark CSV báo LightGBM F1 0.775, recall 0.632, FPR 0%; DNS Rules F1 0.880, recall 0.933, FPR 1.96%. | **Chưa có căn cứ thay Rules.** ML giảm FPR nhưng giảm recall và F1 trên benchmark này; cần xác nhận chi phí false positive/false negative và split theo entity/host trước khi cân nhắc chạy shadow. |
| Cloud | Notebook fit IsolationForest trên toàn bộ các window, rồi lấy score/prediction trên chính các window đó. `yr_c` được tạo từ rule heuristics (IAM write/denied ratio), không phải nhãn độc lập. Score được min-max normalize trên toàn tập; detections là hợp của rule và IF. | **Không có đánh giá holdout hợp lệ.** Chưa thể phê duyệt ngưỡng, score hay model Cloud cho cảnh báo. Cần holdout theo thời gian/principal và nhãn độc lập hoặc review có cấu trúc; runtime không được phụ thuộc min/max toàn tập. |
| Web | Benchmark CSV báo kết quả rất cao (F1 xấp xỉ 1), nhưng notebook chia theo class theo thứ tự dòng và không giữ riêng host/entity. Artifact thiếu fitted TF-IDF vectorizer. | **Chưa duyệt runtime.** Metric cần xác minh trên split theo host/time độc lập; thiếu vectorizer là blocker trực tiếp cho inference. |
| Authentication | Output notebook: train 663 window nhưng 0 attack; test 223 window nhưng chỉ 1 attack. | **Không đủ dữ liệu dương tính để đánh giá classifier.** Chưa tích hợp model. |
| Process | Output notebook: train 41 window với 1 attack; test 12 window với 1 attack. Benchmark báo FPR 36.36%; thiếu vectorizer. | **Không đủ dữ liệu để tin cậy metric; chưa tích hợp.** |

Detection parquet/jsonl hiện là output của notebook, không phải ground truth độc lập để tính precision/recall. Tự thẩm định có thể kiểm tra split, leakage, parity, metrics và invariants; không thể khẳng định một detection cụ thể là sự cố thật nếu không có nhãn đáng tin cậy.

**Dữ liệu và môi trường có sẵn:** workspace có parquet `02_unified_events_parquet/` cho sáu domain. Network có 1.200.000 event đã gắn nhãn, sáu bộ UWF, khoảng thời gian 2021-12 đến 2025-07 và 165 địa chỉ nguồn duy nhất. Mỗi bộ được sample thành đúng 120.000 benign và 80.000 attack (40% attack), nên precision/PR-AUC không đại diện prevalence production. Nhóm dependency tùy chọn `ml` đã được thêm vào `pyproject.toml`/`uv.lock`; scikit-learn được ghim ở 1.6.1 để khớp phiên bản lưu trong artifact.

**Đánh giá bổ sung đã chạy:** `scripts/evaluate_unified_network_holdout.py` tái tạo feature Network 30 giây từ parquet, chia source IP thành train/validation/test trước khi windowing (không trùng IP), train LightGBM mới, chọn threshold trên validation với mục tiêu FPR ≤1%, rồi chấm test đúng một lần. Kết quả chi tiết nằm ở `notebooks/Unified_SOC_ML/05_reports/network_group_holdout_eval.json`:

| Metric trên IP-holdout test | Kết quả |
|---|---:|
| Test windows / attack prevalence | 64.707 / 7,91% |
| Threshold chọn từ validation | 0,95 |
| Validation FPR / đạt constraint 1% | 0,56% / Có |
| Test precision / recall / F1 | 87,90% / 95,20% / 91,40% |
| Test FPR | 1,13% — vượt constraint 1% |
| Cảnh báo trên test | 5.546 (85,7 trên 1.000 windows) |
| Precision suy ra ở prevalence giả định 1% / 0,1% / 0,01% | 46,1% / 7,8% / 0,84% |

Đây là model LightGBM **train mới cho phép đánh giá này**, không phải model artifact trong registry. Split tách IP nhưng vẫn dùng chung các bộ dữ liệu và khoảng thời gian; dữ liệu gốc đã sample theo nhãn. Precision suy ra chỉ là phép tính theo TPR/FPR test giả định transfer được sang prevalence mục tiêu, không phải dự báo đã xác nhận. Kết quả đủ để nói pipeline đánh giá chạy được và Network đáng tiếp tục thử offline; chưa đủ để duyệt shadow trên tenant thật hoặc cảnh báo production. Cần đánh giá thêm trên dataset/thời gian độc lập và phân phối tự nhiên, đồng thời kiểm tra feature parity với ECS.

**Đánh giá dataset holdout sau đó:** `scripts/evaluate_unified_network_dataset_holdout.py` giữ nguyên từng bộ UWF làm test; IP trùng với dataset test bị loại khỏi train/validation. Threshold chỉ chọn trên validation. Kết quả tổng hợp lưu tại `notebooks/Unified_SOC_ML/05_reports/network_dataset_holdout_30s.json` và `network_dataset_holdout_10s.json`:

| Cửa sổ | Precision | Recall | F1 | FPR | Alert/1.000 windows | Prevalence test |
|---|---:|---:|---:|---:|---:|---:|
| 10 giây | 36,1% | 65,1% | 46,4% | 6,07% | 90,3 | 5,01% |
| 30 giây | 39,2% | 64,6% | 48,8% | 4,09% | 64,6 | 3,92% |

FPR và precision dao động mạnh giữa các dataset (cửa sổ 30 giây: FPR từng fold từ 0,01% đến 13,18%; cửa sổ 10 giây: từ 0,02% đến 21,15%). Đây là dấu hiệu model/feature chưa chuyển được ổn định giữa các nguồn UWF. Phép đánh giá giữ dataset test tách biệt tốt hơn split IP đơn lẻ; kết quả này thay thế kết luận lạc quan từ split IP đơn lẻ khi quyết định readiness. **Network hiện không qua cổng đánh giá cho beta scoring.**

**Kết luận hiện tại:** Network không đạt cổng để tạo cảnh báo beta (FPR trung bình 4,09%, có fold 13,18%). Để kiểm tra tiềm năng trên dữ liệu AES, đã dựng một đường **shadow thử nghiệm thủ công**: CLI chấm tối đa 4.000 cửa sổ/lần, ghi bảng riêng có TTL 30 ngày và dashboard chỉ đọc số tổng hợp. Shadow mặc định tắt; điểm không đi vào alert hay Security Agent. Đây là cách đo phân phối điểm và khối lượng giả lập, chưa chứng minh phát hiện đúng vì chưa có nhãn độc lập trên tenant.

**Trạng thái môi trường AES (2026-12-05):** Docker services đang chạy; migration `09_ml_shadow.sql` đã áp thành công. Tài khoản AI và explorer tenant `acme` đọc được bảng shadow. Toàn bộ `soc_unified_events` hiện có 6 Network events của `acme/pfsense_fw` vào 2026-03-07; ngoài ra có Web/auth logs. Batch thử đã chấm 6 sự kiện thành 2 cửa sổ 30 giây và lưu đúng 2 điểm. Score lần lượt **0,380** và **0,829**, đều dưới ngưỡng **0,95**; đây chỉ là smoke replay mẫu rất nhỏ, không đủ để kết luận hiệu quả/FPR. Một lần thử trước trên khoảng không có Network trả 0 windows và không ghi dòng.

**Cổng trước shadow có ý nghĩa:** trên nguồn pfSense hiện có, `event_outcome=success` đi cùng `event_action=pass`, còn `failure` đi cùng `block`; runtime dùng `event_outcome=success` làm success class và các outcome còn lại là thất bại, tương ứng cách parquet tạo `outcome_state`. Singleton `std` được chuẩn hóa về 0 như lúc train. Tuy nhiên, chỉ có 6 Network events thực tế; cần thêm network telemetry để kiểm tra đầy đủ parity 12 feature (nhất là tie-break của `dominant_dst_port`, null/default và các nguồn khác). Kết quả hiện tại không đủ để kết luận hiệu quả/FPR; precision/recall/FPR cần ground truth/review độc lập.

**Lệnh chạy batch shadow** (ví dụ tenant dev `acme`; thay khoảng bằng thời gian có Network events):

```powershell
$env:ML_SHADOW_ENABLED = "true"
uv run --group ml python scripts/run_ml_shadow.py --tenant acme --source-system pfsense_fw --from 2026-03-07T03:04:30Z --to 2026-03-07T03:05:30Z --limit 1000
```

Migration đã được áp dụng. Batch reader dùng tài khoản ClickHouse chỉ đọc theo tenant, còn CLI ghi điểm bằng admin client vào bảng shadow riêng. Dashboard hiển thị các batch được chấm trong 30 ngày gần nhất và kèm thời gian event. Tắt biến môi trường `ML_SHADOW_ENABLED` sau lần chạy nếu không muốn tiếp tục chạy CLI shadow.

## 3. Phạm vi model và cổng quyết định

| Domain | Artifact hiện có | Điều kiện trước khi pilot | Trạng thái ban đầu |
|---|---|---|---|
| Network | Candidate LightGBM shadow-only, 12 feature | Xác nhận parity, nguồn tenant có nhãn/review và workload; benchmark hiện không qua cổng FPR | Chỉ cho shadow quan sát thủ công; chưa đủ điều kiện bật cảnh báo beta |
| DNS | Nhiều classifier; metadata có 7 feature | So sánh với DNS Rules hiện tại trên cùng dữ liệu và cùng tiêu chí false positive/recall | Chưa bật; chỉ pilot nếu có cải thiện hữu ích |
| Cloud | IsolationForest; metadata có 6 feature | Xác minh feature parity, score direction/calibration, ngưỡng và định danh principal/entity | Chưa bật; shadow sau khi score được đặc tả |
| Web | LGBMClassifier, metadata có 257 feature | Export đúng fitted vectorizer; xác minh feature parity và đo latency | Chặn do thiếu vectorizer |
| Authentication | Classifier artifacts tồn tại | Kiểm tra số lượng/nguồn nhãn attack, split theo thời gian/host và benchmark; không suy luận chỉ từ artifact tồn tại | Chưa tích hợp |
| Process | LGBMClassifier, metadata có 254 feature | Export vectorizer; tăng và kiểm chứng tập đánh giá; xử lý FPR cao đã báo cáo | Chặn do artifact và chất lượng đánh giá |

Không bật tự động domain nào chỉ vì model file tồn tại. Quyết định pilot được ghi lại cùng model version, feature schema, dataset/evaluation window, threshold và kết quả benchmark.

## 4. Kiến trúc mục tiêu

```text
Ingest chung: app/data/pipeline.py
        │
        ├── ClickHouse: soc.soc_unified_events
        │       ├── SQL probes: app/detect/probes.py (giữ nguyên)
        │       └── ML scoring worker (bật bằng cấu hình, ban đầu shadow)
        │               ├── đọc batch theo tenant/source/time
        │               ├── feature extraction đã version hóa
        │               ├── model + preprocessing từ registry
        │               └── soc.soc_detections (idempotent, tenant scoped)
        │
        └── Security Agent: chỉ đọc bằng chứng tổng hợp đã xác minh
                └── sau nghiệm thu mới cho phép hiển thị ML/correlation
```

Scoring là job nền, tách khỏi thời gian phản hồi upload/chat. Ingest chỉ ghi nhận phạm vi batch và enqueue job sau khi commit thành công. Job phải có trạng thái, retry có giới hạn, log lỗi không chứa log thô, và CLI backfill dùng chung scorer.

## 5. Kế hoạch triển khai theo phase

### Phase 0 — Kiểm chứng notebook, model và dữ liệu

- [x] Ghi lại benchmark gốc, split, threshold, metrics và latency trong `05_reports/all_domains_benchmark.csv`.
- [x] Audit split/leakage của notebook; xác định model selection Network dùng test và domain split không giữ entity độc lập.
- [x] Đánh giá Network 10s/30s bằng split source-IP disjoint và leave-one-dataset-out; lưu script và JSON report.
- [x] So sánh DNS ML với DNS Rules trên benchmark gốc; ML chưa thắng theo F1/recall hiện có.
- [x] Kiểm tra Cloud evaluation; xác nhận fit/score cùng dữ liệu và pseudo-label heuristic nên không phải holdout hợp lệ.
- [ ] Chọn domain pilot theo kết quả Phase 0. Hiện chưa domain nào đạt ngưỡng; Network không qua cổng dataset holdout.
- [x] Ghi giới hạn dữ liệu và kết luận readiness trong tài liệu này.

**Cổng qua phase:** có dataset/evaluation window độc lập, metric tái lập, threshold được giải thích, latency đo được và domain pilot được chọn rõ ràng.

### Phase 1 — Artifact và registry runtime

- [x] Tạo vị trí runtime thử nghiệm riêng `models/registry/network/LightGBM/v2.1.0-shadow/`; runtime không phụ thuộc notebook/Colab khi load.
- [x] Tạo metadata cho candidate: domain, model/version, feature schema/order, preprocessing pipeline, threshold/score semantics, thư viện, nguồn train và checksum SHA-256.
- [x] Thêm optional dependency group `ml` và ghim scikit-learn 1.6.1 tương thích artifact hiện có; backend mặc định không cài nhóm này.
- [x] Xây registry shadow allowlist: kiểm tra metadata/checksum, load lazy/cache, từ chối sai version/trạng thái/feature order; không nhận đường dẫn từ request.
- [ ] Không cho model thiếu preprocessing artifact vào trạng thái ready. Với Web/Process, cần export fitted vectorizer và xác minh đúng số chiều trước khi xét lại.
- [x] Thêm cấu hình mặc định tắt `ML_SHADOW_ENABLED=false`, giới hạn window mỗi lần và cố định model version trong registry shadow.

**Cổng qua phase:** registry tải được model đã duyệt và preprocessing tương ứng; feature count/order khớp manifest; model không được chọn khi thiếu artifact.

### Phase 2 — Feature extraction và parity

- [x] Có truy vấn aggregate 30 giây trong `app/ml/scorer.py`, giới hạn tenant, source tùy chọn và time range; không đọc raw message/command.
- [ ] Lập bảng đối chiếu feature: công thức notebook, cột ECS nguồn, kiểu/đơn vị, null/default, window/group key và test fixture.
- [x] Chốt `failed_connection_ratio` từ ECS `event_outcome=success` so với các outcome còn lại; chuẩn hóa singleton standard deviation về 0 như train.
- [x] Candidate shadow cố định cửa sổ 30 giây và dùng score ML-only (không kết hợp Rules); chỉ là lựa chọn quan sát, chưa là quyết định bật detection.
- [ ] DNS: chốt domain parsing, entropy, query type và xử lý hostname Unicode/trailing dot đúng với train.
- [ ] Cloud: chốt mapping CloudTrail/ECS, principal key, action classification và cách tính denied/CLI ratios.
- [ ] Web/Process chỉ thực hiện khi vectorizer đã được đóng gói và cùng bước tiền xử lý lúc train.
- [ ] Không đưa raw event hoặc URL/command thô vào `feature_snapshot`; chỉ lưu feature đã cho phép, đã giới hạn kích thước và không chứa dữ liệu nhạy cảm không cần thiết.
- [ ] So sánh vector runtime với vector notebook trên fixture/parquet kiểm soát; parity chưa được xác nhận và là điều kiện bắt buộc trước khi diễn giải kết quả tenant.

**Cổng qua phase:** parity test cho mọi feature của domain pilot, kể cả null, dữ liệu biên, timezone, cửa sổ và thứ tự cột.

### Phase 3 — Detection schema, tenant isolation và idempotency

- [x] Tạo schema riêng `soc.soc_ml_shadow_scores` cho điểm quan sát, tenant/source/domain/scope, model/feature versions, window, event references và feature snapshot allowlist; đây không phải bảng detection/alert.
- [x] Chốt kiểu score của candidate là xác suất lớp dương từ classifier (attack score), không khẳng định đã hiệu chuẩn thành xác suất production; lưu `score_semantics` trong metadata.
- [x] Chọn `ReplacingMergeTree(scored_at)`, partition theo tenant/tháng và TTL 30 ngày; summary dùng `FINAL` theo score ID ổn định để xử lý merge/dedup logic.
- [x] Viết migration lặp an toàn và quyền SELECT tối thiểu cho AI/explorer; migration đã áp dụng và truy vấn được.
- [x] Thêm deny-default row policy và tenant policies acme/globex theo mẫu `05_grants.sql`; provisioning tenant mới thêm policy qua `app/tenants.py`.
- [x] CLI yêu cầu tenant tường minh; đọc bằng tài khoản AI theo tenant và chỉ ghi kết quả cho tenant đó bằng admin client trong script vận hành.
- [x] Dùng score ID ổn định theo tenant + source + model version + window/entity; `ReplacingMergeTree` kết hợp `FINAL` cho summary dedup logic.
- [x] Xác nhận AI/explorer `acme` đọc được bảng shadow; chưa kiểm tra cách ly chéo tenant bằng dữ liệu fixture.

**Cổng qua phase:** kiểm thử cách ly hai tenant, deny-default, ghi/chạy lại, dedup và query bằng từng tài khoản production-like.

### Phase 4 — Worker scoring, shadow mode và vận hành

- [x] Tạo `app/ml/scorer.py` chấm một batch có tenant/source/time bounds; chỉ model Network shadow allowlist.
- [ ] Tạo worker/job queue phù hợp hạ tầng hiện có; scoring lỗi không làm rollback dữ liệu ingest và không kéo dài request upload.
- [ ] Thêm trạng thái job, retry giới hạn, dead-letter/error visibility, metrics và timeout; tránh log raw events hoặc secrets.
- [x] Tạo `scripts/run_ml_shadow.py` dùng cùng scorer, yêu cầu tenant và thời gian tường minh, tối đa 7 ngày/4.000 windows mỗi lần.
- [x] Kết quả ghi vào bảng shadow và dashboard người dùng; không tạo detection/alert, không đổi severity, không vào Security Agent/LLM.
- [x] Áp migration khi ClickHouse sẵn sàng; xác nhận tài khoản AI/explorer tenant đọc được bảng shadow.
- [x] Smoke-run CLI trên khoảng trống: 0 windows, không ghi dòng.
- [x] Replay 6 Network events `acme/pfsense_fw`: 2 cửa sổ, score 0,380 và 0,829; đều dưới 0,95.
- [ ] Thu thêm network telemetry, xác nhận parity đầy đủ 12 feature và chạy shadow đủ mẫu/thời gian đại diện.
- [ ] Thêm worker/job queue, retry có giới hạn và đo throughput/p50/p95; hiện mới có CLI thủ công, không tự chạy sau ingest.
- [ ] Đo tỷ lệ dữ liệu đủ feature, throughput, p50/p95 latency, lỗi, số window vượt ngưỡng và tài nguyên; precision/FPR cần nhãn hoặc review độc lập.
- [ ] Đối với IsolationForest, ghi nhận raw `decision_function`/`score_samples`, chiều score và cách hiệu chuẩn đã duyệt; không tự quy đổi về 0–1 nếu chưa định nghĩa/calibrate.

**Cổng qua phase:** đạt ngưỡng vận hành và chất lượng đã chốt ở Phase 0 trong khoảng shadow đủ đại diện; có quy trình tắt/rollback theo domain.

### Phase 5 — Correlation có định danh thực thể rõ ràng

- [ ] Định nghĩa `entity_type` và `entity_key` chuẩn hóa theo domain (ví dụ IP, hostname, cloud principal); tránh so sánh chuỗi giữa các loại khác nhau.
- [ ] Chỉ nối entity qua mapping có nguồn tin cậy (ví dụ asset inventory/identity mapping); ghi provenance và thời hạn hiệu lực của mapping.
- [ ] Thay bucket 15 phút bằng thuật toán cửa sổ trượt đã định nghĩa; tránh ranh giới bucket bỏ sót detection ở hai phía biên.
- [ ] Định nghĩa incident key ổn định, cập nhật incident khi có detection mới, đóng incident sau thời gian không hoạt động và xử lý late events.
- [ ] Hiệu chuẩn risk/severity trên dữ liệu review; không cộng điểm tuyến tính hoặc gọi CRITICAL chỉ dựa số domain khi chưa đánh giá.
- [ ] Chạy correlation ở chế độ offline/shadow, kiểm tra false-link và missed-link trước khi dùng trong agent/UI.

**Cổng qua phase:** có bộ case kiểm chứng correlation, tỷ lệ ghép đúng được analyst chấp nhận và incident idempotent qua replay.

### Phase 6 — Security Agent và giao diện

- [ ] Thêm probe ML vào `app/detect/probes.py` theo mẫu cố định, giới hạn phạm vi thời gian/domain/source và tenant.
- [ ] Cập nhật `verify_evidence()` để kiểm chứng các con số ML từ chính kết quả truy vấn; không cho LLM tự tính hoặc khẳng định score ngoài evidence.
- [ ] Chỉ trả feature snapshot allowlist/tóm tắt; không cung cấp log thô hay nội dung nhạy cảm cho LLM.
- [ ] Chỉ thêm tool chi tiết/correlation khi đã qua Phase 5; tool có schema và giới hạn kết quả rõ ràng.
- [ ] Tích hợp `Rules only`/`Rules + ML` sau khi shadow đạt; quyền bật ML phải tuân theo allowlist hệ thống và domain đã nghiệm thu.
- [ ] Sau cùng mới hiển thị model, score semantics, thời gian, entity và correlation trên Search/Dashboard; phân biệt rõ anomaly score với xác suất tấn công.
- [ ] Có feature flag/tắt nhanh theo domain và model version.

**Cổng qua phase:** test evidence không cho LLM trích số không tồn tại; UI hiển thị đúng semantics/tenant; rollback về Rules-only hoạt động.

## 6. Tiêu chí nghiệm thu tổng

Một domain chỉ được bật cảnh báo chính thức khi đáp ứng tất cả điều kiện:

- [ ] Artifact và preprocessing đầy đủ, checksum/version được kiểm tra lúc load.
- [ ] Feature parity được xác nhận trên test fixtures và dữ liệu holdout.
- [ ] Precision/recall/false-positive đạt ngưỡng thống nhất trước khi đánh giá; kết quả có cỡ mẫu và khoảng thời gian báo cáo.
- [ ] Latency/throughput và tài nguyên đạt giới hạn vận hành đã thống nhất.
- [ ] Tenant isolation được kiểm tra bằng tài khoản/row policy; retry và backfill không sinh bản ghi logic trùng.
- [ ] Shadow mode đủ dài và đại diện; analyst review kết quả, có quy trình điều chỉnh threshold/version.
- [ ] Security Agent chỉ dùng evidence truy vấn được và UI thể hiện score đúng ý nghĩa.
- [ ] Có hướng dẫn rollback/tắt domain và giám sát drift/chất lượng sau triển khai.

Các con số ngưỡng cụ thể (ví dụ p95 latency, false-positive budget, thời gian shadow) cần được chốt theo tải và yêu cầu SOC trước Phase 0; không gán mặc định từ benchmark notebook.

## 7. Kiểm thử cần bổ sung

- Unit: registry/manifest/checksum, feature formulas, vectorizer dimensions, score semantics và xử lý dữ liệu biên.
- Parity: so sánh feature và prediction giữa notebook/exported pipeline với runtime trên cùng bản ghi/batch.
- Integration: worker enqueue/retry/backfill, ghi detection idempotent, truy vấn probe và `verify_evidence()`.
- Isolation: tenant A không đọc được detections tenant B; user thiếu policy nhìn thấy 0 dòng; worker không ghi sai tenant.
- Correlation: cùng entity qua ranh giới cửa sổ, khác entity type, mapping hết hạn, duplicate và late event.
- Vận hành: ML tắt, model lỗi/thiếu file, ClickHouse chậm, job retry và rollback về Rules-only.

## 8. Quyết định cần ghi nhận trước khi code

1. Domain pilot được chọn sau Phase 0 và tiêu chí nghiệm thu cụ thể.
2. Với Network: model/threshold nào, hybrid hay ML-only, cửa sổ và nguồn feature nào.
3. Với Cloud: định danh entity, cách đánh giá/hiệu chuẩn score và ngưỡng nào.
4. Thời hạn shadow, false-positive budget, p95 latency và owner duyệt kết quả analyst.
5. Vị trí registry chính thức, dependency packaging và retention cho detections/incidents.

Không triển khai UI, bật model cho mọi tenant hoặc đưa score vào kết luận Security Agent trước khi các cổng tương ứng được nghiệm thu.
