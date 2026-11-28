# Đặc tả phạm vi Detection Benchmark cho AI Event Search

**Đặc tả hợp nhất · đối chiếu mã nguồn tại `77f7fae`.** Ba nhóm hành vi trong bản Word trùng với ba probe đang đăng ký trong hệ thống. Nhóm thứ ba là **Valid Accounts (T1078)**. Phần việc mới chủ yếu nằm ở cách tạo mẫu, gán nhãn, so sánh detector và chuyển kết quả sang Investigation. Khoảng cách lớn nhất là bằng chứng thực nghiệm cho từng biến thể.

Căn cứ định hướng gồm *AI_Event_Search_Data_Strategy_Detection_Benchmark.docx* (§1–10), sơ đồ nhóm gửi và quyết định giữ cố định Investigation bằng LLM + RAG. Bản Word chọn DeepSeek API. Sơ đồ vẽ thêm các nhánh so sánh Investigation nhưng nhóm đã thu hẹp câu hỏi nghiên cứu về Detection. Bản Word dẫn `Security_Use_Cases.md`; tại commit rà soát chưa thấy file mang tên này trong Git. Phạm vi hiện hành dưới đây được đối chiếu trực tiếp với [các probe](../app/detect/probes.py) và [cấu hình chữ ký](../app/detect/signatures.yaml).

## 1. Ba use case và mức hỗ trợ hiện tại

| Use case | Hành vi thực sự kích hoạt probe | Khoảng cách với bản Word |
|---|---|---|
| T1046 · Network Service Discovery | Gom theo IP nguồn. Từ 10 sự kiện, xét số cổng đích, số URL/path hoặc tỷ lệ HTTP 404. Dữ liệu mẫu có log Apache và pfSense. | Probe trả số host đích nhưng chưa dùng số này làm điều kiện độc lập cho quét ngang. Tổng các số đếm phân biệt theo phút có thể đếm lại cùng cổng/path. Cần tách điểm cho port scan, horizontal scan và web enumeration. Ghi rõ web enumeration là biến thể quy ước của benchmark. |
| T1110 · Brute Force | Gom theo IP nguồn, host và dịch vụ. Một nhánh xét tổng lỗi từ 20 lần. Nhánh spraying xét số tài khoản, số lần lỗi và tỷ lệ lỗi tài khoản không tồn tại. | Nhánh đầu chưa buộc cùng một tài khoản. Nhánh sau lấy số user lớn nhất trong một bucket phút, có thể bỏ sót các user trải qua nhiều phút hoặc spraying nhắm vào tài khoản hợp lệ. Đầu ra probe mang mã cha. Cần nhãn riêng T1110.001 Password Guessing và T1110.003 Password Spraying để đo recall. |
| T1078 · Valid Accounts | Gom theo IP nguồn và host. Probe cần từ 10 lần lỗi, có lần thành công và hai mốc bucket cách nhau tối đa 60 phút. | Phép cộng hiện tại có thể gồm lỗi của user khác hoặc lỗi xảy ra sau lần thành công. Trong cùng phút cũng chưa xác định được thứ tự. Cần giữ timestamp và tài khoản để đối chiếu chuỗi. Chỉ gán .002 Domain Accounts hoặc .003 Local Accounts khi có bằng chứng loại tài khoản. |

Với T1078, detector phát hiện **dấu hiệu sử dụng tài khoản hợp lệ đáng ngờ**. Ground truth “compromise” cần xác nhận độc lập từ kịch bản. Một người dùng gõ sai mật khẩu rồi đăng nhập đúng là ca benign quan trọng. Ba finding có thể liên quan trong cùng chiến dịch. Investigation có thể nối chuỗi T1046 → T1110 → T1078 sau khi từng use case đã được chấm riêng.

### Phạm vi đã chốt và cấu hình D1 khởi điểm

| Use case | Biến thể | Điều kiện khởi điểm |
|---|---|---|
| T1046 | Vertical Scan | Ít nhất 20 cổng đích phân biệt và 10 sự kiện trong 1 phút. |
| T1046 | Horizontal Scan | Ít nhất 10 host đích, tập trung vào cùng nhóm cổng trong 1 phút. |
| T1046 | Web Path Scan | Ít nhất 10 request và có ít nhất 50 URL path phân biệt hoặc tỷ lệ HTTP 404 từ 70%. |
| T1110.001 | Password Guessing | Ít nhất 20 lần đăng nhập thất bại từ cùng IP nguồn với cùng username trong 10 phút. |
| T1110.003 | Password Spraying | Ít nhất 3 username phân biệt và 5 lần đăng nhập thất bại từ cùng IP nguồn trong 60 phút. |
| T1078 | Valid Accounts | Ít nhất 10 lần thất bại trước một lần thành công. Toàn bộ chuỗi phải cùng IP nguồn, host đích và username trong cửa sổ 60 phút. |

Đánh giá riêng từng biến thể T1046. Báo cáo Recall riêng cho Password Guessing và Password Spraying. Với T1078, giữ cửa sổ cố định 60 phút tính lùi từ lần thành công và chỉ đếm sự kiện thất bại xảy ra trước đó. Dùng metadata tài khoản để phân loại Local Accounts (T1078.003) hoặc Domain Accounts (T1078.002). Khi metadata thiếu hoặc mâu thuẫn, giữ finding ở mã cha T1078 và ghi loại tài khoản chưa xác định.

Các ngưỡng trong bảng là giá trị khởi điểm để kiểm chứng trên validation. Web Path Scan dùng cửa sổ 1 phút theo quyết định MVP. Cách xác định nhóm cổng của Horizontal Scan còn cần đặc tả. Tất cả biến thể cần ground truth để tính false positive và false negative.

## 2. Thành phần có thể tái sử dụng

| Thành phần | Hiện trạng và thay đổi cần có |
|---|---|
| Normalization | Đã có mapping, nạp log và bảng tổng hợp ClickHouse. Có thể dùng bốn nguồn SSH Linux, Windows Security Logon, Apache và pfSense làm điểm xuất phát. Mỗi nguồn cần audit độ phủ trường và nhãn trước khi chọn cho final test. [Pipeline](../app/data/pipeline.py) · [Danh sách nguồn mẫu](../app/data/load.py) |
| Detection | Ba probe tất định là ứng viên D1. Công cụ baseline hiện phục vụ điều tra. Trong mã rà soát chưa thấy bộ D2 MAD, D3 Isolation Forest và D4 Hybrid cùng chấm trên một tập windows. [Probe](../app/detect/probes.py) · [Công cụ điều tra](../app/tools/security_tools.py) |
| Evaluation | Bộ MITRE hiện có 40 tình huống chủ yếu sinh bằng trượt cửa sổ trên dữ liệu demo. Khi nhiều probe cùng kích hoạt, evaluator chọn một mã theo ưu tiên T1078 > T1110 > T1046. Giữ bộ này cho kiểm thử hồi quy. Benchmark mới cần kịch bản độc lập và cho phép cùng window dương tính ở nhiều use case. [Cách tạo đáp án](../eval/build_mitre_scenarios.py) · [Cách chấm](../eval/run_mitre_eval.py) |
| Investigation | Security Agent hiện gọi trực tiếp ba probe và tra tri thức MITRE. Điểm nối mới cần nhận finding đã tạo từ bất kỳ D1–D4 nào, giữ nguyên dự đoán khi viết báo cáo. Chuyên viên có thể truy ngược sự kiện theo quyền tenant. Ngữ cảnh gửi DeepSeek dùng bằng chứng tổng hợp đã kiểm duyệt. [Security Agent](../app/agents/security_agent.py) · [Tri thức RAG](../app/rag/knowledge.py) · [Kiểm soát kết quả](../app/query/results.py) |

Dashboard, quản trị tenant, collector, nhập liệu và truy vấn tiếng Việt tiếp tục phục vụ sản phẩm và demo. Số định dạng log hỗ trợ hoặc điểm NL2SQL không đo hiệu quả Detection.

## 3. Giao thức benchmark

**Đơn vị thực nghiệm** là một cửa sổ hành vi của một nhóm thực thể trong một tenant. Khóa, độ dài, bước trượt và cách xử lý sự kiện đến muộn phải được lưu phiên bản trước khi chấm. Đề xuất dùng khoảng UTC nửa mở `[start, end)` và cho detector chỉ thấy dữ liệu đã có đến lúc phát finding.

| Họ dữ liệu | Khóa và đặc trưng ứng viên |
|---|---|
| Network / Web | IP nguồn và phạm vi quan sát. Đếm cổng, host, path phân biệt trên toàn window. Tính tỷ lệ 404 cho web, tỷ lệ hồi đáp và thống kê byte khi telemetry hỗ trợ. Trường thiếu được đánh dấu riêng. |
| Authentication | Với guessing, nhóm theo IP, host, dịch vụ và user. Với spraying, nhóm theo IP, host, dịch vụ để đếm nhiều user. Với T1078, lấy lần thành công làm mốc và đếm lỗi trước mốc trên cùng ngữ cảnh. Lưu loại tài khoản và căn cứ suy ra nếu có. |

### Chiến lược dữ liệu

| Nguồn | Vai trò | Điều kiện đưa vào benchmark |
|---|---|---|
| OTRF Security Datasets / Mordor | Nguồn bổ sung cho dữ liệu lab sau audit. Ưu tiên tìm scenario cho T1110, T1078 và T1046 khi có telemetry tương ứng. | Xác minh schema, timestamp, host, user, IP, nhãn và attack window ở từng scenario. [Nguồn OTRF](https://github.com/OTRF/Security-Datasets) |
| Lab Windows/Linux | Thu benign baseline, kiểm tra collector, chuẩn bị validation và controlled test cuối. Bắt đầu bằng một scenario có nhãn cho mỗi use case để kiểm tra độ phủ telemetry. | Lưu cấu hình collector, nguồn log, metadata kịch bản và căn cứ nhãn. Tách những phiên dùng để thử collector khỏi final test nếu đã dùng chúng để thiết kế hoặc tinh chỉnh detector. |
| CIC-IDS2017 | Benchmark ngoài riêng cho Network/Flow. Dùng cho T1046 và chỉ xem xét phần T1110 quan sát được từ flow. | Báo riêng theo tập dữ liệu và mức quan sát. Giữ độc lập với benchmark xác thực SSH/Windows. [Nguồn CIC-IDS2017](https://www.unb.ca/cic/datasets/ids-2017.html) |
| LANL Comprehensive Multi-Source Dataset | Nguồn kiểm chứng ngoài cho giai đoạn mở rộng, ưu tiên telemetry xác thực. | Đưa vào khi xác minh được trường, thời gian và căn cứ nối nhãn theo thực thể. [Nguồn LANL](https://csr.lanl.gov/data/cyber1/) |

Inventory của mỗi scenario ghi nguồn và quyền sử dụng, cấu hình collector, phiên bản schema, UTC, thực thể, khoảng quan sát, attack window, độ phủ trường và căn cứ gán nhãn. Benign gồm lưu lượng nền, đăng nhập lỗi hợp lệ và hoạt động quản trị dễ gây báo giả. Độ phủ mỗi nguồn được xác định qua audit trước khi cam kết số mẫu.

**Ground truth và split.** Lưu nhãn theo scenario, thực thể, khoảng thời gian và từng use case, với hai nhãn Attack và Benign. Ghi riêng trường hợp thiếu telemetry hoặc chưa đủ căn cứ gán nhãn. Công bố số lượng và mức độ phủ khi báo cáo. Tách train, validation, test theo phiên/kịch bản và thời gian trước khi sinh window. Các window chồng lấn hoặc dùng chung lịch sử lookback phải nằm cùng split hoặc được ngăn bằng khoảng đệm. Chỉ fit chuẩn hóa, baseline và mô hình trên train. Chọn ngưỡng và cấu hình trên validation. Khóa test manifest rồi mới chạy final. Chốt tỷ lệ chia sau khi kiểm kê được số kịch bản độc lập.

| Detector | Cách xây dựng | Nội dung phải cố định khi chấm |
|---|---|---|
| D1 Rule-based | Chuyển ba probe thành dự đoán theo từng window. Ghi phiên bản SQL, ngưỡng và cách nhóm. | Xuất đủ dự đoán để tính cả TN/FN. Bỏ giới hạn hiển thị top 20 ở đường chấm. Lỗi truy vấn được ghi là lỗi chạy. |
| D2 Statistical | Fit median và MAD trên benign train theo nhóm hành vi. Dùng modified Z-score trên các đặc trưng đã chọn. | Khóa chiều bất thường, cách xử lý MAD bằng 0, baseline ít mẫu và ngưỡng validation. |
| D3 Machine Learning | Fit Isolation Forest bằng scikit-learn trên benign train, tách họ feature network và auth. | Lưu feature schema, xử lý thiếu, seed, tham số, chiều anomaly score và ngưỡng riêng từng use case. |
| D4 Hybrid | Hợp nhất đầu ra D1, D2, D3 trên cùng window. Dùng biểu quyết đa số 2/3 theo cấu hình MVP. | Khóa ngưỡng của từng detector trên validation. Ghi cả kết quả thành phần để so D4 với detector đơn mạnh nhất. |

**Ablation trong giai đoạn mở rộng.** So sánh Rule, MAD, Isolation Forest, Rule + Isolation Forest và Rule + MAD + Isolation Forest trên cùng split và giao thức chấm. Nếu đưa ablation vào báo cáo cuối, khóa các cấu hình trước khi mở test. Isolation Forest chạy bằng Python/scikit-learn. Dữ liệu train ưu tiên benign đã xác minh. Nhãn benign/attack phục vụ validation và test. [Isolation Forest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)

**Chuẩn finding đề xuất.** Mỗi finding mang `finding_id`, `tenant_id`, `window_id`, use case, subtype nếu đủ căn cứ, mốc bắt đầu/kết thúc/phát hiện, thực thể, nguồn telemetry, phương pháp và phiên bản, score nếu có, quyết định và tham chiếu bằng chứng. Lưu riêng ledger dự đoán cho **mọi** window và bảng ground truth chỉ evaluator được đọc. Ground truth, tên scenario tiết lộ đáp án và nhãn dataset không đi vào feature hay prompt. Khi chuyển finding sang Investigation, ghi model DeepSeek, phiên bản prompt, snapshot RAG và nguồn bằng chứng để tái lập báo cáo.

**Tiêu chí nghiệm thu.** Cả bốn detector chạy cùng test manifest của từng use case. Ghép dự đoán theo window, thực thể và mã cha. Báo TP/FP/FN/TN, precision, recall, F1, FPR, số mẫu và số scenario độc lập. Báo kết quả riêng cho Vertical Scan, Horizontal Scan và Web Path Scan. Báo Recall riêng cho Password Guessing và Password Spraying. Ghi N/A nếu biến thể thiếu ground truth và nêu khoảng trống dữ liệu. Macro F1 là trung bình không trọng số F1 của ba mã cha cho mỗi phương pháp. Khi thiếu lớp để tính metric, ghi N/A và nêu độ phủ. Với latency, đề xuất tính thời gian từ lúc hành vi bắt đầu đến finding đúng đầu tiên trong episode, báo trung vị, p95 và số episode bỏ sót. Giữ kết quả external riêng theo nguồn. Báo cáo Investigation cần truy ngược được finding và bằng chứng, và không sửa nhãn dự đoán đã dùng để chấm.

## 4. Các quyết định đã chốt cho MVP

| Hạng mục | Quyết định |
|---|---|
| Window và nhãn | T1046 dùng 1 phút cho cả ba biến thể. Password Guessing dùng 10 phút. Password Spraying dùng 60 phút. Các cửa sổ trượt có stride 1 phút. T1078 dùng lookback 60 phút tính từ thời điểm của từng lần đăng nhập thành công. Nhãn benchmark là Attack/Benign. Gom findings theo attack episode khi tổng hợp kết quả. |
| Dataset | Lab tự thu thập là nguồn chính. Bổ sung OTRF/Mordor sau audit. CIC-IDS2017 là benchmark ngoài riêng cho Network/Flow. LANL dành cho giai đoạn mở rộng. |
| Fusion và ablation | Hybrid dùng biểu quyết đa số. Ít nhất 2 trong 3 detector Rule, MAD và Isolation Forest phải dự đoán dương tính trên cùng mẫu. |
| Investigation | Dùng DeepSeek API + RAG. Cố định model, phiên bản model và snapshot Knowledge Base cho demo. Ma trận so sánh của MVP chỉ gồm bốn detector. |

MVP ưu tiên triển khai và có kết quả benchmark. Adaptive window, weighted fusion, ablation và mở rộng dataset dành cho giai đoạn mở rộng.

## 5. Luồng từ sự kiện đến báo cáo

```mermaid
flowchart LR
    A[Security datasets] --> B[Chuẩn hóa sự kiện]
    B --> C[Features theo cửa sổ hành vi]
    C --> D[Rule · MAD · Isolation Forest · Hybrid]
    D --> E[Security Findings chuẩn hóa]
    A --> F[Ground truth và metadata kịch bản]
    F --> G[Chấm Detection theo use case và biến thể]
    D --> G
    E --> H[DeepSeek API + RAG]
    B --> I[Bằng chứng liên quan đã kiểm duyệt]
    I --> H
    H --> J[Investigation Report]
```

Detection Engine tạo quyết định và anomaly score. Investigation nhận findings cùng bằng chứng được phép theo tenant để diễn giải, tương quan và viết báo cáo. Kết quả chấm Detection lấy từ ledger dự đoán và ground truth độc lập.

## 6. Thứ tự bàn giao

1. **Inventory và ground-truth mapping** có ma trận nguồn × biến thể, trường quan sát được, số scenario độc lập và các khoảng trống.
2. **Labeled dataset, feature schema và split manifest** có ví dụ benign/attack, khóa window và kiểm tra rò rỉ giữa các tập.
3. **Bốn detector và cấu hình đóng băng** có ledger dự đoán cùng schema, chạy lại được theo phiên bản dữ liệu và seed.
4. **Kết quả 4 × 3** kèm độ phủ, latency và phân tích ca bỏ sót/báo giả. Truy ngược mỗi số liệu tới danh sách windows đã chấm.
5. **Demo Investigation cố định** từ finding qua bằng chứng cùng tenant tới báo cáo DeepSeek + RAG. Đánh dấu rõ kết luận nào do detector phát ra và nhận định nào do điều tra bổ sung.
