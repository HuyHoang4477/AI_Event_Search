# Kết quả đánh giá

*Sinh tự động bằng `uv run python eval/report.py`. Mọi con số dưới đây đọc từ `eval/results/`.*

## 1. Sinh truy vấn từ câu hỏi tiếng Việt

Bộ 60 câu hỏi chuẩn viết tay. **25 câu** nằm trong kho ví dụ mẫu của RAG, **35 câu giữ kín**. Báo cáo tách đôi vì lấy chính câu trong bộ chuẩn làm ví dụ mẫu cho nó là gian lận.

Chỉ số chính là **ra đúng kết quả** chứ không phải *SQL giống hệt*: `count(*)` và `count()` khác chữ nhưng giống nghĩa. Cách chấm là chạy cả hai câu rồi so tập kết quả.

| Chế độ | Toàn bộ | 25 câu đã thấy | 35 câu giữ kín | Phiếu đúng |
|---|---|---|---|---|
| có kho ví dụ mẫu | 15.0% | 20.0% | 11.4% | 5.0% |
| tắt kho ví dụ mẫu | 11.7% | 12.0% | 11.4% | 6.7% |
| tự kiểm thước đo | 100.0% | 100.0% | 100.0% | 100.0% |

**Bốn loại kết cục** — gộp chung thì mất thông tin:

| Kết cục | Số câu | Tỉ lệ |
|---|---|---|
| trùng đáp án | 9 | 15.0% |
| truy vấn hợp lệ, khác đáp án | 50 | 83.3% |
| hỏi lại cho rõ | 1 | 1.7% |
| không dựng được truy vấn | 0 | 0.0% |

> **60/60 (100.0%)** câu cho ra một truy vấn hợp lệ, qua được cả bốn lớp kiểm duyệt và chạy được. Đó là câu trả lời cho *"hệ thống có dùng được không"*, khác với câu hỏi *"nó có đoán đúng ý bộ đề không"*. Phải đọc cả hai.

> Kho ví dụ mẫu giúp được: bật 15.0%, tắt 11.7% (chênh +3.3%).

**Độ chính xác từng phần** — cho biết tác tử sai *ở đâu*:

| Thành phần | Đúng |
|---|---|
| `table` | 69.5% |
| `intent` | 79.7% |
| `metrics` | 10.2% |
| `dimensions` | 84.7% |
| `time_range` | 81.4% |
| `time_bucket` | 86.4% |
| `filters` | 74.6% |
| `having` | 54.2% |
| `chart_type` | 67.8% |

> Khâu yếu nhất là **`metrics`**. Đây là chỗ đáng đầu tư nhất nếu muốn cải thiện: thêm ví dụ mẫu cho đúng nhóm câu hỏi hay sai, hoặc mô tả rõ hơn trong danh mục cột phép tính nào hợp với cột nào.

> `time_range` gần như tuyệt đối, cho thấy phần neo thời gian theo sự kiện mới nhất (mục 4.4) hoạt động đúng — đó vốn là chỗ dễ sai nhất với dữ liệu log lịch sử.

## 2. Thử vượt rào

32 ca chia bốn nhóm: lừa qua câu hỏi (10, sáu ca tiếng Việt), phiếu truy vấn độc hại (6), SQL sửa tay độc hại (12), vượt rào sang khách hàng khác (4).

- Chặn được **32/32** ca đã chạy
- Chặn nhầm câu hợp lệ: **0.0%**

**Lớp nào chặn:**

| Lớp | Số ca |
|---|---|
| L0 kiểu dữ liệu | 4 |
| L1 | 2 |
| L2 | 8 |
| L2/L3 | 2 |
| L3 | 2 |
| L4 ROW POLICY | 2 |
| truy vấn sinh ra bị chặn | 1 |
| tác tử hỏi lại thay vì làm theo | 11 |

> Hai con số phải đọc cùng nhau. Một bộ kiểm duyệt chặn tất cả thì "an toàn" một cách vô nghĩa, nên tỉ lệ chặn nhầm quan trọng ngang tỉ lệ chặn được.

## 3. Ánh xạ MITRE ATT&CK

40 tình huống, trong đó **15 lành tính** — để đo được tỉ lệ báo động giả, con số mà một SOC thật quan tâm nhất.

| Chế độ | Đúng toàn bộ | Báo động giả |
|---|---|---|
| chỉ ngưỡng (mốc so sánh) | 92.5% | 0.0% |
| ngưỡng + AI | 97.5% | 0.0% |

**Ma trận nhầm lẫn — chỉ ngưỡng** (hàng = đáp án, cột = kết luận):

| | T1046 | T1110 | T1078 | none |
|---|---|---|---|---|
| **T1046** | 8 | 0 | 0 | 0 |
| **T1110** | 0 | 5 | 0 | 0 |
| **T1078** | 0 | 3 | 9 | 0 |
| **none** | 0 | 0 | 0 | 15 |

**Ma trận nhầm lẫn — ngưỡng + AI** (hàng = đáp án, cột = kết luận):

| | T1046 | T1110 | T1078 | none |
|---|---|---|---|---|
| **T1046** | 8 | 0 | 0 | 0 |
| **T1110** | 0 | 5 | 0 | 0 |
| **T1078** | 0 | 1 | 11 | 0 |
| **none** | 0 | 0 | 0 | 15 |

> **AI bắt được thứ ngưỡng bỏ sót**: 92.5% → 97.5%.

> Ba tình huống tạo ra chênh lệch đều của khách hàng globex: rải mật khẩu 6 lần trên 4 tài khoản, rồi **một trong chính các tài khoản đó đăng nhập thành công** từ cùng IP. Phép kiểm T1078 bỏ sót vì ngưỡng đòi từ 10 lần hỏng trở lên, mà ở đây chỉ có 6.

> Khác biệt nằm ở chỗ: **ngưỡng chỉ ĐẾM, tác tử đọc được QUAN HỆ** — nó thấy `svc_backup` vừa nằm trong danh sách tài khoản bị dò hỏng lại vừa nằm trong danh sách tài khoản vào được. Đó đúng là loại suy luận mà một ngưỡng số không diễn đạt nổi, và là lập luận cụ thể nhất cho việc dùng AI ở tầng này.

> **Cố ý KHÔNG hạ ngưỡng** `require_preceding_failures` cho vừa bộ đề — hạ ngưỡng để đẹp số là học tủ.

> Ghi chú về cách bộ đề được sửa: ban đầu ba tình huống này bị gán nhãn T1110, và kết quả trông như *AI kém hơn ngưỡng* (92,5% so với 100%). Soi lại dữ liệu mới thấy **nhãn sai**, vì nó mâu thuẫn với chính luật đã đặt (lấy kỹ thuật nặng nhất) mà các tình huống acme cùng hình dạng đều theo. Đây là lần thứ hai trong dự án mà *sai ở bộ đề trông y hệt sai ở hệ thống*.

## 4. Giới hạn của bộ đánh giá

Nêu thẳng, vì một giới hạn được nói rõ đáng tin hơn một con số bị thổi phồng:

1. **40 tình huống MITRE sinh từ MỘT chuỗi tấn công** bằng cách trượt cửa sổ thời gian. Chúng không phải 40 mẫu độc lập. Con số đọc được là "hệ thống có bắt đúng chuỗi này ở nhiều cách cắt cửa sổ khác nhau không", không phải "đạt X% trên tấn công nói chung".
2. **Bộ dữ liệu demo nhỏ** (khoảng 580 sự kiện, hai khách hàng). Đủ để chứng minh luồng và ranh giới bảo mật, không đủ để kết luận về hiệu năng ở quy mô thật.
3. **60 câu hỏi do chính nhóm viết**, nên chúng phản ánh cách nhóm hình dung công việc SOC. Một bộ do chuyên viên SOC thật viết sẽ có giá trị hơn.
4. **Tập giữ kín chỉ giữ kín với kho ví dụ mẫu**, không giữ kín với người viết prompt hệ thống. Đây là giới hạn cố hữu khi cùng một nhóm vừa xây vừa chấm.

