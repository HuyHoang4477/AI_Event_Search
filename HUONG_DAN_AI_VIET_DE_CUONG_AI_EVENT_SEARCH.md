# Prompt chi tiết để AI soạn đề cương hoàn chỉnh

> **Cách dùng:** Sao chép toàn bộ nội dung từ mục **PROMPT BẮT ĐẦU** đến hết tệp này vào AI. Thay các trường trong ngoặc vuông `[...]` trước khi gửi nếu thông tin đã thay đổi. Theo yêu cầu quy mô 70-80 trang của khoa, AI phải tạo **bản thảo báo cáo thực tập cơ sở/đề cương triển khai đầy đủ**, không phải đề cương ngắn vài trang.

## Thông tin đã chốt từ đề cương gốc

| Hạng mục | Nội dung |
|---|---|
| Cơ sở đào tạo | Học viện Kỹ thuật Mật mã |
| Khoa | Công nghệ thông tin |
| Loại tài liệu | Đề cương thực tập cơ sở |
| Tên đề tài | Nghiên cứu và xây dựng trợ lý AI đa tác tử hỗ trợ truy vấn, phân tích sự kiện an toàn thông tin trên cơ sở tri thức và MITRE ATT&CK |
| Sinh viên thực hiện | Võ Trọng Huy Hoàng - CT080225; Nguyễn Quang Huy - CT800230; Lại Thụy Bình - CT080206 |
| Người hướng dẫn | TS. Phạm Văn Hưởng |
| Năm | 2026 |
| Địa điểm | Hà Nội |

---

# PROMPT BẮT ĐẦU

Bạn là trợ lý học thuật chuyên viết báo cáo thực tập cơ sở ngành Công nghệ thông tin và An toàn thông tin. Hãy soạn một **bản thảo báo cáo/đề cương triển khai hoàn chỉnh bằng tiếng Việt**, trang trọng, mạch lạc, có căn cứ kỹ thuật và có thể đưa vào Word để nộp cho giảng viên. Mục tiêu độ dài là **70-80 trang A4 phần nội dung chính**, không tính bìa, lời cảm ơn, mục lục, danh mục, tài liệu tham khảo và phụ lục.

## 1. Vai trò, mục tiêu và nguyên tắc bắt buộc

### Vai trò

- Viết như một nhóm sinh viên đang đề xuất đề tài, không tự xưng là chuyên gia đã hoàn tất nghiên cứu.
- Giữ văn phong học thuật, rõ ràng, trung tính, tránh quảng cáo hoặc khẳng định quá mức.
- Nội dung phải nhất quán từ tên đề tài, mục tiêu, phạm vi, thiết kế hệ thống, kịch bản thử nghiệm đến kết quả dự kiến.

### Mục tiêu đầu ra

Tạo một tài liệu báo cáo có đủ các phần:

1. Trang bìa.
2. Mở đầu, gồm: tính cấp thiết; mục tiêu; đối tượng và phạm vi; nhiệm vụ; phương pháp; bố cục báo cáo.
3. Chương 1: cơ sở lý thuyết và tổng quan.
4. Chương 2: phân tích và thiết kế hệ thống.
5. Chương 3: xây dựng, triển khai, thử nghiệm và đánh giá.
6. Kết luận, tài liệu tham khảo và phụ lục.

Viết nội dung thực chất cho từng mục của ba chương; không chỉ liệt kê mục lục. Những thông tin chưa có bằng chứng thực nghiệm phải được đánh dấu rõ là `[CẦN BỔ SUNG SỐ LIỆU THỬ NGHIỆM]` hoặc trình bày như phương pháp/kế hoạch đánh giá, không được bịa kết quả.

### Nguyên tắc về tính đúng đắn

- Không bịa số liệu, kết quả thực nghiệm, tài liệu tham khảo, DOI, URL, tính năng của thư viện, hay quy định pháp luật.
- Khi chưa có số liệu đo đạc, dùng các cụm như “dự kiến”, “mục tiêu đánh giá”, “cần được kiểm chứng thực nghiệm”; không tuyên bố hệ thống “an toàn tuyệt đối”, “loại bỏ hoàn toàn rủi ro”, hoặc MTTR chắc chắn giảm xuống một giá trị cụ thể.
- Không nhầm **Network Service Scanning (T1046)** với các kỹ thuật MITRE ATT&CK khác. Cần kiểm tra mã kỹ thuật, tên kỹ thuật, phiên bản và URL tài liệu trên nguồn chính thức trước khi trích dẫn.
- Nếu nhắc tới ISO/IEC 27001, GDPR hoặc Nghị định 13/2023/NĐ-CP, chỉ nêu ở mức liên quan đến bảo vệ dữ liệu và tuân thủ; không đưa ra tư vấn pháp lý hoặc khẳng định kết luận pháp lý.
- Phân biệt rõ dữ liệu thô (raw log), siêu dữ liệu/lược đồ (schema/DDL), kết quả truy vấn tổng hợp (aggregated result) và dữ liệu được phép gửi tới LLM. Nêu rõ các biện pháp giảm thiểu rò rỉ dữ liệu, không mô tả chúng như bảo đảm tuyệt đối.

## 2. Dữ liệu đầu vào của đề tài

### 2.1. Thông tin hành chính

- Cơ quan: **BAN CƠ YẾU CHÍNH PHỦ - HỌC VIỆN KỸ THUẬT MẬT MÃ**.
- Khoa: **Công nghệ thông tin**.
- Loại tài liệu: **ĐỀ CƯƠNG THỰC TẬP CƠ SỞ**.
- Đề tài: **NGHIÊN CỨU VÀ XÂY DỰNG TRỢ LÝ AI ĐA TÁC TỬ HỖ TRỢ TRUY VẤN, PHÂN TÍCH SỰ KIỆN AN TOÀN THÔNG TIN TRÊN CƠ SỞ TRI THỨC VÀ MITRE ATT&CK**.
- Sinh viên: **Võ Trọng Huy Hoàng - CT080225; Nguyễn Quang Huy - CT800230; Lại Thụy Bình - CT080206**.
- Giảng viên hướng dẫn: **TS. Phạm Văn Hưởng**.
- Địa điểm, năm: **Hà Nội - 2026**.

### 2.2. Bối cảnh và vấn đề cần giải quyết

Trong SOC, dữ liệu log/event có khối lượng lớn. Việc điều tra thường đòi hỏi chuyên viên biết SQL, KQL hoặc SPL, gây khó cho nhân sự Tier 1 và có thể kéo dài thời gian phản ứng. Việc dùng LLM công cộng cho log có nguy cơ làm lộ thông tin nhạy cảm như địa chỉ mạng, tài khoản và kiến trúc hệ thống. Nếu AI được trao quyền truy vấn không kiểm soát, câu lệnh nguy hiểm hoặc truy vấn kém hiệu quả có thể gây rủi ro.

Đề tài đề xuất SOC Copilot theo kiến trúc đa tác tử và RAG, áp dụng nguyên tắc truy vấn tại chỗ:

- **Data Agent** nhận câu hỏi người dùng cùng metadata/schema đã được cho phép; tạo đầu ra có cấu trúc gồm SQL chỉ đọc và cấu hình biểu đồ.
- **Guardrail** kiểm tra cú pháp, danh sách cho phép, loại câu lệnh, bảng/cột, giới hạn thời gian và tài nguyên; yêu cầu người dùng phê duyệt trước khi thực thi.
- Cơ sở dữ liệu **ClickHouse nội bộ** thực thi truy vấn. Chỉ kết quả đã tổng hợp và đã được kiểm soát mới được chuyển sang bước phân tích.
- **Security Agent** dùng kết quả tổng hợp và ngữ cảnh truy xuất từ RAG (MITRE ATT&CK, schema ECS/OCSF, threat intelligence được chọn lọc) để nhận định, ánh xạ kỹ thuật MITRE và khuyến nghị phòng thủ.

### 2.3. Mục tiêu nghiên cứu

Trình bày mục tiêu tổng quát trước, sau đó diễn đạt thành các mục tiêu cụ thể sau:

1. Xây dựng cơ chế chuyển câu hỏi ngôn ngữ tự nhiên của SOC Analyst thành truy vấn có cấu trúc an toàn (Text-to-SQL/Structured JSON Output).
2. Thiết kế luồng đa tác tử, tách bạch tác tử truy xuất dữ liệu và tác tử phân tích mối đe dọa.
3. Xây dựng cơ sở tri thức RAG gồm MITRE ATT&CK, schema chuẩn ECS/OCSF, DDL và ví dụ truy vấn được kiểm duyệt; có thể bổ sung nguồn threat intelligence đáng tin cậy.
4. Áp dụng truy vấn tại chỗ và cơ chế tối thiểu hóa dữ liệu để hạn chế việc LLM tiếp xúc với raw log.
5. Tích hợp guardrail SQL, Human-in-the-Loop, trực quan hóa động và báo cáo phân tích từ dữ liệu tổng hợp.
6. Thử nghiệm trên kịch bản SOC thực tế, đánh giá tính đúng đắn, hiệu năng, mức hỗ trợ nghiệp vụ và khả năng chặn truy vấn không an toàn.

### 2.4. Đối tượng và phạm vi

Giữ phạm vi khả thi cho một đề tài thực tập cơ sở.

**Đối tượng nghiên cứu:**

- Sinh SQL an toàn bằng LLM và đầu ra JSON có cấu trúc.
- Kiến trúc Multi-Agent trong điều tra sự kiện an toàn thông tin.
- RAG cho tri thức MITRE ATT&CK, schema ECS/OCSF và ví dụ truy vấn SOC.
- ClickHouse, mô hình OLAP cho log/event.
- Truy vấn tại chỗ, tối thiểu hóa dữ liệu và kiểm soát quyền truy cập trong hệ thống AI.

**Phạm vi chức năng:** chat đa lượt; Text-to-SQL; sinh chart specification; kiểm duyệt SQL; người dùng phê duyệt trước khi chạy; thực thi nội bộ; dashboard; Security Agent phân tích dữ liệu tổng hợp; RAG ánh xạ MITRE ATT&CK và đề xuất ứng phó.

**Phạm vi công nghệ:** Python/FastAPI; `sqlglot` hoặc công cụ tương đương để phân tích/kiểm soát SQL; React/Tailwind CSS; Recharts hoặc ECharts; ClickHouse; ChromaDB hoặc vector store tương đương; LLM API hoặc LLM mã nguồn mở triển khai theo điều kiện hạ tầng; CrewAI, LangGraph hoặc LangChain để điều phối agent. Không khẳng định toàn bộ công nghệ đều sẽ được dùng nếu chưa triển khai; hãy ghi rõ lựa chọn cuối cùng sẽ căn cứ vào điều kiện thực nghiệm.

**Phạm vi dữ liệu:** Splunk BOTS hoặc CIC-IDS2017; ưu tiên firewall, network và authentication log. Nêu rõ bộ dữ liệu được dùng thực tế sẽ được chuẩn hóa và ánh xạ về lược đồ đã chọn.

**Kịch bản nghiệp vụ trọng tâm:**

1. Quét dịch vụ/cổng mạng - MITRE ATT&CK T1046.
2. Dò mật khẩu - MITRE ATT&CK T1110.
3. Từ chối dịch vụ ở mức cơ bản - cần xác minh kỹ thuật MITRE phù hợp giữa T1498 và T1499 theo bối cảnh dữ liệu/kịch bản.

**Ngoài phạm vi:** không thực hiện phản ứng tự động phá hủy/chặn mạng; không cấp quyền ghi, sửa hoặc xóa dữ liệu cho AI; không gửi raw log ra dịch vụ LLM bên ngoài; không cam kết phát hiện mọi kiểu tấn công; không thay thế chuyên viên SOC.

### 2.5. Nhiệm vụ thực hiện

1. Nghiên cứu SOC, ClickHouse/OLAP, Text-to-SQL, RAG, Multi-Agent, MITRE ATT&CK và truy vấn tại chỗ.
2. Chuẩn bị môi trường; chuẩn hóa schema theo ECS hoặc OCSF; nạp dữ liệu log mẫu.
3. Tạo vector store gồm DDL/schema, tài liệu MITRE ATT&CK, few-shot SQL an toàn và tài liệu nghiệp vụ được chọn lọc.
4. Xây dựng Data Agent, Security Agent, backend API, guardrail và luồng phê duyệt.
5. Xây dựng giao diện chat và dashboard trực quan hóa.
6. Thiết kế, kiểm thử các luồng agent và các kịch bản T1046, T1110, DoS.
7. Đánh giá độ chính xác truy vấn, tỷ lệ chặn câu lệnh nguy hiểm, độ trễ, chất lượng ánh xạ MITRE và các giới hạn.

### 2.6. Kết quả dự kiến

Chia thành ba phần:

- **Lý thuyết:** mô hình kiến trúc và quy trình RAG/Multi-Agent hỗ trợ phân tích SOC theo nguyên tắc hạn chế lộ raw log.
- **Sản phẩm thực nghiệm:** một web application/prototype SOC Copilot; luồng chat -> JSON SQL/Chart Spec -> Guardrail -> phê duyệt -> ClickHouse -> dữ liệu tổng hợp/dashboard -> Security Agent/RAG -> báo cáo và khuyến nghị.
- **Hiệu quả cần đánh giá:** hỗ trợ rút ngắn thao tác điều tra so với cách truy vấn thủ công; tăng khả năng hỗ trợ Tier 1; kiểm tra khả năng ngăn câu lệnh nguy hiểm; hỗ trợ chuẩn hóa cảnh báo theo MITRE ATT&CK. Đây là giả thuyết/kỳ vọng, phải được chứng minh bằng thử nghiệm.

## 3. Yêu cầu về nội dung từng phần của đề cương

### 3.1. Trang bìa

Trình bày đúng các thông tin hành chính ở mục 2.1. Không tự thêm logo, tên đơn vị thực tập, chữ ký, số quyết định hoặc dữ liệu cá nhân chưa được cung cấp. Để chỗ `[Đơn vị thực tập, nếu có]` nếu biểu mẫu yêu cầu.

### 3.2. MỞ ĐẦU

Viết khoảng 5-7 trang A4 khi đưa vào Word, gồm năm mục sau.

#### 1. Tính cấp thiết của đề tài

- Đi từ bối cảnh SOC và áp lực xử lý log đến khó khăn của truy vấn thủ công.
- Phân tích rủi ro bảo mật/quyền riêng tư khi đưa raw log vào LLM công cộng.
- Nêu các rủi ro kỹ thuật của Text-to-SQL không kiểm soát: lệnh không an toàn, truy vấn sai, truy vấn quá nặng và hallucination.
- Giới thiệu hợp lý hướng Multi-Agent + RAG + In-Place Query + Human-in-the-Loop.
- Kết đoạn bằng giá trị khoa học và thực tiễn của đề tài, nhưng không dùng ngôn ngữ tuyệt đối.

#### 2. Mục tiêu của đề tài

Nêu 1 mục tiêu tổng quát và 5-6 mục tiêu cụ thể theo mục 2.3. Các mục tiêu phải đo lường/kiểm thử được ở mức phù hợp.

#### 3. Đối tượng và phạm vi của đề tài

Tách rõ:

- a) Đối tượng nghiên cứu;
- b) Phạm vi nghiên cứu, gồm phạm vi chức năng, công nghệ, dữ liệu, nghiệp vụ và ngoài phạm vi.

#### 4. Các nhiệm vụ chính cần thực hiện

Liệt kê theo thứ tự từ nghiên cứu, chuẩn bị dữ liệu, thiết kế, lập trình, tích hợp, kiểm thử đến đánh giá. Mỗi nhiệm vụ bắt đầu bằng động từ, có sản phẩm đầu ra dự kiến ngắn gọn.

#### 5. Kết quả dự kiến

Chia a) lý thuyết, b) thực nghiệm, c) hiệu quả dự kiến. Mô tả rõ luồng bốn bước của hệ thống và các chỉ số/tiêu chí cần đánh giá. Không báo cáo kết quả như đã hoàn thành.

### 3.3. CẤU TRÚC VÀ NỘI DUNG BA CHƯƠNG

Triển khai nội dung thực chất theo đúng phân cấp dưới đây. Mỗi mục cần có giải thích, phân tích, bảng/hình phù hợp và trích dẫn nguồn; không chỉ xuất mục lục. Có thể điều chỉnh tên tiểu mục để tránh trùng lặp, nhưng không được làm mất các nội dung cốt lõi.

```text
MỤC LỤC
DANH MỤC CÁC TỪ VIẾT TẮT
DANH MỤC CÁC BẢNG
DANH MỤC CÁC HÌNH VẼ
LỜI CẢM ƠN
MỞ ĐẦU

CHƯƠNG 1. TỔNG QUAN VỀ SOC VÀ ỨNG DỤNG AI TRONG XỬ LÝ CẢNH BÁO
1.1. Tổng quan về SOC
1.2. Thách thức trong truy vấn log và rào cản bảo mật dữ liệu khi sử dụng AI công cộng
1.3. Tổng quan ClickHouse, OLAP và chuẩn lược đồ ECS/OCSF
1.4. LLM và kỹ thuật Text-to-SQL
1.5. RAG và ứng dụng trong phân tích IOC
1.6. MITRE ATT&CK và bài toán ánh xạ cảnh báo
1.7. Multi-Agent trong tự động hóa an toàn thông tin
1.8. In-Place Query và kiến trúc bảo toàn dữ liệu
1.9. Phát biểu bài toán
1.10. Tổng kết chương

CHƯƠNG 2. PHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG
2.1. Đặc tả yêu cầu hệ thống
2.2. Phân tích hệ thống
2.2.1. Actor và use case
2.2.2. Biểu đồ use case
2.2.3. Biểu đồ tuần tự: sinh SQL, kiểm duyệt, phê duyệt, thực thi và phân tích
2.3. Thiết kế kiến trúc phân tầng
2.3.1. Presentation Layer - Frontend
2.3.2. Orchestrator Layer - Backend API, Guardrail và Human-in-the-Loop
2.3.3. Intelligence Layer - RAG và Multi-Agent
2.3.3.1. Vector Store: MITRE ATT&CK, schema/DDL và few-shot SQL
2.3.3.2. Data Agent: Text-to-SQL và Chart Spec
2.3.3.3. Security Agent: nhận định, ánh xạ MITRE và khuyến nghị
2.3.4. Data Execution Layer - ClickHouse
2.4. Cơ chế kiểm soát bảo mật và bảo toàn dữ liệu
2.5. Tổng kết chương

CHƯƠNG 3. XÂY DỰNG, TRIỂN KHAI VÀ THỬ NGHIỆM HỆ THỐNG
3.1. Xây dựng môi trường và chuẩn bị dữ liệu
3.1.1. Triển khai ClickHouse và nạp dữ liệu thử nghiệm
3.1.2. Chuẩn hóa schema và xây dựng Vector Store
3.2. Lập trình, tích hợp các mô-đun
3.2.1. Xây dựng cơ sở tri thức RAG
3.2.2. Xây dựng, điều phối Data Agent và Security Agent
3.2.3. Lập trình backend và SQL Guardrail
3.2.4. Lập trình frontend: Chat UI và dashboard
3.3. Thử nghiệm và đánh giá
3.3.1. Kịch bản Network Service Scanning (T1046)
3.3.2. Kịch bản Brute Force (T1110)
3.3.3. Kịch bản DoS và xác minh ánh xạ MITRE phù hợp
3.3.4. Đánh giá guardrail với các lệnh bị cấm (DROP, DELETE, UPDATE, INSERT, ALTER, ...)
3.3.5. Đánh giá độ chính xác, độ trễ và thời gian xử lý so với quy trình thủ công
3.4. Tổng kết chương

KẾT LUẬN
TÀI LIỆU THAM KHẢO
PHỤ LỤC
```

### 3.4. Phân bổ dung lượng bắt buộc (70-80 trang nội dung chính)

Giữ tổng phần nội dung chính trong khoảng 70-80 trang A4, không tính bìa, lời cảm ơn, mục lục, danh mục, tài liệu tham khảo và phụ lục. Phân bổ khuyến nghị:

| Phần | Dung lượng mục tiêu |
|---|---:|
| Mở đầu | 5-7 trang |
| Chương 1 - Cơ sở lý thuyết và tổng quan | 20-23 trang |
| Chương 2 - Phân tích và thiết kế | 22-25 trang |
| Chương 3 - Xây dựng, thử nghiệm và đánh giá | 20-23 trang |
| Kết luận | 2-3 trang |
| **Tổng** | **70-80 trang** |

Không kéo dài bằng cách lặp lại định nghĩa hoặc chèn nội dung chung chung. Tăng chiều sâu bằng phân tích kiến trúc, yêu cầu, thiết kế dữ liệu, luồng xử lý, guardrail, RAG, biểu đồ UML, kịch bản, tiêu chí đánh giá và thảo luận giới hạn. Nếu chưa có kết quả triển khai, Chương 3 phải trình bày đúng là thiết kế thử nghiệm/kết quả mẫu cần thay thế, không bịa số liệu.

### 3.5. Sơ đồ, bảng và tiêu chí đánh giá cần triển khai

Trong bản thảo, chèn vị trí hình/bảng với tiêu đề, nội dung cần thể hiện và chú thích nguồn. Nếu chưa thể tạo hình, dùng sơ đồ Mermaid hoặc mô tả đủ chi tiết để người dùng vẽ lại. Đề xuất các hình/bảng sau:

- Hình: kiến trúc tổng thể 4 lớp và luồng dữ liệu.
- Hình: sequence diagram từ câu hỏi SOC Analyst đến báo cáo Security Agent.
- Hình: use case diagram với SOC Analyst, quản trị viên (nếu có) và hệ thống.
- Hình: cơ chế data boundary, thể hiện raw log không đi vào LLM và chỉ aggregated result được phép đi sang Security Agent.
- Bảng: yêu cầu chức năng và phi chức năng.
- Bảng: vai trò/trách nhiệm của Data Agent, Security Agent, Guardrail, ClickHouse, RAG và người dùng.
- Bảng: danh sách chính sách SQL được phép/bị cấm.
- Bảng: ánh xạ ba kịch bản thử nghiệm với dấu hiệu, truy vấn/chỉ số, kỹ thuật MITRE và tiêu chí thành công.
- Bảng: bộ chỉ số đánh giá: tỷ lệ SQL hợp lệ, tỷ lệ SQL an toàn, tỷ lệ guardrail chặn đúng, độ trễ đầu-cuối, thời gian truy vấn, chất lượng ánh xạ MITRE và tỷ lệ câu trả lời hữu ích theo đánh giá chuyên gia.

#### 3.5.1. Quy ước bắt buộc khi xây dựng hình và bảng

- Dùng mã ổn định theo chương: `Hình 1.x`, `Bảng 1.x` cho Chương 1; tương tự cho Chương 2 và 3. Mỗi mã chỉ xuất hiện một lần và phải được nhắc đến trong đoạn văn ngay trước hoặc ngay sau đối tượng đó.
- Mỗi hình/bảng phải có: số thứ tự, tiêu đề ngắn đặt đúng chuẩn của trường, nguồn/chú thích bên dưới và phần diễn giải trong văn bản. Không để hình/bảng đứng riêng không được phân tích.
- Với hình tự thiết kế, chú thích `Nguồn: Nhóm tác giả thiết kế`. Với hình phỏng theo/tổng hợp từ nguồn khác, ghi rõ nguồn cụ thể. Với số liệu thử nghiệm, ghi `Nguồn: Kết quả thử nghiệm của nhóm, [thời điểm]`.
- Không tạo biểu đồ cột/đường/tròn khi chưa có dữ liệu đo. Nếu chưa có dữ liệu, tạo **mẫu bảng ghi nhận số liệu** hoặc đặt nhãn `[CẦN BỔ SUNG KẾT QUẢ THỬ NGHIỆM]`; không dùng các con số minh họa như kết quả thật.
- Không dùng ảnh chụp màn hình giả lập. Ảnh giao diện chỉ được dùng sau khi hệ thống đã chạy; trước đó dùng wireframe có nhãn `Minh họa thiết kế`.
- Mọi sơ đồ kiến trúc và tuần tự phải tuân thủ data boundary: raw log chỉ nằm ở ClickHouse/hạ tầng nội bộ; LLM/agent chỉ nhận schema, policy, RAG context và kết quả tổng hợp đã được kiểm soát. Không vẽ mũi tên raw log sang LLM.
- Không vẽ Guardrail như một agent phân tích. Guardrail là mô-đun kiểm soát ở Orchestrator Layer, thực hiện kiểm tra trước khi truy vấn và ghi audit log.
- Không gộp Data Agent và Security Agent thành một tác tử: Data Agent sinh JSON SQL/Chart Spec; Security Agent nhận aggregated result cùng ngữ cảnh RAG để đưa ra nhận định và khuyến nghị.
- Các bảng có nội dung so sánh phải giữ cùng tiêu chí ở tất cả hàng; các bảng dài phải lặp lại hàng tiêu đề khi sang trang. Không dùng bảng chỉ để chứa đoạn văn dài.

#### 3.5.2. Danh mục hình bắt buộc và cách xây dựng

| Mã | Vị trí | Loại hình | Nội dung bắt buộc | Dữ liệu/nguồn | Trạng thái |
|---|---|---|---|---|---|
| Hình 1.1 | 1.1 | Sơ đồ khái niệm | Thành phần cơ bản của SOC: nguồn log, SIEM/log store, SOC Analyst, quy trình giám sát - điều tra - ứng phó | Tài liệu SOC có trích dẫn | Tổng quan |
| Hình 1.2 | 1.2 | Sơ đồ vấn đề | Luồng truy vấn thủ công và các điểm nghẽn: ngôn ngữ truy vấn, thời gian, kỹ năng Tier 1, nguy cơ gửi raw log ra ngoài | Nhóm tổng hợp, có nguồn lập luận | Tổng quan |
| Hình 1.3 | 1.5-1.8 | Sơ đồ so sánh | So sánh luồng LLM công cộng với luồng In-Place Query; làm nổi bật ranh giới dữ liệu | Nhóm thiết kế | Bắt buộc |
| Hình 1.4 | 1.6 | Sơ đồ phân cấp | Enterprise ATT&CK -> tactic -> technique -> procedure; minh họa T1046 và T1110, không tự gán procedure không có nguồn | MITRE ATT&CK chính thức | Tổng quan |
| Hình 2.1 | 2.2.2 | Use case UML | Actor: SOC Analyst, quản trị viên (nếu có); ca sử dụng: hỏi, xem SQL, phê duyệt/từ chối, xem dashboard, xem báo cáo, quản lý policy/knowledge base | Nhóm thiết kế | Bắt buộc |
| Hình 2.2 | 2.2.3 | Sequence UML | Analyst -> Frontend -> Orchestrator -> Data Agent/RAG schema -> Guardrail -> Analyst approval -> ClickHouse -> Aggregation/Chart -> Security Agent/RAG MITRE -> Frontend | Nhóm thiết kế | Bắt buộc |
| Hình 2.3 | 2.3 | Sơ đồ kiến trúc 4 lớp | Presentation, Orchestrator, Intelligence, Data Execution; chỉ rõ giao thức/đầu vào/đầu ra chính | Nhóm thiết kế | Bắt buộc |
| Hình 2.4 | 2.3.3.1 | Pipeline RAG | Nguồn tri thức -> làm sạch/chia đoạn -> embedding -> ChromaDB -> retrieval -> context có citation -> Security Agent | Nhóm thiết kế và nguồn kỹ thuật | Bắt buộc |
| Hình 2.5 | 2.3.3.2 | Luồng Data Agent | Câu hỏi + schema/few-shot -> structured output -> AST validation -> SQL/Chart Spec chờ duyệt | Nhóm thiết kế | Bắt buộc |
| Hình 2.6 | 2.3.3.3 | Luồng Security Agent | Aggregated result + MITRE RAG -> bằng chứng -> nhận định + confidence + technique + recommendation | Nhóm thiết kế | Bắt buộc |
| Hình 2.7 | 2.4 | Sơ đồ kiểm soát bảo mật | Allowlist, parser/AST, read-only role, LIMIT, timeout, quota, approval, audit log và data minimization | Nhóm thiết kế | Bắt buộc |
| Hình 3.1 | 3.1 | Sơ đồ triển khai | Container/service hoặc deployment topology: frontend, FastAPI, agent/RAG service, ChromaDB, ClickHouse; đánh dấu internal boundary | Hạ tầng thực tế của nhóm | Chỉ sau khi chốt công nghệ |
| Hình 3.2 | 3.2 | Wireframe/ảnh giao diện | Chat panel, SQL review/approval, dashboard, security report. Không dùng screenshot nếu chưa triển khai | Wireframe hoặc hệ thống thật | Thiết kế/thực nghiệm |
| Hình 3.3 | 3.3.1 | Biểu đồ kịch bản T1046 | Ví dụ biểu đồ số cổng/dịch vụ đích theo nguồn hoặc theo thời gian; chỉ dựng từ dữ liệu thật | Kết quả thử nghiệm | Cần số liệu |
| Hình 3.4 | 3.3.2 | Biểu đồ kịch bản T1110 | Số lần đăng nhập thất bại theo tài khoản/IP/thời gian; ngưỡng phải nêu cách xác định | Kết quả thử nghiệm | Cần số liệu |
| Hình 3.5 | 3.3.3 | Biểu đồ kịch bản DoS | Lưu lượng/số request/sự kiện theo thời gian; không kết luận DoS chỉ dựa trên một chỉ số | Kết quả thử nghiệm | Cần số liệu |
| Hình 3.6 | 3.3.4 | Biểu đồ đánh giá guardrail | Confusion matrix hoặc cột tỷ lệ chặn/cho phép theo nhóm SQL; chỉ dùng khi có tập test | Kết quả thử nghiệm | Cần số liệu |
| Hình 3.7 | 3.3.5 | Biểu đồ hiệu năng | Boxplot hoặc cột so sánh độ trễ/MTTR theo cùng kịch bản và số lần chạy | Kết quả thử nghiệm | Cần số liệu |

#### 3.5.3. Danh mục bảng bắt buộc và cách xây dựng

| Mã | Vị trí | Cột/trường bắt buộc | Mục đích và quy tắc |
|---|---|---|---|
| Bảng 1.1 | 1.1 | Vai trò SOC; đầu vào; đầu ra; trách nhiệm | Giải thích bối cảnh nghiệp vụ SOC, không đánh giá sản phẩm. |
| Bảng 1.2 | 1.2 | Thách thức; nguyên nhân; ảnh hưởng; hướng giảm thiểu | Liên kết trực tiếp sang yêu cầu thiết kế ở Chương 2. |
| Bảng 1.3 | 1.3 | ClickHouse; CSDL hàng; tiêu chí: mô hình lưu trữ, truy vấn phân tích, khả năng mở rộng, phù hợp log | Không nêu tuyên bố hiệu năng không dẫn nguồn. |
| Bảng 1.4 | 1.3 | Trường log nội bộ; trường ECS/OCSF tương ứng; kiểu dữ liệu; mô tả; nhạy cảm | Chỉ dùng trường có trong dataset/schema thực tế; đánh dấu trường chưa ánh xạ. |
| Bảng 1.5 | 1.4-1.8 | Kỹ thuật; đầu vào LLM; đầu ra; rủi ro; biện pháp giảm thiểu | So sánh Text-to-SQL, RAG, Multi-Agent và In-Place Query. |
| Bảng 1.6 | 1.6 | Kịch bản; dấu hiệu IOC; technique MITRE; bằng chứng cần có; nguồn MITRE | T1046, T1110 và DoS; DoS phải ghi kỹ thuật cần xác minh theo kịch bản. |
| Bảng 2.1 | 2.1 | Mã yêu cầu; mô tả; actor; độ ưu tiên; tiêu chí chấp nhận | Phân biệt FR-xx và NFR-xx; mỗi yêu cầu phải kiểm thử được. |
| Bảng 2.2 | 2.2.1 | Actor; mục tiêu; quyền; use case liên quan | Không trao quyền chạy SQL không kiểm soát cho Analyst/AI. |
| Bảng 2.3 | 2.3 | Lớp; thành phần; trách nhiệm; đầu vào; đầu ra; ranh giới dữ liệu | Phải nhất quán với Hình 2.3. |
| Bảng 2.4 | 2.3.3 | Thành phần tri thức; nguồn; cách xử lý; metadata; mục đích retrieval | Chỉ đưa nguồn có thể kiểm chứng. |
| Bảng 2.5 | 2.3.3.2 | Trường JSON; kiểu; bắt buộc; ràng buộc; ví dụ hợp lệ | Schema JSON gồm ít nhất `sql`, `chart_spec`, `rationale`, `filters`, `limit`; ví dụ SQL chỉ đọc. |
| Bảng 2.6 | 2.3.3.3 | Trường đầu ra; mô tả; nguồn bằng chứng; quy tắc an toàn | Gồm nhận định, confidence, MITRE mapping, evidence, recommendation, citations. |
| Bảng 2.7 | 2.4 | Lớp kiểm soát; chính sách; cách thực thi; log/audit; trường hợp từ chối | Bao quát allowlist, AST, RBAC, limit, timeout, approval, aggregation. |
| Bảng 2.8 | 2.4 | Nhóm lệnh; ví dụ; quyết định; lý do | `SELECT` hợp lệ có điều kiện; DDL/DML, multi-statement và truy vấn vượt policy bị chặn. |
| Bảng 3.1 | 3.1 | Thành phần; phiên bản; cấu hình chính; vai trò | Chỉ điền phiên bản sau khi cài đặt/xác minh. |
| Bảng 3.2 | 3.1 | Dataset; nguồn; loại log; quy mô; thời gian; tiền xử lý; hạn chế | Không tự gán quy mô dataset nếu chưa nạp thực tế. |
| Bảng 3.3 | 3.2 | Mô-đun; API/đầu vào; đầu ra; trạng thái; cách kiểm thử | Bám sát mã nguồn/triển khai thực tế. |
| Bảng 3.4 | 3.3.1-3.3.3 | Mã test; kịch bản; câu hỏi; expected SQL; expected chart; expected MITRE; tiêu chí pass | Tách test case T1046, T1110, DoS; expected MITRE có nguồn. |
| Bảng 3.5 | 3.3.4 | Mã test; payload/câu lệnh; nhóm nguy cơ; expected decision; actual decision; kết quả | Có các nhóm DROP, DELETE, UPDATE, INSERT, ALTER, multi-statement, truy vấn không LIMIT. |
| Bảng 3.6 | 3.3.5 | Chỉ số; công thức; đơn vị; số lần đo; kết quả; ghi chú | Chỉ số gồm SQL validity, safety block rate, latency, query time, MITRE mapping quality. |
| Bảng 3.7 | 3.3.5 | Kịch bản; thủ công; hệ thống AI; điều kiện đo; chênh lệch; nhận xét | Không kết luận AI tốt hơn nếu điều kiện đo không đồng nhất. |
| Bảng 3.8 | 3.3.5 | Hạn chế; nguyên nhân; tác động; hướng cải tiến | Bắt buộc có để tránh báo cáo một chiều. |

#### 3.5.4. Quy tắc dựng sơ đồ có thể giao trực tiếp cho AI

Khi tạo sơ đồ bằng Mermaid, PlantUML hoặc công cụ vẽ, dùng đúng các quan hệ sau:

```text
SOC Analyst -> Frontend -> Orchestrator
Orchestrator -> Data Agent (question + allowed schema + few-shot context)
Data Agent -> Orchestrator (structured JSON: SQL + Chart Spec)
Orchestrator -> Guardrail (SQL and policy validation)
Guardrail -> SOC Analyst (preview for approval or rejection reason)
SOC Analyst -> Orchestrator (approve/reject)
Orchestrator -> ClickHouse (approved read-only SQL only)
ClickHouse -> Orchestrator (bounded aggregated result only)
Orchestrator -> Security Agent (aggregated result only)
Security Agent <-> RAG Vector Store (MITRE/context retrieval)
Security Agent -> Frontend (analysis, evidence, MITRE mapping, recommendations)
```

Các cạnh **bị cấm** trong mọi sơ đồ: `ClickHouse raw log -> external LLM`, `Data Agent -> ClickHouse` bỏ qua Guardrail/approval, `Security Agent -> ClickHouse raw log`, và `LLM -> DELETE/DROP/UPDATE database`.

#### 3.5.5. Cách gắn hình/bảng vào văn bản và tránh trùng lặp

1. Mỗi tiểu mục chỉ dùng hình/bảng khi nó trả lời một câu hỏi cụ thể. Ví dụ, 2.3 dùng Hình 2.3 để trả lời “các lớp giao tiếp ra sao”, còn 2.4 dùng Hình 2.7 để trả lời “kiểm soát rủi ro ở đâu”.
2. Không lặp lại cùng một nội dung ở Hình 2.3, Hình 2.5, Hình 2.6 và Hình 2.7: kiến trúc tổng thể, luồng Data Agent, luồng Security Agent và policy bảo mật phải có mức chi tiết khác nhau.
3. Với mỗi biểu đồ thử nghiệm ở Chương 3, phải có bảng dữ liệu gốc/tóm tắt tương ứng, điều kiện chạy và đoạn nhận xét nêu rõ giới hạn của dữ liệu.
4. Tên bảng dùng cấu trúc “Bảng x.y. [Đối tượng] theo [tiêu chí]”; tên hình dùng “Hình x.y. [Loại sơ đồ/biểu đồ] của [đối tượng]”. Không dùng tên chung chung như “Hình hệ thống” hoặc “Bảng kết quả”.
5. Số lượng mục tiêu: 15-18 hình và 18-22 bảng cho báo cáo 70-80 trang. Chỉ giảm số lượng khi một hình/bảng không có giá trị phân tích; không thêm cho đủ số trang.

### 3.6. TÀI LIỆU THAM KHẢO

- Dùng một chuẩn trích dẫn thống nhất, ưu tiên IEEE nếu không có quy định của khoa.
- Chỉ đưa tài liệu đã được kiểm tra và có thật. Ưu tiên nguồn gốc: MITRE ATT&CK chính thức, tài liệu ClickHouse, OpenTelemetry ECS hoặc Elastic ECS, OCSF, tài liệu chính thức FastAPI/sqlglot/ChromaDB, bài báo Text-to-SQL/RAG/Multi-Agent được xuất bản, tài liệu bộ dữ liệu Splunk BOTS/CIC-IDS2017.
- Có tối thiểu 12-20 tài liệu đa dạng, trong đó có tài liệu tiếng Anh và nguồn chính thức. Nếu không thể xác minh trực tuyến, tạo mục `[Cần xác minh]` thay vì bịa trích dẫn.
- Trích dẫn trong nội dung khi có phát biểu kỹ thuật hoặc định nghĩa quan trọng.

### 3.7. KẾ HOẠCH THỰC HIỆN

Tạo bảng gồm: STT, thời gian, nội dung thực hiện, sản phẩm/kết quả dự kiến. Kế hoạch cần khả thi; ưu tiên chia theo các mốc:

1. Tuần 1: nghiên cứu lý thuyết, khảo sát dữ liệu, phân tích yêu cầu và thiết kế.
2. Tuần 2-3: dựng môi trường, chuẩn hóa/nạp dữ liệu, xây dựng backend, RAG, agent, guardrail, giao diện.
3. Tuần 4: tích hợp, kiểm thử kịch bản, đánh giá, sửa lỗi và hoàn thiện báo cáo.

Nếu sử dụng mốc ngày cụ thể thì dùng `[ngày bắt đầu]` đến `[ngày kết thúc]`, không tự suy đoán ngày.

## 4. Yêu cầu kỹ thuật cần phản ánh nhất quán

1. Data Agent không được cấp quyền tự do truy cập raw log; nó làm việc với schema/context và sinh JSON theo schema cố định.
2. Chỉ cho phép SQL đọc dữ liệu theo allowlist; chặn DDL/DML, truy vấn đa câu lệnh, truy vấn vượt giới hạn, hàm/từ khóa rủi ro và bảng/cột không được phép. Chỉ `SELECT` vẫn chưa đủ: cần parser, AST validation, quyền read-only, limit, timeout, query cost/resource quota và audit log.
3. Human-in-the-Loop phải có màn hình để người dùng xem SQL, khoảng thời gian, điều kiện lọc, bảng/cột, giới hạn kết quả và biểu đồ trước khi duyệt.
4. ClickHouse thực thi trong hạ tầng nội bộ bằng tài khoản ít đặc quyền. Kết quả trả về cần tổng hợp, giới hạn kích thước, có thể ẩn danh/tổng quát hóa khi cần.
5. RAG cần nêu pipeline: thu thập tài liệu đáng tin cậy -> làm sạch/chia đoạn -> embedding -> vector store -> retrieval -> kiểm tra nguồn/citation -> đưa context cho Security Agent.
6. Security Agent không tuyên bố chắc chắn có tấn công nếu bằng chứng chưa đủ; đầu ra nên gồm: nhận định, mức độ tin cậy, bằng chứng từ số liệu, kỹ thuật MITRE có khả năng liên quan, nguồn RAG và khuyến nghị để analyst xác minh/ứng phó.
7. Nêu rủi ro: prompt injection, SQL injection qua prompt, hallucination, retrieval sai/nghèo ngữ cảnh, dữ liệu đầu vào không đầy đủ, hiệu năng truy vấn và khả năng rò rỉ qua kết quả tổng hợp. Gắn mỗi rủi ro với biện pháp giảm thiểu phù hợp.

## 5. Cách trình bày đầu ra

- Viết tiếng Việt chuẩn, giữ nguyên thuật ngữ tiếng Anh trong ngoặc ở lần xuất hiện đầu tiên; sau đó dùng nhất quán.
- Phân cấp tiêu đề rõ ràng: `I`, `1`, `a`, sau đó `II`, `III`, `IV`.
- Dùng đoạn văn cho lập luận; dùng danh sách/bảng cho mục tiêu, phạm vi, nhiệm vụ và kế hoạch.
- Không nhồi nhét nội dung vào bảng. Không lặp lại nguyên văn cùng một ý ở nhiều mục.
- Cuối tài liệu thêm mục **Các thông tin cần người dùng xác nhận** chỉ khi còn biến chưa được cung cấp, ví dụ: biểu mẫu bìa bắt buộc, đơn vị thực tập, lựa chọn dataset cuối cùng, LLM/framework thực tế, thời gian chính xác và chuẩn trích dẫn của khoa.

## 6. Tự kiểm trước khi xuất bản

Trước khi trả kết quả, tự kiểm tra và sửa:

- Tên đề tài, thành viên, mã sinh viên, giảng viên và năm xuất hiện đúng, thống nhất.
- Mục tiêu, phạm vi, nhiệm vụ và kết quả dự kiến liên kết trực tiếp với nhau.
- T1046, T1110, T1498/T1499 được xác minh bằng nguồn MITRE ATT&CK chính thức; không nhầm tên/mã.
- Không có cam kết tuyệt đối về an toàn, riêng tư, hiệu năng hoặc độ chính xác.
- Có nêu rõ Human-in-the-Loop, Guardrail, quyền tối thiểu, truy vấn read-only, dữ liệu tổng hợp, RAG có nguồn và giới hạn của hệ thống.
- Tài liệu tham khảo có thật, thống nhất định dạng và có thể truy vết.
- Bản thảo đạt phân bổ 70-80 trang dự kiến, có nội dung thực chất và không kéo dài bằng lặp ý.

## 7. Định dạng trả lời bắt buộc

Trả về đúng theo thứ tự sau:

1. `BẢN THẢ BÁO CÁO THỰC TẬP CƠ SỞ HOÀN CHỈNH` bằng Markdown, sẵn sàng chuyển sang Word.
2. `DANH SÁCH HÌNH VÀ BẢNG`.
3. `TÀI LIỆU THAM KHẢO` đã kiểm chứng.
4. `CÁC THÔNG TIN CẦN XÁC NHẬN` (chỉ liệt kê thông tin thật sự thiếu).

# PROMPT KẾT THÚC
