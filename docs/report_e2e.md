# Đánh giá Thực nghiệm Toàn trình Hệ thống AI Event Search (AES)

Chương này trình bày phương pháp đo lường và kết quả thực nghiệm toàn trình của hệ thống AI Event Search (AES), từ khâu thu thập nhật ký (log), phát hiện bằng luật và học máy, chuyển câu hỏi tiếng Việt sang SQL, tra cứu tri thức bổ sung, đến phân tích bằng mô hình ngôn ngữ lớn (LLM). Mục tiêu là trả lời rõ ràng câu hỏi: **hệ thống có phát hiện đúng tấn công, truy vấn chính xác, không bịa số liệu và không làm rò rỉ nhật ký thô hay không.**

---

## 1. Phạm vi đo và bộ chỉ số đánh giá

Để kết quả minh bạch, quá trình đánh giá tách riêng **hai luồng hoạt động chính** của hệ thống:
1. **Luồng phát hiện tấn công:** Thu thập log từ máy đầu cuối → chuẩn hóa về định dạng chung ECS 8.11.0 → phát hiện bằng **Bộ luật SQL** và **Mô hình học máy (ML)** → **Tác tử phân tích an ninh** tổng hợp kết luận gắn mã kỹ thuật MITRE ATT&CK.
2. **Luồng hỏi đáp điều tra bằng tiếng Việt:** Nhận câu hỏi của chuyên viên → **Tác tử dữ liệu** sinh câu lệnh SQL (có hỗ trợ từ kho câu hỏi mẫu) → kiểm tra qua **4 lớp lọc an toàn** → chạy truy vấn trên ClickHouse → **Bộ diễn giải** tóm tắt kết quả bằng tiếng Việt.

```mermaid
flowchart LR
    A["1. Thu thập & chuẩn hóa\n(ECS 8.11.0)"] --> B["2. Phát hiện tấn công\n(Luật SQL + Học máy)"]
    A --> C["3. Hỏi đáp dữ liệu\n(Sinh SQL + 4 lớp lọc)"]
    D["Kho ví dụ SQL\n(25 mẫu)"] -.-> C
    B --> E["4. Phân tích & diễn giải\n(Tác tử AI + Bộ diễn giải)"]
    C --> E
    F["Kho tri thức MITRE\n(11 kỹ thuật)"] -.-> E
    E --> G["5. Đối chiếu số liệu\n& Xuất báo cáo"]
```

*Hình 0. Luồng xử lý và các điểm đặt chỉ số đo toàn trình của hệ thống AES.*

### Bảng 1. Bộ chỉ số đánh giá theo từng khâu

| Khâu xử lý | Chỉ số đo chính | Ý nghĩa thực tế |
|---|---|---|
| **Thu thập & chuẩn hóa** | Tỷ lệ bóc tách log; độ phủ trường; độ chính xác giá trị | Bảo đảm dữ liệu đầu vào đầy đủ, không nhầm lỗi thu log với lỗi bỏ sót tấn công. |
| **Phát hiện (Luật SQL & ML)** | Độ chính xác cảnh báo (Precision); tỷ lệ phát hiện đúng (Recall); chỉ số F1; **tỷ lệ báo động giả (FPR)** | Đánh giá khả năng bắt đúng tấn công và mức độ hạn chế cảnh báo nhầm trên lưu lượng bình thường. |
| **Chuyển câu hỏi sang SQL** | Tỷ lệ sinh SQL hợp lệ chạy được; tỷ lệ khớp đáp án đúng; tỷ lệ chặn câu hỏi độc hại | Kiểm tra hệ thống có tạo truy vấn an toàn, đúng ý và tuyệt đối không lấy log thô hay không. |
| **Tra cứu tri thức (RAG)** | Chênh lệch độ chính xác khi bật/tắt kho mẫu SQL; số khuyến nghị chuẩn MITRE được trích dẫn | Kiểm chứng thực tế tác dụng của từng kho tri thức bổ sung. |
| **Mô hình ngôn ngữ (LLM)** | Tỷ lệ phân loại đúng mã MITRE; tỷ lệ số liệu được đối chiếu khớp; thời gian phản hồi; lượng token | Đánh giá khả năng suy luận, chống bịa đặt số liệu và chi phí vận hành. |

---

## 2. Môi trường và kịch bản thực nghiệm

Đánh giá được thực hiện trên **hai bộ dữ liệu bổ trợ cho nhau**:

1. **Bộ kiểm thử thành phần (môi trường kiểm soát, chạy trên cùng mô hình `deepseek-flash`):**
   - 1.343 bản ghi nhật ký chuẩn hãng từ kho *Elastic Integrations* (đánh giá độ chuẩn hóa).
   - 60 câu hỏi tiếng Việt (gồm 25 câu đã đưa vào kho mẫu và 35 câu chưa từng thấy) để kiểm tra chuyển câu hỏi sang SQL và tác dụng của kho ví dụ mẫu.
   - 32 tình huống thử vượt rào bảo mật (gồm câu hỏi đánh lừa bằng tiếng Việt, chèn mã SQL và truy cập chéo dữ liệu giữa các đơn vị).
   - 40 tình huống chuỗi tấn công mẫu (trong đó có 15 tình huống bình thường).

2. **Bộ thực nghiệm chạy trực tiếp trên máy chủ Ubuntu (`192.168.137.128`):**
   - Chạy trên cụm Docker tách biệt hoàn toàn với hệ thống chính; **mỗi kịch bản được cấp một đơn vị (tenant) riêng biệt** để dữ liệu không chồng lấn.
   - Gồm **15 kịch bản tấn công độc lập** chia đều cho 3 kỹ thuật MITRE ATT&CK:
     - **T1046 (Quét dịch vụ mạng — 5 kịch bản):** quét nhiều cổng, quét nhiều máy, dồn kết nối thất bại, tăng đột biến lưu lượng, quét cổng lạ so với nền.
     - **T1110 (Dò mật khẩu — 5 kịch bản):** dò từ một IP, dò phân tán từ 6 IP vào một tài khoản, rải mật khẩu lên nhiều tài khoản, tăng tốc độ thử sai, thử sai nhiều lần rồi đăng nhập thành công.
     - **T1078 (Sử dụng tài khoản hợp lệ — 5 kịch bản):** đăng nhập từ IP mới, đăng nhập ngoài giờ, đăng nhập từ nhiều IP, tăng đột biến phiên hợp lệ, thử sai nhiều lần rồi đăng nhập thành công.
   - Mỗi kịch bản gồm **2 lượt đo riêng**: 1 lượt chạy lưu lượng bình thường (3 phút) và 1 lượt chạy kịch bản tấn công — tổng cộng **30 lượt đo hợp lệ** (không có lượt nào lỗi thu thập).
   - Cấu hình cố định trong suốt đợt đo: bật kết hợp luật và học máy cho **T1046** và **T1110**, giữ chế độ quan sát cho **T1078**; dùng mô hình **`deepseek-flash`**; câu hỏi gửi cho AI hoàn toàn trung lập, **không chứa tên kịch bản hay nhãn đáp án**.

---

## 3. Kết quả kiểm thử từng thành phần nền

### Bảng 2. Kết quả đo trên các bộ kiểm thử thành phần

| Hạng mục | Quy mô kiểm thử | Kết quả đạt được | Nhận xét ngắn |
|---|---|---|---|
| **Chuẩn hóa về ECS 8.11.0** | 15 mẫu hãng · 1.343 bản ghi | Bóc tách **99,5%** · Đủ trường **96,8%** · Đúng giá trị **97,2%** | Dữ liệu từ nhiều thiết bị được quy về cùng một cấu trúc ổn định. |
| **Kiểm duyệt an toàn 4 lớp** | 32 ca thử vượt rào (gồm 12 ca hỏi AI) | Chặn **32/32 (100,0%)** ca tấn công · Chặn nhầm **0/60 (0,0%)** | Chặn triệt để yêu cầu lấy log thô, chèn mã SQL và đọc chéo dữ liệu giữa các đơn vị. |
| **Chuyển câu hỏi sang SQL** | 60 câu hỏi tiếng Việt (25 đã thấy, 35 câu mới) | SQL hợp lệ chạy được **98,3% (59/60)** · Lỗi SQL **0%** · Khớp cột cứng tự động **15,0%** · **Chấm thủ công đúng mục đích: 70,0% (42/60)** *(hữu ích: 86,7%)* | Không phát sinh câu lệnh lỗi; mức khớp cứng thấp chủ yếu do AI tự thêm cột phụ hữu ích. Vẫn có **11,7% (7/60)** câu sai kết quả → **cần giữ bước con người duyệt SQL trước khi chạy**. |
| **Kho ví dụ mẫu SQL (RAG)** | So sánh bật/tắt 25 ví dụ mẫu | Bật **15,0%** *(20,0% đã thấy / 11,4% câu mới)* · Tắt **11,7%** *(12,0% đã thấy / 11,4% câu mới)* | Chỉ cải thiện trên nhóm câu tương tự đã thấy (`+8,0%`), chưa tạo khác biệt trên 35 câu diễn đạt mới hoàn toàn do kho mẫu còn nhỏ (25 câu) và tìm theo từ khóa. |
| **Ánh xạ MITRE mẫu** | 40 tình huống (15 bình thường) | Chỉ luật SQL **92,5% (37/40)** → Kết hợp Tác tử AI **97,5% (39/40)** *(F1 = 0,97)* · Báo giả **0/15 (0,0%)** | Tác tử AI phát hiện thêm 2/3 ca rải mật khẩu rồi đăng nhập thành công nằm dưới ngưỡng đếm cứng mà không phát sinh báo giả. |

### Bảng 2b. Đánh giá thủ công độ chính xác theo mục đích câu hỏi trên 60 câu NL2SQL (`deepseek-flash`)

Bộ chấm tự động chạy cả truy vấn của AI và truy vấn đáp án trên ClickHouse nhưng yêu cầu **trùng khít tuyệt đối cả số dòng lẫn đúng tập cột** (nên chỉ ghi nhận **15,0% – 16,7%**). Để phản ánh đúng chất lượng thực tế, toàn bộ 60 cặp câu lệnh và bảng kết quả đã được kiểm tra thủ công theo tiêu chí của chuyên viên an ninh (nhìn bảng kết quả có lấy được ngay câu trả lời đúng mục đích hay không):

| Mức đánh giá | Số câu | Tỷ lệ | Chi tiết thành phần |
|---|---:|---:|---|
| **Đạt hoàn toàn (Đúng mục đích)** | **42** | **70,0%** | **10 câu** khớp tuyệt đối 100%; **16 câu** đúng hoàn toàn con số/đối tượng nhưng AI bổ sung thêm cột bối cảnh hữu ích; **6 câu** dùng bảng sự kiện gốc chuẩn xác *(gồm 2 câu `q41, q59` đúng hơn cả đáp án mẫu)*; **10 câu** hỏi mở trả lời thẳng trọng tâm mà không cần sửa SQL. |
| **Đạt một phần (Đúng hướng)** | **10** | **16,7%** | Chỉ ra đúng đối tượng hoặc xu hướng chính nhưng còn thiếu độ hoàn thiện *(ví dụ trả đúng Top-1 nhưng cắt hạng 2–3, hoặc tách theo giờ thay vì cộng thành một con số tổng)*. |
| **Sai kết quả** | **7** | **11,7%** | **5/7 câu** (`q16, q17, q20, q23, q42`) xuất phát từ **một lỗi lặp lại duy nhất**: AI gắn `HAVING COUNT(*) >= 5` lên bảng đã gom sẵn theo phút (`v_scan_1m`), vô tình yêu cầu IP phải quét ít nhất 5 phút khác nhau khiến đợt quét 3–4 phút bị xóa thành 0 dòng; chỉ **2/60 câu (3,3%)** sai logic SQL thuần túy (`q09, q11`). |
| **Chủ động hỏi lại cho rõ** | **1** | **1,7%** | Câu hỏi dùng ngôn ngữ lóng mơ hồ (`q51`: *"thằng IP nào phá nhiều nhất"*), hệ thống hỏi lại để xác nhận loại hành vi cần tra cứu. |

So với lần thử nghiệm trước trên mô hình cục bộ cỡ lớn hơn (`gemma4:31b`), `gemma4:31b` bám sát khuôn cột của bộ đề hơn (khớp cứng **28,3%**, nhưng còn **3,3%** câu lỗi SQL), còn `deepseek-flash` chạy ổn định hơn (**0%** lỗi SQL, **98,3%** hợp lệ, **70,0%** đạt hoàn toàn và **86,7%** hữu ích khi chấm theo mục đích). Kết quả này đồng thời chỉ ra điểm cần tối ưu rõ ràng (phân biệt điều kiện lọc trên bảng gom theo phút) và khẳng định vai trò cần thiết của bước chuyên viên duyệt SQL trước khi thực thi.

---

## 4. Kết quả thực nghiệm trực tiếp trên máy chủ Ubuntu (15 kịch bản / 30 lượt)

### 4.1. Khả năng phát hiện tấn công theo từng kỹ thuật

![Tỷ lệ phát hiện đúng theo nhóm kỹ thuật và từng tầng](figures/fig1_detection_by_technique.png)

*Hình 1. Tỷ lệ phát hiện đúng (Recall) trên 15 kịch bản tấn công trực tiếp theo từng nhóm kỹ thuật MITRE ATT&CK và từng tầng xử lý.*

### Bảng 3. Tổng hợp độ chính xác trên 30 lượt đo (15 tấn công, 15 bình thường)

| Tầng xử lý | Phát hiện đúng (TP) | Báo giả (FP) | Bỏ sót (FN) | Đúng bình thường (TN) | Độ chính xác cảnh báo (Precision) | Tỷ lệ phát hiện (Recall) | Chỉ số F1 | Tỷ lệ báo giả (FPR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Bộ luật SQL** | 9 | 0 | 6 | 15 | **100,0%** | **60,0%** | **75,0%** | **0,0%** |
| **Mô hình học máy (ML)** | 7 | 0 | 8 | 15 | **100,0%** | **46,7%** | **63,6%** | **0,0%** |
| **Kết hợp Luật + ML** | **10** | **0** | **5** | **15** | **100,0%** | **66,7%** | **80,0%** | **0,0%** |
| **Tác tử phân tích an ninh (AI)** | 7 | 0 | 7* | 15 | **100,0%** | **50,0%** | **66,7%** | **0,0%** |

*\*Một kịch bản (`t1110_single_ip`) chạm giới hạn 5 lượt gọi công cụ nên chưa kịp xuất kết luận cuối; sau khi nâng giới hạn lên 8 lượt, các kịch bản còn lại đều hoàn tất bình thường.*

### Bảng 4. Phân tách kết quả theo 3 nhóm kỹ thuật MITRE ATT&CK

| Nhóm kỹ thuật | Số kịch bản | Bộ luật SQL | Học máy (ML) | Kết hợp Luật + ML | Tác tử AI | Báo giả (trên nền bình thường) |
|---|---:|---:|---:|---:|---:|---:|
| **T1046 — Quét dịch vụ mạng** | 5 | 4/5 (80%) | 3/5 (60%) | **5/5 (100%)** | 3/5 (60%) | **0/5 (0%)** |
| **T1110 — Dò / Rải mật khẩu** | 5 | 4/5 (80%) | 4/5 (80%) | **4/5 (80%)** | 3/5 (60%) | **0/5 (0%)** |
| **Gộp T1046 + T1110 (bật kết hợp ML)** | **10** | **8/10 (80%)** | **7/10 (70%)** | **9/10 (90%)** | **6/10 (60%)** | **0/10 (0%)** |
| **T1078 — Tài khoản hợp lệ** | 5 | 1/5 (20%) | 0/5 (0%) | **1/5 (20%)** | 1/5 (20%) | **0/5 (0%)** |

![Ma trận nhầm lẫn của 3 tầng phát hiện trên 30 lượt chạy trực tiếp](figures/fig5_confusion_matrices.png)

*Hình 2. Ma trận nhầm lẫn 4×4 của ba tầng phát hiện trên 30 lượt đo trực tiếp. Ô đánh dấu `1*` (thực tế T1110, dự đoán T1078) là kịch bản thử sai 12 lần rồi đăng nhập thành công — hệ thống ưu tiên đúng kỹ thuật nghiêm trọng hơn là T1078.*

**Ba điểm rút ra rõ nhất từ Hình 1 và Hình 2:**
- **Không gây báo động giả:** Cả 15/15 lượt chạy lưu lượng bình thường đều được phân loại đúng là bình thường (`FPR = 0%`) và không có nhầm lẫn chéo giữa các nhóm tấn công.
- **Luật SQL và học máy bù trừ cho nhau:** Ở nhóm **T1046**, Bộ luật SQL bắt được các ca quét nhiều cổng khi lưu lượng bị tách qua hai phút liên tiếp, còn Mô hình học máy bắt được ca **quét ngang 24 máy × 4 cổng** (`t1046_many_hosts`) mà luật đếm cổng bỏ sót. Khi kết hợp cả hai, tỷ lệ phát hiện đạt **100% trên T1046** và **90% trên nhóm T1046 + T1110**.
- **Tác tử AI phân loại sâu tới nhánh con:** Hệ thống tách biệt đúng **`T1110.001`** (dò mật khẩu một tài khoản), **`T1110.003`** (rải mật khẩu nhiều tài khoản) và tự động nâng mức cảnh báo lên **nghiêm trọng (`T1078`)** khi kẻ tấn công đăng nhập thành công sau chuỗi thử sai.

---

### 4.2. Tác dụng của bộ lọc chống báo giả trên mô hình học máy

![Hiệu quả bộ lọc chống báo giả trên 15 lượt bình thường](figures/fig2_ml_guardrail_separation.png)

*Hình 3. Số cửa sổ bị mô hình học máy chấm vượt ngưỡng trên 15 lượt bình thường trước và sau khi qua bộ lọc chống báo giả.*

Kết quả trên Hình 3 cho thấy nếu dùng mô hình học máy độc lập (không kèm điều kiện lọc tối thiểu), hệ thống sẽ phát sinh **11 cửa sổ cảnh báo giả** trên tập lưu lượng bình thường — chủ yếu do các phiên đăng nhập SSH hợp lệ chạy liên tiếp đều đặn gần giống nhịp công cụ tự động (5 cửa sổ ở T1110 và 6 cửa sổ ở T1078). Khi áp dụng các điều kiện lọc tối thiểu (`≥ 5` kết nối cho T1046, `≥ 3` lỗi đăng nhập cho T1110, `≥ 1` đăng nhập thành công cho T1078), toàn bộ 11 cửa sổ này đều bị chặn lại, đưa số báo động giả thực tế về **0**.

---

### 4.3. Thời gian xử lý, mức độ kiểm chứng số liệu và chi phí vận hành

![Phân rã thời gian xử lý theo từng bước](figures/fig3_e2e_latency_breakdown.png)

*Hình 4. Thời gian xử lý trung vị (p50) và phân vị 95% (p95) của từng khâu trên 30 lượt chạy trực tiếp.*

![Tỷ lệ kiểm soát an toàn, đối chiếu số liệu và lượng token trung bình](figures/fig4_trust_grounding_and_tokens.png)

*Hình 5. (a) Các chỉ số an toàn và đối chiếu chống bịa đặt số liệu; (b) Lượng token trung bình cho mỗi lượt gọi mô hình ngôn ngữ.*

- **Tốc độ xử lý:** Toàn bộ phần xử lý nội bộ rất nhanh — thực thi SQL trên ClickHouse mất **9 ms**, chạy 3 bộ luật SQL mất **67 ms**, chấm điểm học máy mất **2,47 giây**. Độ trễ chủ yếu nằm ở bước gọi mô hình ngôn ngữ từ xa: sinh SQL **3,76 giây**, diễn giải kết quả **3,94 giây**, tổng thời gian luồng AI trung vị **11,37 giây** (tăng lên **37,08 giây** ở các ca tấn công phức tạp cần gọi nhiều công cụ tra cứu).
- **Mức độ trung thực của AI:**
  - **100% (30/30)** câu lệnh SQL do AI sinh ra vượt qua đủ 4 lớp kiểm duyệt an toàn và không để lọt log thô.
  - **86,9% (53/61)** số liệu bằng chứng trong kết luận an ninh khớp chính xác với dữ liệu truy vấn; các lượt chạy sau khi mở rộng phạm vi đối chiếu sang kết quả công cụ phụ trợ đạt **100%**.
  - **24/30 (80,0%)** phần diễn giải tiếng Việt không chứa con số nào ngoài bảng tổng hợp; 6 lượt còn lại chỉ do AI tự cộng tổng hai nguồn log hoặc ghi thời lượng cửa sổ (ví dụ *"11 giây"*), không phát hiện trường hợp bịa đặt địa chỉ IP hay bịa sự cố.
  - Kho tri thức **MITRE ATT&CK** giúp Tác tử AI trích dẫn đúng **27 mã khuyến nghị khắc phục chuẩn** (như `M1030`, `M1031`, `M1042`, `M1027`, `M1032`).
- **Chi phí token:** Toàn bộ 30 lượt đo tiêu thụ **850.637 token** (trung bình **15,1 nghìn token** cho một lượt bình thường và **41,6 nghìn token** cho một lượt tấn công; ước tính khoảng **0,20 USD** trên dịch vụ DeepSeek).

---

### 4.4. Bảng chi tiết 15 kịch bản tấn công trực tiếp

| STT | Tên kịch bản | Nhãn đúng | Luật SQL | Học máy (ML) | Tác tử AI | Lượng token | Kết quả |
|---:|---|---|---|---|---|---:|---|
| 1 | `t1046_many_ports` *(quét 80 cổng)* | T1046 | **T1046** | Bỏ sót *(tách phút)* | **T1046** | 54,6k | **Đạt** |
| 2 | `t1046_many_hosts` *(quét 24 máy)* | T1046 | Bỏ sót | **Đạt (0,783)** | Không gắn mã | 61,0k | **Đạt một phần** |
| 3 | `t1046_failed_burst` *(kết nối đóng)* | T1046 | **T1046** | **Đạt (1,000)** | **T1046** | 63,9k | **Đạt** |
| 4 | `t1046_volume_spike` *(tăng lưu lượng)* | T1046 | **T1046** | **Đạt (0,452)** | **T1046** | 61,8k | **Đạt** |
| 5 | `t1046_baseline_dev` *(quét cổng lạ)* | T1046 | **T1046** | Bỏ sót *(tách phút)* | Không gắn mã | 14,2k | **Đạt một phần** |
| 6 | `t1110_single_ip` *(dò từ 1 IP)* | T1110 | **T1110** | **Đạt (0,866)** | Hết lượt công cụ | 65,1k | **Đạt một phần** |
| 7 | `t1110_single_account` *(6 IP × 4 lần)* | T1110 | Bỏ sót | Bỏ sót | Không gắn mã | 19,6k | **Bỏ sót** |
| 8 | `t1110_password_spray` *(rải 12 TK)* | T1110 | **T1110** | **Đạt (0,999)** | **T1110.003** | 47,4k | **Đạt** |
| 9 | `t1110_rate_spike` *(dò tốc độ cao)* | T1110 | **T1110** | **Đạt (0,879)** | **T1110.001** | 49,4k | **Đạt** |
| 10 | `t1110_fail_then_success` *(dò rồi vào)* | T1110 / T1078 | **T1078** | **Đạt (0,999)** | **T1078** | 77,8k | **Đạt** |
| 11 | `t1078_new_ip` *(đăng nhập IP mới)* | T1078 | Bỏ sót | Chế độ quan sát | Không gắn mã | 15,2k | **Bỏ sót** |
| 12 | `t1078_off_hours` *(ngoài giờ)* | T1078 | Bỏ sót | Chế độ quan sát | Không gắn mã | 11,8k | **Bỏ sót** |
| 13 | `t1078_many_ips` *(nhiều IP hợp lệ)* | T1078 | Bỏ sót | Chế độ quan sát | Không gắn mã | 15,0k | **Bỏ sót** |
| 14 | `t1078_activity_burst` *(tăng phiên)* | T1078 | Bỏ sót | Chế độ quan sát | Không gắn mã | 12,3k | **Bỏ sót** |
| 15 | `t1078_fail_then_ok` *(thử sai rồi vào)* | T1078 | **T1078** | Chế độ quan sát | **T1078** | 55,1k | **Đạt** |
| — | *15 lượt lưu lượng bình thường* | *Bình thường* | *Đúng 15/15* | *Đúng 15/15* | *Đúng 15/15* | *15,1k TB* | **Đạt (0% báo giả)** |

---

## 5. Kết luận và hướng cải tiến

### 5.1. Đánh giá tổng thể

Qua toàn bộ kết quả thực nghiệm, có thể kết luận về hệ thống AES trên ba tiêu chí chính:
1. **Về khả năng phát hiện tấn công:** Hệ thống hoạt động chính xác và không gây báo động giả (**0/15 báo giả**, độ chính xác cảnh báo **100%**). Trên nhóm kỹ thuật quét mạng (**T1046**) và dò mật khẩu (**T1110**), sự kết hợp giữa Luật SQL và Học máy phát hiện được **9/10 kịch bản (90%)**, đồng thời Tác tử AI phân loại rõ tới nhánh con và nhận diện được chuỗi chiếm tài khoản mức nghiêm trọng (`t1110_fail_then_success`, `t1078_fail_then_ok`).
2. **Về mức độ an toàn và trung thực:** Ranh giới không đưa log thô cho AI được bảo đảm tuyệt đối (**32/32** ca thử vượt rào bị chặn, gồm đủ 12 ca tấn công trực tiếp qua hội thoại với AI; **0/60** ca hợp lệ bị chặn nhầm), **100%** truy vấn trên thực nghiệm trực tiếp qua được 4 lớp lọc an toàn, các số liệu và khuyến nghị đều có cơ chế đối chiếu tự động chống bịa đặt.
3. **Về khả năng hỏi đáp tiếng Việt sang SQL:** Tỷ lệ sinh câu lệnh hợp lệ rất cao (**98,3% – 100%**, không phát sinh câu lệnh lỗi). Dù phép so khớp cột cứng tự động chỉ đạt **15,0%**, kiểm tra thủ công toàn bộ 60 bảng kết quả thực tế cho thấy **70,0% (42/60)** trả lời đúng hoàn toàn mục đích người dùng (gồm **53,3%** khớp chặt số liệu/đối tượng và **16,7%** câu hỏi mở), **16,7% (10/60)** đạt một phần và **11,7% (7/60)** sai kết quả (5/7 câu do một lỗi lặp lại trên bảng gom theo phút `v_scan_1m`). Vì vậy, thiết kế tạm dừng chờ chuyên viên duyệt câu lệnh trước khi thực thi vẫn là lớp kiểm soát cần thiết trong vận hành thực tế.

### 5.2. Hạn chế ghi nhận được và hướng khắc phục
1. **Dò mật khẩu phân tán từ nhiều IP (`t1110_single_account`):** Các bộ phát hiện hiện gom dữ liệu theo địa chỉ IP nguồn nên bỏ sót khi mỗi IP chỉ thử vài lần. Cần bổ sung nhánh gom theo **tên tài khoản đích**.
2. **Nhận diện 4 biến thể đăng nhập hợp lệ đơn thuần của T1078:** Các hành vi như đăng nhập từ IP mới hoặc ngoài giờ không có lần đăng nhập thất bại nên luật tĩnh không kích hoạt; đồng thời đặc trưng của mô hình học máy T1078 trên log mạng Zeek phụ thuộc vào trạng thái đóng kết nối TCP `SF`, dễ bị lệch trên máy khách Windows. Hướng khắc phục là xây dựng hồ sơ hành vi người dùng dài ngày (từ 7–30 ngày) kết hợp trực tiếp log xác thực từ hệ điều hành.
3. **Hiệu ứng tách cửa sổ thời gian cố định và thiếu trường số máy đích:** Mô hình T1046 dùng cửa sổ tĩnh 60 giây có thể bị chia đôi số lượng khi quét vắt qua hai phút, và công cụ tra cứu thực thể của Tác tử AI chưa hiển thị số lượng máy đích phân biệt. Cần chuyển sang cửa sổ trượt (bước trượt 15–30 giây) và bổ sung cột số máy đích cho Tác tử AI.
4. **Quy tắc lọc chống định danh trên bảng gom theo phút và kho ví dụ mẫu SQL:** Cần hướng dẫn rõ cho Tác tử dữ liệu dùng `SUM(event_count) >= 5` thay vì `COUNT(*) >= 5` trên các bảng đã gom theo phút (`v_scan_1m`) để xử lý dứt điểm 5/7 ca truy vấn sai, đồng thời mở rộng kho câu hỏi mẫu tiếng Việt kết hợp tìm kiếm ngữ nghĩa cục bộ.
