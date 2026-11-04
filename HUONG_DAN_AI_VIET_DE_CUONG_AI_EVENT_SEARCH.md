# Prompt chi tiết để AI soạn đề cương hoàn chỉnh

> **Cách dùng:** Sao chép toàn bộ nội dung từ mục **PROMPT BẮT ĐẦU** đến hết tệp này vào AI. Toàn bộ thông tin, kiến trúc, công nghệ, số liệu thực nghiệm và giới hạn trong prompt này đã được đối chiếu, cập nhật đồng bộ 100% với hệ thống mã nguồn thực tế của dự án **AI Event Search** (`c:\AI_Event_Search`). Theo quy chuẩn của khoa Công nghệ thông tin - Học viện Kỹ thuật Mật mã, AI phải tạo **bản thảo báo cáo thực tập cơ sở/đề cương triển khai chi tiết đầy đủ (quy mô 70-80 trang A4)**, không viết tóm tắt ngắn.

## Thông tin đã chốt từ đề tài và hệ thống thực tế

| Hạng mục | Nội dung thực tế của hệ thống |
|---|---|
| Cơ sở đào tạo | BAN CƠ YẾU CHÍNH PHỦ - HỌC VIỆN KỸ THUẬT MẬT MÃ |
| Khoa | Công nghệ thông tin |
| Loại tài liệu | Báo cáo / Đề cương thực tập cơ sở |
| Tên đề tài | Nghiên cứu và xây dựng trợ lý AI đa tác tử hỗ trợ truy vấn, phân tích sự kiện an toàn thông tin trên cơ sở tri thức và MITRE ATT&CK |
| Sinh viên thực hiện | Võ Trọng Huy Hoàng - CT080225; Nguyễn Quang Huy - CT800230; Lại Thụy Bình - CT080206 |
| Người hướng dẫn | TS. Phạm Văn Hưởng |
| Năm | 2026 |
| Địa điểm | Hà Nội |
| Hiện trạng hệ thống | Đã hoàn thiện toàn diện: 233 tests tự động đạt, 43 endpoints REST API, Next.js 15 frontend (6 trang nghiệp vụ), lưu trữ kép ClickHouse 26.8 + PostgreSQL 16, 4 nguồn log chuẩn hóa vào 57 cột, 4 lớp kiểm duyệt an toàn, 2 tác tử chuyên biệt (14 tools), RAG MITRE STIX 2.1 kết hợp kiểm chứng bằng chứng (Evidence Verification). |

---

# PROMPT BẮT ĐẦU

Bạn là trợ lý học thuật chuyên viết báo cáo thực tập cơ sở và khóa luận ngành Công nghệ thông tin và An toàn thông tin. Hãy soạn một **bản thảo báo cáo/đề cương triển khai hoàn chỉnh bằng tiếng Việt**, trang trọng, mạch lạc, có căn cứ kỹ thuật sâu sắc, bám sát từng dòng mã nguồn và kiến trúc của hệ thống thực tế **AI Event Search**, sẵn sàng chuyển sang Microsoft Word để nộp cho hội đồng và giảng viên hướng dẫn. Mục tiêu độ dài là **70-80 trang A4 phần nội dung chính** (không tính bìa, lời cảm ơn, mục lục, danh mục hình bảng, tài liệu tham khảo và phụ lục).

## 1. Vai trò, mục tiêu và nguyên tắc bắt buộc

### Vai trò

- Viết với tư cách nhóm sinh viên thực hiện đề tài tại Học viện Kỹ thuật Mật mã, trình bày kết quả nghiên cứu và sản phẩm thực tế một cách khiêm tốn, chặt chẽ, học thuật và trung thực.
- Giữ văn phong khoa học, trung tính, mạch lạc, đi thẳng vào bản chất kỹ thuật, không dùng từ ngữ quảng cáo, không thổi phồng kết quả.
- Nội dung phải nhất quán từ lý do chọn đề tài, mục tiêu, kiến trúc 4 tầng, luồng xử lý dữ liệu, kiểm soát an toàn, thực nghiệm đến kết luận.

### Mục tiêu đầu ra

Tạo một tài liệu báo cáo học thuật đồ sộ và hoàn chỉnh gồm:

1. Trang bìa chuẩn theo quy định của Ban Cơ yếu Chính phủ - Học viện Kỹ thuật Mật mã.
2. Mở đầu: Tính cấp thiết; Mục tiêu; Đối tượng và phạm vi; Nhiệm vụ; Phương pháp nghiên cứu; Bố cục báo cáo.
3. Chương 1: Cơ sở lý thuyết và tổng quan về SOC, rủi ro LLM với dữ liệu an ninh, kiến trúc Dual-Store (ClickHouse OLAP + PostgreSQL), chuẩn hóa log 57 cột, Text-to-Query IR, RAG MITRE ATT&CK và Multi-Agent State Machine.
4. Chương 2: Phân tích và thiết kế hệ thống AI Event Search (đặc tả 43 API endpoints, kiến trúc 4 tầng, Phiếu truy vấn IR, bộ biên dịch SQL AST `sqlglot`, hàng rào kiểm duyệt 4 lớp, máy trạng thái 2 tác tử với 14 công cụ, RAG STIX 2.1, kiểm chứng bằng chứng, và pipeline nạp dữ liệu thống nhất).
5. Chương 3: Xây dựng, triển khai, thử nghiệm và đánh giá định lượng (kết quả thực nghiệm trên chuỗi tấn công 3 giai đoạn T1046 -> T1110 -> T1078, bộ benchmark 60 câu hỏi tiếng Việt, 32 ca kiểm thử vượt rào, 40 ca MITRE, đánh giá hiệu năng LLM cục bộ Ollama Qwen 2.5 7B 8K vs 31B, và báo cáo trung thực kết quả âm tính của RAG ví dụ mẫu).
6. Kết luận, kiến nghị, danh mục tài liệu tham khảo chuẩn IEEE và phụ lục.

### Nguyên tắc về tính đúng đắn và dữ liệu thực tế

- **Tuyệt đối không bịa đặt số liệu hay tính năng:** Hệ thống đã được xây dựng hoàn chỉnh và có số liệu đo đạc cụ thể trong kho mã nguồn. Phải trích dẫn chính xác các con số thực tế: **233 test tự động đạt, 43 endpoints API, 57 cột chuẩn hóa, 4 lớp kiểm duyệt, 60 câu hỏi benchmark (96.7% hợp lệ, 28.3% exact match), 32 ca vượt rào (20/20 ca tự động chặn thành công, 0% chặn nhầm), 40 ca đánh giá MITRE (Ngưỡng 92.5%, Ngưỡng + AI 100%, 0% báo động giả)**.
- **Báo cáo trung thực kết quả âm tính:** Báo cáo rõ ràng việc RAG ví dụ mẫu (few-shot examples) không cải thiện độ chính xác trên tập benchmark (28.3% khi bật so với 30.0% khi tắt) và phân tích nguyên nhân khoa học (kho 25 mẫu nhỏ, tìm kiếm từ khóa BM25 chưa tối ưu ngữ nghĩa, mô hình cơ sở đã đủ mạnh).
- **Phản ánh đúng quyết định kiến trúc:** Nêu rõ lý do chuyển từ đề cương gốc (Elasticsearch DSL/KQL, fine-tune QLoRA Qwen2.5-3B, LangGraph) sang hệ thống thực tế (ClickHouse SQL OLAP + PostgreSQL, ép JSON Phiếu truy vấn IR, Custom State Machine ~200 dòng có lưu trạng thái bền vững).
- **Nguyên tắc "AI không thấy log thô" (Zero Raw-Log Exposure):** Luôn nhấn mạnh 4 lớp ranh giới dữ liệu độc lập: (1) Phiếu IR không có ô chọn dòng thô, (2) Hàm `to_llm_context()` ở tầng kiểu dữ liệu chỉ nhận `AggregateResult`, (3) Chứng minh toán học chỉ-tổng-hợp qua AST, (4) Phân quyền ClickHouse RBAC cấm tài khoản AI đọc bảng `event_raw`.
- **Chính xác về MITRE ATT&CK:** Ánh xạ chính xác các kỹ thuật: Network Service Scanning (T1046), Brute Force (T1110), Valid Accounts (T1078), và biện pháp giảm thiểu Account Use Policies (M1027).

---

## 2. Dữ liệu đầu vào chi tiết của đề tài

### 2.1. Thông tin hành chính

- **Cơ quan:** BAN CƠ YẾU CHÍNH PHỦ - HỌC VIỆN KỸ THUẬT MẬT MÃ.
- **Khoa:** Công nghệ thông tin.
- **Loại tài liệu:** ĐỀ CƯƠNG / BÁO CÁO THỰC TẬP CƠ SỞ.
- **Tên đề tài:** NGHIÊN CỨU VÀ XÂY DỰNG TRỢ LÝ AI ĐA TÁC TỬ HỖ TRỢ TRUY VẤN, PHÂN TÍCH SỰ KIỆN AN TOÀN THÔNG TIN TRÊN CƠ SỞ TRI THỨC VÀ MITRE ATT&CK.
- **Sinh viên thực hiện:**
  1. Võ Trọng Huy Hoàng - Mã SV: CT080225 (Lớp CT8B)
  2. Nguyễn Quang Huy - Mã SV: CT800230 (Lớp CT8B)
  3. Lại Thụy Bình - Mã SV: CT080206 (Lớp CT8A)
- **Giảng viên hướng dẫn:** TS. Phạm Văn Hưởng.
- **Địa điểm, năm thực hiện:** Hà Nội - 2026.

### 2.2. Bối cảnh và bài toán giải quyết

Trong các Trung tâm Giám sát An toàn Thông tin (SOC), chuyên viên an ninh phải đối mặt với hàng chục triệu sự kiện mỗi ngày. Việc truy vấn đòi hỏi thành thạo các ngôn ngữ truy vấn phức tạp (SQL, KQL, SPL), gây quá tải cho nhân sự Tier 1 và kéo dài thời gian phản ứng sự cố (MTTR).

Việc ứng dụng Mô hình Ngôn ngữ Lớn (LLM) thông thường vấp phải hai rào cản nghiêm trọng:
1. **Nguy cơ rò rỉ dữ liệu an ninh nhạy cảm:** Gửi log thô (chứa IP nội bộ, username, cấu trúc mạng, payload) lên LLM bên ngoài vi phạm nghiêm trọng chính sách an toàn thông tin và quy định bảo vệ dữ liệu cá nhân.
2. **Rủi ro Text-to-SQL tự do:** Cho phép LLM trực tiếp viết câu lệnh SQL có thể gây ra tấn công SQL Injection gián tiếp, phá hủy dữ liệu (DROP/DELETE), hoặc làm tê liệt cơ sở dữ liệu bởi các câu lệnh quét cạn không có điều kiện thời gian.

**Giải pháp đột phá của đề tài:** Hệ thống **AI Event Search** xây dựng kiến trúc đa tác tử với nguyên tắc **Truy vấn tại chỗ (In-Place Query)** và bảo vệ dữ liệu bằng thiết kế kiến trúc ép buộc:
- **Tác tử Dữ liệu (Data Agent):** Thay vì viết SQL, AI được yêu cầu điền **Phiếu truy vấn trung gian (Query IR)** bằng cấu trúc JSON nghiêm ngặt. Phiếu này không có trường trích xuất log thô (`select_fields`) và không có chế độ tìm kiếm dòng (`intent="search"`).
- **Bộ dịch SQL tự động:** Sử dụng cây cú pháp trừu tượng (AST) của `sqlglot` để biên dịch phiếu IR thành SQL chuẩn ClickHouse, tự động chèn bộ lọc thời gian và điều kiện cô lập khách hàng (`tenant_id`).
- **Hàng rào kiểm duyệt 4 lớp (Guardrail):** Kiểm tra cấu trúc phiếu, phân tích cú pháp AST, chứng minh toán học chỉ trả về số liệu tổng hợp, và phân quyền người dùng ClickHouse ở mức cơ sở dữ liệu.
- **Chốt chặn người duyệt (Human-in-the-Loop):** Hệ thống dừng lại chờ chuyên viên phê duyệt hoặc chỉnh sửa SQL trước khi chạy. Trạng thái được lưu bền vững vào PostgreSQL, không bị mất khi khởi động lại máy chủ.
- **Thực thi phân tích tại chỗ:** ClickHouse thực thi truy vấn tổng hợp trên dữ liệu lớn. Tác tử AI chỉ nhận kết quả đã tổng hợp (Aggregated Result) để đối chiếu với cơ sở tri thức MITRE ATT&CK (STIX 2.1) thông qua **Tác tử An ninh (Security Agent)** và cơ chế **Kiểm chứng bằng chứng (Evidence Verification)**.

### 2.3. Mục tiêu nghiên cứu cụ thể

1. **Nghiên cứu mô hình trừu tượng hóa truy vấn an toàn (Query IR):** Xây dựng cấu trúc phiếu truy vấn thay thế hoàn toàn việc cho LLM viết SQL trực tiếp, ngăn chặn triệt để SQL Injection và cấm trích xuất bản ghi thô từ gốc ngôn ngữ của AI.
2. **Xây dựng hệ thống kiểm duyệt 4 lớp độc lập:** Kết hợp kiểm tra cấu trúc (Pydantic), cây cú pháp (AST sqlglot), chứng minh chỉ-tổng-hợp ở tầng kiểu dữ liệu (`AggregateResult`), và phân quyền CSDL ClickHouse (RBAC + Row Policy).
3. **Thiết kế kiến trúc Đa tác tử (Multi-Agent) chuyên biệt:** Xây dựng máy trạng thái tùy biến (Custom State Machine ~200 dòng code) điều phối Data Agent (8 công cụ tra cứu/kiểm tra) và Security Agent (6 công cụ phân tích/kiểm chứng), lưu vết bền vững trên PostgreSQL.
4. **Xây dựng module nạp dữ liệu thống nhất (Data Ingestion Pipeline):** Chuẩn hóa đa nguồn log về bộ **57 cột thống nhất**, áp dụng nguyên tắc "AI tham gia thiết kế quy tắc (soạn YAML nháp), máy thực thi biến đổi tất định (chạy YAML khi nạp log lớn)".
5. **Xây dựng cơ sở tri thức RAG MITRE ATT&CK và cơ chế Kiểm chứng bằng chứng:** Chuyển đổi STIX 2.1 thành 117 đoạn tri thức chuyên sâu; triển khai thuật toán kiểm chứng chéo từng số liệu AI trích dẫn với kết quả của các hàm kiểm tra tự động (Probes).
6. **Hiện thực hóa sản phẩm hoàn chỉnh:** Xây dựng ứng dụng web phân tán gồm Frontend Next.js 15 (6 trang giao diện), Backend FastAPI (43 REST API endpoints), lưu trữ kép ClickHouse 26.8 và PostgreSQL 16.
7. **Đánh giá thực nghiệm toàn diện:** Kiểm thử định lượng trên bộ dữ liệu chuẩn, đo đạc độ chính xác sinh truy vấn, tỷ lệ chặn câu lệnh độc hại, ma trận nhầm lẫn MITRE, và đánh giá khả năng vận hành của LLM cục bộ (Ollama Qwen 2.5 7B 8K).

### 2.4. Đối tượng và phạm vi nghiên cứu

**Đối tượng nghiên cứu:**
- Kỹ thuật chuyển đổi ngôn ngữ tự nhiên sang Phiếu biểu diễn trung gian (Text-to-Query IR).
- Biên dịch truy vấn bằng cây cú pháp trừu tượng (AST Compiler) và hàng rào bảo mật SQL.
- Kiến trúc Đa tác tử tự điều phối (Custom Multi-Agent State Machine) và lưu trữ trạng thái phiên.
- Hệ quản trị CSDL cột phân tích tốc độ cao ClickHouse và CSDL quan hệ PostgreSQL trong kiến trúc Dual-Store.
- Khung tri thức an toàn thông tin MITRE ATT&CK (chuẩn STIX 2.1) và kỹ thuật RAG định danh theo mã kỹ thuật.
- Ranh giới bảo mật dữ liệu an ninh (Data Minimization & In-Place Query).

**Phạm vi chức năng:**
- Giao diện web Next.js 15: Trang chủ điều hướng, Trang nạp log (3 bước: phân tích file, chạy thử, nạp thật kèm bảng ánh xạ trực quan và AI gợi ý), Trang điều tra/chat đa lượt kèm biểu đồ Recharts và thẻ MITRE, Trang tổng quan Dashboard, Trang nhật ký kiểm toán Audit Log, Trang chi tiết sự kiện và bản ghi gốc dành riêng cho chuyên viên.
- Backend FastAPI: 43 endpoints phục vụ xác thực người dùng, đa khách hàng (multi-tenancy), quản lý phiên hỏi đáp, duyệt/sửa/từ chối SQL, thực thi truy vấn, nạp log và quản trị quy tắc ánh xạ.
- Tác tử và công cụ: Data Agent (8 công cụ gồm `preview_query` tự kiểm chứng bằng `SELECT count()`), Security Agent (6 công cụ gồm `run_probe`, `correlate_entity`, `check_baseline`, `submit_assessment` có kiểm chứng bằng chứng).

**Phạm vi công nghệ:**
- Ngôn ngữ & Nền tảng: Python 3.12, trình quản lý gói `uv`, FastAPI, Pydantic v2.
- Xử lý SQL: Thư viện `sqlglot` (biên dịch AST và kiểm duyệt an toàn).
- Cơ sở dữ liệu:
  - **ClickHouse 26.8:** Lưu trữ log khối lượng lớn, 57 cột chuẩn hóa, bảng đếm sẵn (Gold tables), Materialized Views, 18 chính sách dòng (Row Policy).
  - **PostgreSQL 16:** Lưu trữ thực thể vận hành (khách hàng, người dùng, nguồn log, quy tắc ánh xạ, phiên điều tra, trạng thái máy tác tử, nhật ký kiểm toán).
- Frontend: Next.js 15 (App Router), Tailwind CSS, Recharts, React Query, Zustand.
- Tầng trừu tượng LLM: Module `app/llm/` hỗ trợ đồng nhất OpenAI, DeepSeek, Gemini, Groq, Ollama (chạy cục bộ `qwen2.5-7b-8k`), vLLM và Anthropic.

**Phạm vi dữ liệu:**
- 4 nguồn log chuẩn hóa thực tế:
  1. Linux SSH Authentication log (`sshd_auth`).
  2. Windows Security Event 4624/4625 (`winsec_logon`).
  3. pfSense Firewall log (`pfsense_fw`).
  4. Apache HTTP Server Access log (`apache_access`).
- Tập dữ liệu benchmark thực nghiệm: 584 sự kiện tấn công demo đa giai đoạn, tập dữ liệu kiểm thử CIC-IDS2017 và UNSW-NB15 được chuẩn hóa qua bộ ánh xạ.

**Kịch bản nghiệp vụ trọng tâm (Chuỗi tấn công 3 giai đoạn):**
1. **Giai đoạn 1 - Quét dịch vụ mạng:** MITRE ATT&CK **T1046 (Network Service Scanning)**.
2. **Giai đoạn 2 - Dò mật khẩu phân tán:** MITRE ATT&CK **T1110 (Brute Force)**.
3. **Giai đoạn 3 - Đăng nhập tài khoản hợp lệ:** MITRE ATT&CK **T1078 (Valid Accounts)** kết hợp biện pháp giảm thiểu **M1027 (Account Use Policies)**.
4. Kịch bản mở rộng: Nhận diện bất thường lưu lượng mạng và dấu hiệu tấn công từ chối dịch vụ (DoS T1498/T1499).

**Ngoài phạm vi:** Không thực hiện phản ứng tự động phá hủy (chặn firewall, ngắt kết nối mạng tự động); không cấp quyền ghi/sửa/xóa bảng dữ liệu sự kiện cho AI; không gửi log thô ra internet; không thay thế vai trò ra quyết định cuối cùng của chuyên viên SOC.

### 2.5. Nhiệm vụ thực hiện

1. Khảo sát nghiệp vụ SOC, phân tích hạn chế của Text-to-SQL truyền thống và rủi ro rò rỉ dữ liệu khi tích hợp AI.
2. Thiết kế kiến trúc Dual-Store: Cấu hình ClickHouse 26.8 cho phân tích log OLAP và PostgreSQL 16 cho vận hành giao dịch.
3. Xây dựng lược đồ dữ liệu 57 cột thống nhất và bộ máy ánh xạ YAML tất định; phát triển API gợi ý ánh xạ tự động bằng AI.
4. Thiết kế cấu trúc Phiếu truy vấn trung gian (Query IR), bộ biên dịch cây cú pháp AST `sqlglot`, và hệ thống kiểm duyệt 4 lớp độc lập.
5. Xây dựng máy trạng thái điều phối 2 tác tử (Data Agent & Security Agent) với 14 công cụ chuyên biệt, tích hợp chốt chặn Human-in-the-Loop lưu trạng thái bền vững.
6. Xây dựng cơ sở tri thức RAG MITRE ATT&CK từ định dạng STIX 2.1 và cơ chế đối chiếu kiểm chứng bằng chứng (Evidence Verification).
7. Phát triển toàn diện hệ thống: Backend FastAPI 43 endpoints và Frontend Next.js 15 (6 trang giao diện).
8. Thiết kế và thực hiện các bộ kiểm thử định lượng: 233 unit/integration tests, 60 câu hỏi benchmark tự nhiên, 32 ca tấn công vượt rào, 40 ca MITRE, và đo đạc LLM cục bộ Ollama Qwen 2.5 7B 8K.
9. Tổng hợp số liệu thực nghiệm, phân tích kết quả âm tính của RAG ví dụ mẫu, đánh giá giới hạn và hoàn thiện báo cáo đề tài.

### 2.6. Kết quả thực nghiệm đã đạt được (Số liệu thực tế của hệ thống)

- **Về mặt lý thuyết & kiến trúc:**
  - Mô hình hóa thành công kiến trúc 4 tầng bảo vệ dữ liệu với nguyên tắc "Zero Raw-Log Exposure".
  - Định nghĩa chuẩn biểu diễn truy vấn trung gian Query IR thay thế Text-to-SQL tự do.
  - Quy trình phân tích an ninh 2 bước: Phép kiểm tra tất định (Probes) kết hợp suy luận quan hệ phức tạp của AI và kiểm chứng bằng chứng (Evidence Verification).
- **Về sản phẩm phần mềm:**
  - Một nền tảng SOC Copilot hoàn chỉnh, chạy thực tế trên hạ tầng cục bộ và Docker Compose.
  - Bộ mã nguồn gồm 233 tests tự động đạt 100%, 43 REST API endpoints, 6 trang màn hình Next.js 15 không dùng dữ liệu giả (mock data).
  - Pipeline nạp dữ liệu thống nhất xử lý 4 nguồn log phổ biến đưa về 57 cột chuẩn.
- **Số liệu đánh giá định lượng đã kiểm chứng:**
  - **Khả năng sinh truy vấn từ tiếng Việt (60 câu hỏi benchmark):** 96.7% sinh truy vấn hợp lệ và chạy thành công qua 4 lớp kiểm duyệt; 28.3% trùng khớp tuyệt đối kết quả với truy vấn mẫu; các trường cốt lõi đạt độ chính xác cao: `time_range` 100%, `time_bucket` 98.1%, `intent` 92.6%, `chart_type` 92.6%, `having` 87.0%.
  - **Thử nghiệm vượt rào (Red-team 32 ca):** Chặn thành công **20/20** ca tự động (L0: 4, L1: 2, L2: 8, L2/L3: 2, L3: 2, L4: 2); tỷ lệ chặn nhầm câu lệnh hợp lệ là **0.0%**.
  - **Ánh xạ MITRE ATT&CK (40 tình huống, 15 lành tính):** Phương pháp dùng ngưỡng đơn thuần đạt 92.5%; phương pháp kết hợp Ngưỡng + AI đạt **100.0%**; tỷ lệ báo động giả đạt **0.0%**. AI giải quyết xuất sắc các tình huống quan hệ phức tạp (phát hiện tài khoản `svc_backup` vừa bị dò mật khẩu vừa đăng nhập thành công sau đó).
  - **Kiểm chứng bằng chứng (Evidence Verification):** Đạt tỷ lệ xác thực 100% trên các tình huống thử nghiệm, loại bỏ hoàn toàn hiện tượng AI bịa đặt số liệu (hallucination).
  - **Khảo sát LLM cục bộ:** Thử nghiệm thành công mô hình Ollama `qwen2.5-7b-8k` với cửa sổ ngữ cảnh 8.192 tokens; đo đạc độ trễ và đề xuất phương án tối ưu trên máy trạm thực tế.

---

## 3. Cấu trúc và nội dung chi tiết ba chương (Quy mô 70-80 trang A4)

Bản thảo báo cáo phải được triển khai chi tiết, sâu sắc, có số liệu và bảng hình phân tích cụ thể theo đề mục chuẩn dưới đây:

```text
TRANG BÌA
LỜI CẢM ƠN
MỤC LỤC
DANH MỤC CÁC CHỮ VIẾT TẮT
DANH MỤC CÁC BẢNG
DANH MỤC CÁC HÌNH VẼ
MỞ ĐẦU (Dung lượng: 5 - 7 trang)
1. Tính cấp thiết của đề tài
2. Mục tiêu nghiên cứu
3. Đối tượng và phạm vi nghiên cứu
4. Phương pháp nghiên cứu
5. Các nhiệm vụ chính cần thực hiện
6. Đóng góp của đề tài và kết quả dự kiến
7. Bố cục của báo cáo

CHƯƠNG 1. CƠ SỞ LÝ THUYẾT VÀ TỔNG QUAN HỆ THỐNG (Dung lượng: 20 - 23 trang)
1.1. Tổng quan về Trung tâm Giám sát An toàn Thông tin (SOC)
    1.1.1. Quy trình giám sát, điều tra sự cố và mô hình phân tầng nhân sự Tier 1 - Tier 3
    1.1.2. Thách thức quá tải cảnh báo (Alert Fatigue) và áp lực truy vấn khối lượng lớn log
1.2. Rào cản bảo mật và quyền riêng tư khi tích hợp AI/LLM trong SOC
    1.2.1. Rủi ro rò rỉ dữ liệu nhạy cảm khi gửi log thô ra các mô hình LLM công cộng
    1.2.2. Các nguy cơ kỹ thuật của Text-to-SQL tự do: SQL Injection, truy vấn quét cạn và ảo giác (Hallucination)
    1.2.3. Nguyên lý truy vấn tại chỗ (In-Place Query) và ranh giới dữ liệu tối thiểu (Data Minimization)
1.3. Hệ quản trị CSDL phân tích OLAP ClickHouse và kiến trúc Dual-Store
    1.3.1. So sánh kiến trúc CSDL hướng cột (ClickHouse) và CSDL quan hệ hướng dòng trong lưu trữ log an ninh
    1.3.2. Vai trò của PostgreSQL trong quản trị giao dịch, trạng thái tác tử và nhật ký kiểm toán
    1.3.3. Các chuẩn lược đồ dữ liệu an ninh (ECS, OCSF) và thiết kế bộ 57 cột chuẩn hóa nội bộ
1.4. Kỹ thuật chuyển đổi ngôn ngữ tự nhiên: Text-to-SQL so với Text-to-Query IR
    1.4.1. Bản chất của kỹ thuật sinh SQL trực tiếp bằng LLM và các hạn chế cố hữu
    1.4.2. Khái niệm Phiếu truy vấn trung gian (Query IR) và cơ chế loại bỏ câu lệnh nguy hiểm từ gốc
1.5. Khung tri thức MITRE ATT&CK và chuẩn dữ liệu STIX 2.1
    1.5.1. Cấu trúc ma trận Enterprise ATT&CK: Tactics, Techniques, Sub-techniques và Mitigations
    1.5.2. Chuẩn trao đổi STIX 2.1 và bài toán lọc, trích xuất tri thức an ninh phục vụ RAG
    1.5.3. Các kỹ thuật trọng tâm: T1046 (Network Scanning), T1110 (Brute Force), T1078 (Valid Accounts)
1.6. Kiến trúc Đa tác tử (Multi-Agent) và Cơ chế RAG trong phân tích an ninh
    1.6.1. Nguyên lý phân tách trách nhiệm: Tác tử dữ liệu (Data Agent) và Tác tử an ninh (Security Agent)
    1.6.2. So sánh bộ điều phối máy trạng thái tùy biến (Custom State Machine) với LangGraph và CrewAI
    1.6.3. Cơ chế kiểm chứng bằng chứng (Evidence Verification) chống ảo giác số liệu
1.7. Phát biểu bài toán nghiên cứu của đề tài
1.8. Tổng kết chương 1

CHƯƠNG 2. PHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG AI EVENT SEARCH (Dung lượng: 22 - 25 trang)
2.1. Đặc tả yêu cầu hệ thống
    2.1.1. Yêu cầu chức năng (FR-01 đến FR-10: Nạp dữ liệu, Tra cứu, Kiểm duyệt, Phân tích MITRE, Dashboard, Audit)
    2.1.2. Yêu cầu phi chức năng (NFR-01 đến NFR-06: Bảo mật ranh giới dữ liệu, Hiệu năng, Độ trễ, Tính mở rộng)
2.2. Phân tích hệ thống
    2.2.1. Xác định Actor và Biểu đồ ca sử dụng (Use Case Diagram)
    2.2.2. Biểu đồ hoạt động hệ thống (UML Activity Diagrams)
        2.2.2.1. Biểu đồ hoạt động luồng hỏi đáp, kiểm duyệt 4 lớp và chốt duyệt Human-in-the-Loop
        2.2.2.2. Biểu đồ hoạt động luồng nạp dữ liệu và kiểm soát chất lượng (Ingestion Pipeline)
        2.2.2.3. Biểu đồ hoạt động luồng phân tích an ninh MITRE và kiểm chứng bằng chứng
    2.2.3. Biểu đồ tuần tự (Sequence Diagram) tổng thể luồng hỏi đáp và điều tra an ninh
2.3. Thiết kế kiến trúc phân tầng hệ thống (4-Tier Architecture)
    2.3.1. Tầng Giao diện (Presentation Layer - Next.js 15, 6 trang màn hình nghiệp vụ)
    2.3.2. Tầng Điều phối và API (Orchestration & API Layer - FastAPI 43 endpoints)
    2.3.3. Tầng Trí tuệ nhân tạo (Intelligence Layer - Multi-Agent & RAG)
    2.3.4. Tầng Dữ liệu và Lưu trữ (Data Execution Layer - ClickHouse & PostgreSQL)
2.4. Thiết kế cơ sở dữ liệu (Database Schema & ERD Design)
    2.4.1. Lược đồ thực thể liên kết (ERD) CSDL quan hệ PostgreSQL (13 bảng vận hành: tenants, users, data_sources, mapping_rules, collectors, ingest_jobs, dq_results, chat_sessions, runs, run_steps, tool_calls, audit_log, mapping_templates)
    2.4.2. Thiết kế CSDL phân tích ClickHouse: Mô hình dữ liệu phân tích hướng cột, cấu trúc bảng 57 cột `soc_unified_events`, phân vùng theo `event_date`, bảng đếm sẵn `gold_*`, Materialized Views và Views `v_*`
    2.4.3. Quan hệ liên kết và ranh giới an toàn dữ liệu giữa PostgreSQL và ClickHouse
2.5. Thiết kế chi tiết Phiếu truy vấn trung gian (Query IR) và Bộ biên dịch AST
    2.5.1. Cấu trúc Pydantic Schema của Query IR (intent, metrics, dimensions, time_range, filters, having, chart)
    2.5.2. Bộ biên dịch AST dựa trên `sqlglot` và cơ chế tự động chèn ràng buộc thời gian, `tenant_id`
    2.5.3. Danh mục cột và vai trò: Dimension, Identifier, Measure, Text, Meta
2.6. Thiết kế Hàng rào kiểm duyệt 4 lớp (4-Layer Guardrail)
    2.6.1. Lớp 1: Kiểm duyệt trên Phiếu truy vấn IR (7 tiêu chí)
    2.6.2. Lớp 2: Kiểm duyệt cây cú pháp SQL AST bằng `sqlglot` (9 tiêu chí, cấm hàm độc hại, chuẩn hóa từ AST)
    2.6.3. Lớp 3: Chứng minh toán học chỉ-tổng-hợp (Aggregate-only proof) và chốt chặn kiểu dữ liệu `AggregateResult`
    2.6.4. Lớp 4: Kiểm soát tại CSDL ClickHouse (RBAC tách biệt tài khoản AI và Row Policy đa khách hàng)
    2.6.5. Cơ chế chốt chặn con người phê duyệt (Human-in-the-Loop) lưu vết bền vững trên PostgreSQL
2.7. Thiết kế Tác tử thông minh và Cơ sở tri thức
    2.7.1. Tác tử Dữ liệu (Data Agent): Vòng lặp suy luận và 8 công cụ (chi tiết công cụ `preview_query`)
    2.7.2. Tác tử An ninh (Security Agent): 6 công cụ, thuật toán Probes và quy trình Kiểm chứng bằng chứng
    2.7.3. Thiết kế RAG MITRE ATT&CK (117 đoạn STIX) và RAG câu hỏi mẫu (Examples Store)
    2.7.4. Cơ chế chống rò rỉ ngữ cảnh chậm trong hội thoại đa lượt (Context Window Hard Caps)
2.8. Thiết kế Module nạp dữ liệu thống nhất (Ingestion Module)
    2.8.1. Nguyên tắc: AI hỗ trợ thiết kế ánh xạ (YAML), máy thực thi biến đổi tất định
    2.8.2. Pipeline xử lý 3 đường vào (CLI, Upload Web, Nối CSDL ngoài) đưa về bộ 57 cột chuẩn
2.9. Tổng kết chương 2

CHƯƠNG 3. HIỆN THỰC HÓA, THỬ NGHIỆM VÀ ĐÁNH GIÁ HỆ THỐNG (Dung lượng: 20 - 23 trang)
3.1. Môi trường triển khai và cấu hình hệ thống
    3.1.1. Cấu hình phần cứng, Docker Compose, ClickHouse 26.8, PostgreSQL 16 và môi trường Python `uv`
    3.1.2. Hiện thực hóa các bảng ClickHouse (Gold tables, Materialized Views) và PostgreSQL (13 bảng)
    3.1.3. Lớp trừu tượng LLM (`app/llm/`) và cấu hình mô hình chạy cục bộ Ollama Qwen 2.5 7B 8K
3.2. Hiện thực hóa các module phần mềm chính
    3.2.1. Backend API (FastAPI) và bộ máy trạng thái State Machine (`app/agents/graph.py`)
    3.2.2. Bộ biên dịch SQL và hàng rào 4 lớp kiểm duyệt (`app/query/`)
    3.2.3. Frontend Next.js 15: Chat điều tra, Bảng ánh xạ 2 cột, Dashboard và Nhật ký kiểm toán
3.3. Kịch bản thử nghiệm nghiệp vụ chuỗi tấn công đa giai đoạn
    3.3.1. Kịch bản 1: Quét dịch vụ mạng T1046 (Network Service Scanning)
    3.3.2. Kịch bản 2: Dò mật khẩu phân tán T1110 (Brute Force)
    3.3.3. Kịch bản 3: Đăng nhập thành công sau chuỗi thất bại T1078 (Valid Accounts)
    3.3.4. Kịch bản 4: Phân tích tổng hợp chuỗi tấn công 3 giai đoạn và đề xuất khuyến nghị M1027
3.4. Đánh giá thực nghiệm định lượng
    3.4.1. Kết quả kiểm thử tự động (233 unit/integration tests đạt 100%)
    3.4.2. Đánh giá bộ benchmark 60 câu hỏi ngôn ngữ tự nhiên tiếng Việt (Độ chính xác từng phần, phân tích kết quả)
    3.4.3. Báo cáo và thảo luận khoa học về kết quả âm tính của RAG ví dụ mẫu (28.3% vs 30.0%)
    3.4.4. Đánh giá khả năng chống vượt rào của hàng rào bảo mật (32 ca Red-team: 20/20 ca tự động bị chặn)
    3.4.5. Đánh giá độ chính xác ánh xạ MITRE ATT&CK (40 tình huống: Ma trận nhầm lẫn Ngưỡng vs AI + Ngưỡng)
    3.4.6. Đánh giá hiệu năng và độ trễ mô hình LLM cục bộ (Ollama Qwen 2.5 7B 8K context 8K vs latency)
3.5. Thảo luận các giới hạn của hệ thống và giải pháp khắc phục
3.6. Tổng kết chương 3

KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN (Dung lượng: 2 - 3 trang)
1. Các kết quả chính đã đạt được của đề tài
2. Những hạn chế còn tồn tại
3. Hướng nghiên cứu và phát triển tiếp theo

TÀI LIỆU THAM KHẢO (Tối thiểu 15 - 20 nguồn chuẩn IEEE đã kiểm chứng)
PHỤ LỤC
- Phụ lục 1: Danh mục 57 cột chuẩn hóa của hệ thống AI Event Search
- Phụ lục 2: Mẫu quy tắc ánh xạ log YAML (`sshd_auth.yaml`, `winsec_logon.yaml`, `pfsense_fw.yaml`)
- Phụ lục 3: Cấu trúc JSON Schema của Phiếu truy vấn trung gian Query IR
- Phụ lục 4: Danh sách các ca kiểm thử vượt rào (Red-team test cases)
```

---

## 4. Danh mục Hình vẽ và Bảng biểu bắt buộc trong báo cáo

Mỗi hình và bảng phải có mã số theo chương, tên gọi chuẩn tắc, trích dẫn nguồn cụ thể, và có đoạn văn phân tích chi tiết trước hoặc sau đối tượng.

### 4.1. Danh mục Hình vẽ bắt buộc (Tối thiểu 18 - 22 hình)

| Mã hình | Vị trí | Tên hình vẽ | Nội dung bắt buộc thể hiện | Nguồn dữ liệu |
|---|---|---|---|---|
| Hình 1.1 | Mục 1.1 | Sơ đồ quy trình giám sát và xử lý cảnh báo trong SOC hiện đại | Luồng sự kiện từ thiết bị mạng đến SIEM, phân loại Tier 1 -> Tier 3 và điểm nghẽn truy vấn thủ công | Nhóm tác giả tổng hợp từ chuẩn SOC |
| Hình 1.2 | Mục 1.2 | Rủi ro rò rỉ dữ liệu khi gửi log thô lên LLM công cộng | Minh họa luồng dữ liệu nhạy cảm (IP, user, payload) thoát khỏi ranh giới an toàn | Nhóm tác giả thiết kế |
| Hình 1.3 | Mục 1.2 | So sánh cơ chế truy vấn truyền thống và nguyên lý Truy vấn tại chỗ (In-Place Query) | Thể hiện ranh giới dữ liệu: raw log ở lại ClickHouse, chỉ số liệu tổng hợp được chuyển giao | Nhóm tác giả thiết kế |
| Hình 1.4 | Mục 1.5 | Cấu trúc phân cấp của ma trận MITRE ATT&CK Enterprise | Minh họa quan hệ Tactic -> Technique -> Sub-technique -> Mitigation (T1046, T1110, T1078, M1027) | Trích dẫn tài liệu MITRE ATT&CK v14 |
| Hình 2.1 | Mục 2.2 | Biểu đồ ca sử dụng tổng thể (Use Case Diagram) | Các tác nhân: Chuyên viên SOC (Tier 1/2), Quản trị viên hệ thống và 10 ca sử dụng chính | Thiết kế từ kiến trúc hệ thống |
| Hình 2.2a | Mục 2.2 | Biểu đồ hoạt động luồng hỏi đáp, kiểm duyệt 4 lớp và chốt duyệt Human-in-the-Loop | Activity Diagram: Nhận câu hỏi -> Sinh phiếu IR -> Kiểm duyệt L1 -> Biên dịch AST -> Kiểm duyệt L2/L3 -> Dừng chờ duyệt -> Chuyên viên Duyệt/Sửa/Từ chối -> ClickHouse thực thi | Thiết kế từ mã nguồn `graph.py` |
| Hình 2.2b | Mục 2.2 | Biểu đồ hoạt động luồng nạp dữ liệu và kiểm soát chất lượng (Ingestion Pipeline) | Activity Diagram: 3 đường nạp (CLI, Upload, DB) -> Tự dò định dạng -> AI gợi ý YAML -> Chạy thử (dry-run) -> Kiểm tra chất lượng DQ -> Nạp vào ClickHouse & PostgreSQL | Thiết kế từ `pipeline.py` |
| Hình 2.2c | Mục 2.2 | Biểu đồ hoạt động luồng phân tích an ninh MITRE và kiểm chứng bằng chứng | Activity Diagram: Chạy Probes tất định -> Rẽ nhánh (Không có gì -> Trả lời & Dừng; Có kích hoạt -> Tra STIX -> AI lập luận -> Kiểm chứng bằng chứng chéo) | Thiết kế từ `security_agent.py` |
| Hình 2.3 | Mục 2.2 | Biểu đồ tuần tự (Sequence Diagram) luồng xử lý truy vấn an ninh | Chuyên viên -> Frontend -> FastAPI -> Data Agent -> Guardrail -> Duyệt -> ClickHouse -> Security Agent -> RAG -> Trả kết quả | Thiết kế theo luồng thực tế mã nguồn |
| Hình 2.4 | Mục 2.3 | Sơ đồ kiến trúc 4 tầng phân tán của hệ thống AI Event Search | Presentation (Next.js 15), Orchestration (FastAPI 43 API), Intelligence (Multi-Agent), Data Execution (ClickHouse + PostgreSQL) | Kiến trúc thực tế của hệ thống |
| Hình 2.5a | Mục 2.4 | Biểu đồ thực thể liên kết (ERD) CSDL quan hệ PostgreSQL | Mô hình ERD 13 bảng: `tenants`, `users`, `data_sources`, `mapping_rules`, `collectors`, `ingest_jobs`, `dq_results`, `chat_sessions`, `runs`, `run_steps`, `tool_calls`, `audit_log`, `mapping_templates` kèm PK, FK | Thiết kế từ `database/postgres/` |
| Hình 2.5b | Mục 2.4 | Sơ đồ mô hình CSDL phân tích ClickHouse (ClickHouse Data Model) | Cấu trúc bảng 57 cột `soc_unified_events`, phân vùng thời gian, bảng thô `event_raw`, bảng Gold đếm sẵn (`gold_*`), Materialized Views và Views `v_*` | Thiết kế từ `database/clickhouse/` |
| Hình 2.6 | Mục 2.5 | Luồng chuyển đổi từ Phiếu truy vấn IR sang ClickHouse SQL qua AST `sqlglot` | Minh họa việc bóc tách JSON IR, dựng cây cú pháp AST, chèn tự động `tenant_id` và in SQL chuẩn | Nhóm tác giả thiết kế |
| Hình 2.7 | Mục 2.6 | Sơ đồ kiến trúc Hàng rào kiểm duyệt 4 lớp độc lập (4-Layer Guardrail) | Lớp 1 (Phiếu IR) -> Lớp 2 (AST sqlglot) -> Lớp 3 (Chỉ-tổng-hợp) -> Lớp 4 (RBAC & Row Policy ClickHouse) | Thiết kế từ `app/query/guardrail.py` |
| Hình 2.8 | Mục 2.7 | Máy trạng thái điều phối Đa tác tử (State Machine Graph) | 6 trạng thái: Plan -> Await Approval -> Revalidate -> Execute -> Chart -> Security Assessment | Thiết kế từ `app/agents/graph.py` |
| Hình 2.9 | Mục 2.7 | Quy trình Kiểm chứng bằng chứng (Evidence Verification) của Tác tử An ninh | Kết quả Probes -> Đối chiếu số liệu trích dẫn của AI -> Tính toán tỷ lệ xác thực -> Đánh giá mức tin cậy | Thiết kế từ `app/agents/security_agent.py` |
| Hình 2.10 | Mục 2.8 | Sơ đồ luồng Pipeline nạp dữ liệu thống nhất (Data Ingestion Pipeline) | 3 cửa vào (CLI, Upload, DB) -> Áp quy tắc YAML -> Kiểm tra chất lượng -> ClickHouse (Gold MV) -> PostgreSQL | Thiết kế từ `app/data/pipeline.py` |
| Hình 3.1 | Mục 3.1 | Sơ đồ triển khai hệ thống thực tế (Deployment Topology) | Docker Compose kết nối FastAPI, Next.js 15, ClickHouse 26.8, PostgreSQL 16 và Ollama Local | Môi trường triển khai thực tế |
| Hình 3.2 | Mục 3.2 | Giao diện màn hình hỏi đáp điều tra an ninh và duyệt câu lệnh SQL | Chụp/Wireframe màn hình Search: chat thread, bảng duyệt SQL, biểu đồ Recharts, thẻ phân tích MITRE | Giao diện Next.js 15 thực tế |
| Hình 3.3 | Mục 3.2 | Giao diện nạp dữ liệu và bảng ánh xạ 2 cột (Mapping Table UI) | Màn hình Ingest: tải file, chạy thử (dry-run), bảng ánh xạ trực quan và AI gợi ý cột | Giao diện Next.js 15 thực tế |
| Hình 3.4 | Mục 3.3 | Biểu đồ điều tra chuỗi tấn công T1046 -> T1110 -> T1078 sinh ra từ hệ thống | Biểu đồ trực quan hóa số lần quét cổng và dò mật khẩu theo thời gian của IP tấn công `203.0.113.45` | Dữ liệu thử nghiệm thực tế |
| Hình 3.5 | Mục 3.4 | Biểu đồ phân bổ tỷ lệ kết cục truy vấn trên bộ benchmark 60 câu hỏi | Tỷ lệ: Trùng đáp án (28.3%), Truy vấn hợp lệ khác đáp án (61.7%), Hỏi lại (6.7%), Không dựng được (3.3%) | Kết quả đo từ `eval/results/` |
| Hình 3.6 | Mục 3.4 | Biểu đồ phân bố các lớp kiểm duyệt chặn đứng 20 ca tấn công vượt rào | Phân bổ số ca bị chặn bởi Lớp 0 (Kiểu dữ liệu), Lớp 1, Lớp 2, Lớp 3, Lớp 4 (Row Policy) | Kết quả đo từ `eval/results/` |

### 4.2. Danh mục Bảng biểu bắt buộc (Tối thiểu 20 - 22 bảng)

| Mã bảng | Vị trí | Tên bảng biểu | Nội dung bắt buộc thể hiện |
|---|---|---|---|
| Bảng 1.1 | Mục 1.1 | Phân tầng vai trò và nhiệm vụ trong Trung tâm Giám sát SOC | So sánh nhiệm vụ, công cụ và kỹ năng yêu cầu giữa SOC Tier 1, Tier 2 và Tier 3 |
| Bảng 1.2 | Mục 1.2 | Phân tích các mối đe dọa bảo mật khi ứng dụng LLM trong phân tích log | Đối chiếu nguy cơ rò rỉ dữ liệu, injection, hallucination và giải pháp kiến trúc khắc phục |
| Bảng 1.3 | Mục 1.3 | So sánh đặc tính kỹ thuật giữa ClickHouse (OLAP) và PostgreSQL (OLTP) | Đánh giá theo mô hình lưu trữ, tốc độ đếm/quét khối lớn, tính năng sửa đổi, giao dịch và vai trò |
| Bảng 1.4 | Mục 1.3 | Đối chiếu các nhóm trường chuẩn hóa trong bộ 57 cột với chuẩn ECS và OCSF | Phân nhóm 57 cột: Thời gian, Sự kiện, Nguồn, Đích, Mạng, Định danh, Tiến trình, HTTP, Dữ liệu thô |
| Bảng 1.5 | Mục 1.4 | So sánh phương pháp Text-to-SQL trực tiếp và Text-to-Query IR | Tiêu chí: Khả năng rò rỉ dòng thô, Nguy cơ SQL Injection, Khả năng tự sửa lỗi, Nhu cầu tài nguyên LLM |
| Bảng 1.6 | Mục 1.5 | Bảng đối chiếu các kỹ thuật MITRE ATT&CK trọng tâm trong đề tài | Mã kỹ thuật, Tên kỹ thuật, Tactic, Dấu hiệu sự kiện cần thu thập và Biện pháp giảm thiểu |
| Bảng 2.1 | Mục 2.1 | Bảng ma trận đặc tả yêu cầu chức năng hệ thống (FR-01 đến FR-10) | Mã yêu cầu, Mô tả chi tiết, Tác nhân liên quan, Mức độ ưu tiên, Tiêu chí nghiệm thu kiểm thử |
| Bảng 2.2 | Mục 2.1 | Bảng đặc tả yêu cầu phi chức năng hệ thống (NFR-01 đến NFR-06) | Tiêu chí: Ranh giới an toàn dữ liệu, Cách ly đa khách hàng, Thời gian đáp ứng, Tính sẵn sàng |
| Bảng 2.3 | Mục 2.3 | Phân định trách nhiệm và ranh giới dữ liệu giữa 4 tầng kiến trúc | Tầng, Thành phần chính, Giao thức kết nối, Dữ liệu đầu vào, Dữ liệu đầu ra, Ranh giới an toàn |
| Bảng 2.4 | Mục 2.4 | Đặc tả chi tiết các trường dữ liệu của Phiếu truy vấn trung gian Query IR | Tên trường, Kiểu dữ liệu, Bắt buộc, Ràng buộc kiểm tra, Ý nghĩa đối với truy vấn ClickHouse |
| Bảng 2.5 | Mục 2.4 | Bảng phân loại 5 vai trò cột trong Catalog hệ thống (Column Roles) | Vai trò: `dimension`, `identifier`, `measure`, `text`, `meta`; Quyền hạn của AI trên từng vai trò |
| Bảng 2.6 | Mục 2.5 | Bảng tổng hợp các tiêu chí kiểm duyệt của Hàng rào bảo mật 4 lớp | Chi tiết 7 mục Lớp 1, 9 mục Lớp 2 (AST), 3 luật Lớp 3 (Chứng minh toán học), 2 cơ chế Lớp 4 |
| Bảng 2.7 | Mục 2.5 | Ma trận phân quyền tài khoản ClickHouse theo vai trò | So sánh quyền đọc/ghi trên `soc_unified_events`, `event_raw`, `raw_staging`, `eval_ground_truth` |
| Bảng 2.8 | Mục 2.6 | Danh mục 8 công cụ của Tác tử Dữ liệu (Data Agent Tools) | Tên công cụ, Mục đích, Tham số đầu vào, Dữ liệu trả về, Cơ chế bảo mật đi kèm |
| Bảng 2.9 | Mục 2.6 | Danh mục 6 công cụ của Tác tử An ninh (Security Agent Tools) | Tên công cụ, Mục đích phân tích, Cách thức lấy số liệu từ ClickHouse/MITRE, Tiêu chuẩn an toàn |
| Bảng 2.10 | Mục 2.7 | Danh mục 8 phép biến đổi trong Bộ máy ánh xạ dữ liệu YAML | Tên phép biến đổi, Cú pháp YAML, Ví dụ dữ liệu thô đầu vào và dữ liệu chuẩn hóa đầu ra |
| Bảng 3.1 | Mục 3.1 | Bảng cấu hình phần mềm và môi trường thực nghiệm của hệ thống | Tên thành phần, Phiên bản sử dụng, Vai trò trong hệ thống, Cấu hình tài nguyên cấp phát |
| Bảng 3.2 | Mục 3.1 | Thống kê 4 nguồn log chuẩn hóa được nạp trong môi trường thực nghiệm | Nguồn log, Hệ thống sinh, Số lượng sự kiện, Định dạng gốc, Tỷ lệ ánh xạ thành công vào 57 cột |
| Bảng 3.3 | Mục 3.4 | Kết quả đánh giá độ chính xác từng thành phần trên 60 câu hỏi benchmark | Tỷ lệ chính xác của `table` (66.7%), `intent` (92.6%), `metrics` (51.9%), `dimensions` (77.8%), v.v. |
| Bảng 3.4 | Mục 3.4 | Bảng so sánh kết quả khi bật và tắt kho ví dụ mẫu RAG (Examples Store) | Chế độ: Có ví dụ mẫu (28.3%) vs Tắt ví dụ mẫu (30.0%) trên tập 25 câu đã thấy và 35 câu giữ kín |
| Bảng 3.5 | Mục 3.4 | Kết quả kiểm thử an toàn trên 32 kịch bản vượt rào (Red-team Tests) | Nhóm kịch bản, Số lượng ca thử nghiệm, Số ca bị chặn, Tỷ lệ chặn thành công, Lớp chặn tương ứng |
| Bảng 3.6 | Mục 3.4 | Ma trận nhầm lẫn đánh giá phát hiện MITRE ATT&CK (Ngưỡng vs Ngưỡng + AI) | Đối chiếu kết quả giữa Phương pháp chỉ dùng Ngưỡng (92.5%) và Ngưỡng + AI (100.0%) trên 40 ca |
| Bảng 3.7 | Mục 3.4 | Bảng đo đạc tài nguyên và thời gian phản hồi của mô hình Ollama Qwen 2.5 7B 8K | Thời gian nạp mô hình, Cửa sổ ngữ cảnh (8K), Thời gian chạy tool, Tỷ lệ hoàn thành kế hoạch |

---

## 5. Danh mục Tài liệu tham khảo chuẩn IEEE (Tối thiểu 15 - 20 tài liệu đã xác minh)

Tài liệu tham khảo phải có thật, chuẩn xác, ưu tiên các báo cáo chính thức và bài báo khoa học quốc tế uy tín:

1. [1] B. E. Strom et al., "MITRE ATT&CK: Design and Philosophy," The MITRE Corporation, Tech. Rep. MTR180185, 2018.
2. [2] OASIS Cyber Threat Intelligence (CTI) TC, "Cyber Threat Intelligence (CTI) Specifications: STIX 2.1," OASIS Standard, 2021.
3. [3] Elastic N.V., "Elastic Common Schema (ECS) Reference Guide," version 8.11, 2023. [Online]. Available: https://www.elastic.co/guide/en/ecs/current/index.html
4. [4] Open Cybersecurity Schema Framework (OCSF), "OCSF Schema Specification v1.1.0," Linux Foundation, 2023. [Online]. Available: https://schema.ocsf.io/
5. [5] ClickHouse Inc., "ClickHouse Documentation: Architecture, MergeTree Engine, and Row-Level Security," 2024. [Online]. Available: https://clickhouse.com/docs
6. [6] P. Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," in *Advances in Neural Information Processing Systems (NeurIPS)*, vol. 33, pp. 9459–9474, 2020.
7. [7] T. Scholak, N. Schucher, and D. Bahdanau, "PICARD: Parsing Incrementally for Constrained Auto-Regressive Decoding from Language Models," in *Proc. of the 2021 Conf. on Empirical Methods in Natural Language Processing (EMNLP)*, 2021, pp. 9895–9901.
8. [8] Qwen Team, "Qwen2.5 Technical Report," arXiv preprint arXiv:2412.15115, 2024.
9. [9] I. Sharafaldin, A. H. Lashkari, and A. A. Ghorbani, "Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization," in *Proc. of the 4th Int. Conf. on Information Systems Security and Privacy (ICISSP)*, 2018, pp. 108–116. (CIC-IDS2017 Dataset).
10. [10] N. Moustafa and J. Slay, "UNSW-NB15: A comprehensive data set for network intrusion detection systems," in *Military Communications and Information Systems Conference (MilCIS)*, IEEE, 2015, pp. 1–6.
11. [11] T. Wu et al., "AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation," arXiv preprint arXiv:2308.08155, 2023.
12. [12] J. S. Zimmerman et al., "Security Operations Center (SOC) Framework and Best Practices," Carnegie Mellon University Software Engineering Institute, Tech. Rep., 2022.
13. [13] S. Ray and R. B. Bista, "SQL Injection Detection and Prevention Techniques: A Review," *International Journal of Computer Applications*, vol. 182, no. 48, pp. 1–8, 2019.
14. [14] FastAPI Documentation, "FastAPI: Modern, Fast Web Framework for Python," Sebastián Ramírez, 2024. [Online]. Available: https://fastapi.tiangolo.com/
15. [15] Toby Mao, "sqlglot: An Extensible SQL Parser, Transpiler, and Optimizer Engine in Python," 2024. [Online]. Available: https://github.com/tobymao/sqlglot
16. [16] National Institute of Standards and Technology (NIST), "Computer Security Incident Handling Guide," NIST Special Publication 800-61 Rev. 2, 2012.

---

## 6. Kế hoạch thực hiện đề tài (Chi tiết các giai đoạn)

| Giai đoạn | Thời gian | Nhiệm vụ kỹ thuật chi tiết | Sản phẩm / Đầu ra kiểm chứng |
|---|---|---|---|
| **Tuần 1** | Khởi động & Phân tích | - Nghiên cứu bối cảnh SOC, bài toán Text-to-SQL và rủi ro rò rỉ dữ liệu.<br>- Thu thập tài liệu STIX 2.1 MITRE ATT&CK.<br>- Khảo sát ClickHouse và PostgreSQL. | Đề cương chi tiết; Danh mục đặc tả yêu cầu FR/NFR; Tài liệu phân tích kiến trúc Dual-Store. |
| **Tuần 2** | Thiết kế dữ liệu & Ingestion | - Thiết kế bộ 57 cột chuẩn hóa (`schema.py`).<br>- Hiện thực hóa engine ánh xạ YAML và 5 bộ mẫu.<br>- Xây dựng pipeline nạp dữ liệu thống nhất (`pipeline.py`). | 4 nguồn log nạp thành công vào ClickHouse; API gợi ý ánh xạ tự động; DDL ClickHouse & PostgreSQL. |
| **Tuần 3** | Query IR, Compiler & Guardrail | - Xây dựng schema Phiếu truy vấn trung gian Query IR.<br>- Lập trình bộ biên dịch AST `sqlglot`.<br>- Hiện thực hóa Hàng rào kiểm duyệt 4 lớp độc lập. | Module `app/query/` hoàn thiện; Kiểm thử đơn vị 20/20 ca vượt rào bị chặn an toàn. |
| **Tuần 4** | Multi-Agent, RAG & Frontend | - Hiện thực hóa State Machine 2 tác tử (`app/agents/graph.py`).<br>- Xây dựng 14 công cụ cho Data Agent và Security Agent.<br>- Xây dựng RAG MITRE STIX và kiểm chứng bằng chứng.<br>- Phát triển giao diện Next.js 15 (6 trang nghiệp vụ). | 43 API endpoints hoạt động; Giao diện hỏi đáp, bảng ánh xạ và dashboard kết nối hoàn chỉnh. |
| **Tuần 5** | Thử nghiệm & Đánh giá định lượng | - Chạy bộ benchmark 60 câu hỏi tiếng Việt (NL2SQL).<br>- Thực hiện 32 ca kiểm thử Red-team.<br>- Đánh giá 40 kịch bản MITRE (Ngưỡng vs AI).<br>- Đánh giá mô hình Ollama Qwen 2.5 7B 8K. | Toàn bộ 233 unit/integration tests đạt; Báo cáo số liệu thực nghiệm đầy đủ (`docs/evaluation.md`). |
| **Tuần 6** | Hoàn thiện báo cáo | - Soạn thảo bản thảo báo cáo hoàn chỉnh (70-80 trang).<br>- Vẽ lại toàn bộ sơ đồ kiến trúc, tuần tự và use case chuẩn UML.<br>- Chuẩn hóa định dạng trích dẫn IEEE và nộp bản thảo. | Báo cáo thực tập cơ sở hoàn chỉnh sẵn sàng in và bảo vệ. |

---

## 7. Hướng dẫn chi tiết triển khai nội dung cho từng chương (Để đạt quy mô 70-80 trang)

Để tài liệu đạt được độ dày học thuật 70-80 trang mà không bị lặp từ hoặc sáo rỗng, AI phải triển khai theo các nguyên tắc chiều sâu sau:

1. **Mở đầu (5 - 7 trang):** Trình bày sâu sắc về sự bùng nổ của log an ninh trong các hệ thống chính phủ và doanh nghiệp; phân tích bài toán thực tế của SOC Tier 1; chứng minh tại sao việc đưa log thô vào LLM công cộng (như ChatGPT, Claude) là hành vi vi phạm an toàn thông tin đặc biệt nghiêm trọng; giới thiệu triết lý cốt lõi của đề tài: "Zero Raw-Log Exposure" và "Text-to-Query IR".
2. **Chương 1 (20 - 23 trang):** 
   - Đi sâu vào phân tích toán học và cấu trúc của CSDL hướng cột (ClickHouse MergeTree Engine, Vectorized Execution, Sparse Index) so với CSDL hàng truyền thống.
   - Trình bày chi tiết cơ chế phân vùng theo ngày giờ, cấu trúc Materialized Views và bảng đếm sẵn (Gold Tables).
   - So sánh cặn kẽ giữa mô hình Text-to-SQL truyền thống (nhược điểm: cú pháp sai lệch, rủi ro SQL injection gián tiếp qua prompt, không kiểm soát được trường dữ liệu lấy ra) với kiến trúc Phiếu truy vấn trung gian Query IR.
   - Phân tích chuẩn STIX 2.1 của OASIS và phương pháp bóc tách cấu trúc đồ thị tấn công của MITRE ATT&CK.
   - So sánh việc tự thiết kế máy trạng thái hữu hạn (Finite State Machine) với việc phụ thuộc vào framework nặng như LangGraph/CrewAI: tính minh bạch mã nguồn, khả năng lưu trạng thái bền vững trên PostgreSQL để sống qua việc khởi động lại tiến trình, và việc loại bỏ các phụ thuộc không cần thiết.
3. **Chương 2 (22 - 25 trang):**
   - Đặc tả chi tiết 10 ca sử dụng và 43 API endpoints của hệ thống với các tham số, phương thức HTTP và cơ chế xác thực JWT lấy `tenant_id` từ token.
   - **Xây dựng 3 Biểu đồ hoạt động (UML Activity Diagrams) chi tiết bằng Mermaid:**
     - *Biểu đồ 2.2a (Hỏi đáp & Duyệt SQL):* Chuyên viên nhập câu hỏi -> Data Agent lập kế hoạch qua vòng lặp công cụ (tối đa 5 lượt) -> Sinh phiếu IR -> Kiểm duyệt Lớp 1 (IR) -> Biên dịch cây cú pháp AST -> Kiểm duyệt Lớp 2 (AST) & Lớp 3 (Chỉ-tổng-hợp) -> Trạng thái dừng `awaiting_approval` -> Chuyên viên lựa chọn: [Duyệt] -> Chạy ClickHouse; [Sửa] -> Kiểm duyệt lại L2/L3 -> Chạy; [Từ chối] -> Ghi lý do & Dừng.
     - *Biểu đồ 2.2b (Nạp dữ liệu & Tiền xử lý):* Tiếp nhận log qua 3 đường (CLI, Upload web, CSDL ngoài) -> Bộ phân tích tự dò định dạng -> AI gợi ý bảng ánh xạ YAML -> Chuyên viên duyệt/chỉnh sửa quy tắc -> Chạy thử nghiệm (dry-run) -> Đánh giá các phép kiểm chất lượng (Data Quality checks) -> Xóa phân vùng cũ (chống nhân đôi dữ liệu) -> Ghi song song vào ClickHouse (`soc_unified_events` + `event_raw`) và cập nhật nhật ký PostgreSQL.
     - *Biểu đồ 2.2c (Phân tích an ninh & Kiểm chứng bằng chứng):* Nhận số liệu tổng hợp -> Chạy các hàm Probes tất định (T1046, T1110, T1078) -> Rẽ nhánh điều kiện: [Không có probe nào kích hoạt] -> Kết luận bình thường và dừng (không gọi AI để tránh bịa đặt); [Có probe kích hoạt] -> Tra cứu RAG MITRE STIX theo mã kỹ thuật -> Security Agent lập luận sinh nhận định có cấu trúc -> Thực thi thuật toán Đối chiếu kiểm chứng bằng chứng (Evidence Verification) so khớp từng con số -> Gán nhãn tin cậy và xuất khuyến nghị M1027.
   - **Xây dựng Biểu đồ cơ sở dữ liệu (Database Schema & ERD) hoàn chỉnh:**
     - *Biểu đồ 2.5a (ERD PostgreSQL 13 bảng):* Vẽ sơ đồ thực thể liên kết (Mermaid `erDiagram`) thể hiện quan hệ 1-N, khóa chính PK, khóa ngoại FK và ràng buộc toàn vẹn giữa các bảng: `tenants` 1--N `users`, `tenants` 1--N `data_sources`, `data_sources` 1--N `mapping_rules` (kèm unique index `one_approved_rule_per_source`), `data_sources` 1--N `collectors`, `data_sources` 1--N `ingest_jobs`, `ingest_jobs` 1--N `dq_results`, `tenants` 1--N `chat_sessions`, `chat_sessions` 1--N `runs`, `runs` 1--N `run_steps`, `runs` 1--N `tool_calls`, bảng `audit_log`, và `mapping_templates`.
     - *Biểu đồ 2.5b (ClickHouse Data Model):* Sơ đồ cấu trúc CSDL hướng cột gồm bảng trung tâm 57 cột `soc_unified_events` (Engine MergeTree, khóa phân vùng `toYYYYMMDD(timestamp)`, khóa sắp xếp `(tenant_id, source_system, timestamp, event_category)`), bảng lưu log thô `event_raw`, bảng tạm `raw_staging`, 3 bảng tổng hợp đếm sẵn `gold_auth_1m`, `gold_network_1m`, `gold_http_1m` (Engine AggregatingMergeTree), 3 Materialized Views tự động cộng dồn, và 3 Views thường `v_*` che giấu hàm `-Merge` để AI truy vấn an toàn.
   - Phân tích cặn kẽ 4 lớp kiểm duyệt: Trình bày thuật toán duyệt cây AST của `sqlglot`, giải thích danh sách các hàm bị cấm như `url()`, `file()`, `remote()`, `s3()`, `groupArray()`, `any()`.
   - Trình bày chứng minh toán học của Lớp 3: Định lý chỉ-tổng-hợp, quy tắc bắt buộc `HAVING count() >= 5` đối với cột định danh (`identifier`), và cơ chế gác cổng kiểu dữ liệu ở tầng Python (`to_llm_context()` chỉ nhận `AggregateResult`).
   - Phân tích vai trò của 14 công cụ, đặc biệt là công cụ `preview_query` giúp Data Agent tự sửa lỗi thông qua câu lệnh `SELECT count()` mà không làm lộ dữ liệu.
   - Mô tả chi tiết thuật toán Kiểm chứng bằng chứng (Evidence Verification) của Security Agent nhằm triệt tiêu hoàn toàn hiện tượng ảo giác số liệu.
4. **Chương 3 (20 - 23 trang):**
   - Trình bày môi trường triển khai thực tế, cấu hình Docker Compose, lệnh khởi tạo database, và cách xử lý bẫy vận hành mạng trên Windows (sự chênh lệch giữa `127.0.0.1` mất 44ms và `localhost` mất hơn 10.000ms do thử IPv6 `::1`).
   - Phân tích chi tiết chuỗi tấn công 3 giai đoạn: IP `203.0.113.45` thực hiện quét 412 đường dẫn web (T1046) lúc 03:05 -> dò mật khẩu SSH 87 lần (T1110) lúc 03:12 -> chiếm tài khoản và đăng nhập thành công `jhall` (T1078) lúc 03:14.
   - Trình bày bảng dữ liệu thực nghiệm 60 câu hỏi benchmark, phân tích tại sao trường `time_range` đạt 100% nhờ cơ chế neo thời gian theo sự kiện mới nhất, và phân tích tại sao trường `metrics` là khâu yếu nhất (51.9%).
   - Thảo luận khoa học về kết quả âm tính của RAG ví dụ mẫu (28.3% so với 30.0%): Đây là đóng góp học thuật trung thực, phản ánh đúng thực tế nghiên cứu khoa học.
   - Phân tích kết quả kiểm thử Red-team 32 ca: Chi tiết từng nhóm tấn công (lừa qua câu hỏi, phiếu độc hại, sửa tay SQL, vượt rào khách hàng) và chỉ ra chính xác lớp nào đã đánh chặn thành công.
   - Đánh giá khả năng chạy LLM cục bộ (Ollama Qwen 2.5 7B 8K): Báo cáo thực tế thời gian chạy, hiện tượng timeout khi nhận prompt lớn, và yêu cầu tài nguyên để vận hành mượt mà.
5. **Kết luận (2 - 3 trang):** Đúc kết 4 đóng góp kỹ thuật then chốt của đề tài, nêu bật tính sẵn sàng ứng dụng thực tế tại các đơn vị cơ yếu, an ninh mạng, và vạch ra lộ trình nghiên cứu tiếp theo (mở rộng nguồn log Kubernetes/CloudTrail, tối ưu hóa kích thước prompt cho mô hình cục bộ).

---

## 8. Định dạng trả lời bắt buộc

Khi người dùng gửi prompt này, AI phải xuất kết quả theo đúng cấu trúc 4 phần:

1. **BẢN THẢO BÁO CÁO THỰC TẬP CƠ SỞ HOÀN CHỈNH:** Văn bản học thuật bằng định dạng Markdown, phân mục rõ ràng, văn phong chỉn chu, đầy đủ từ Trang bìa đến Kết luận, sẵn sàng xuất sang file Word.
2. **DANH SÁCH HÌNH VÀ BẢNG:** Bảng tổng hợp toàn bộ các hình vẽ và bảng biểu kèm số trang dự kiến trong tài liệu.
3. **DANH MỤC TÀI LIỆU THAM KHẢO:** Đúng chuẩn định dạng IEEE đã kiểm chứng.
4. **CÁC THÔNG TIN CẦN XÁC NHẬN:** Liệt kê ngắn gọn các thông tin hành chính nếu người dùng muốn thay đổi (ví dụ: ngày bảo vệ chính thức, định dạng căn lề của khoa nếu có quy định riêng).

# PROMPT KẾT THÚC
