# Báo cáo đánh giá Qwen 2.5 7B 8K

Ngày đánh giá: 22/09/2026  
Mục tiêu: xác định liệu `qwen2.5-7b-8k` có thể dùng cho AI Event Search hay không.

## Kết luận

**Dùng được ở mức thử nghiệm/nội bộ, chưa đủ bằng chứng để kết luận sẵn sàng vận hành chính thức.**

Model đã được cài thành công, cấu hình làm model mặc định của hệ thống, chạy cục bộ và có context window 8.192 token. Nhờ vậy, lỗi trước đây (yêu cầu 6.627 token vượt giới hạn 4.096 token) không còn bị chặn bởi giới hạn context cũ.

Tuy nhiên, phép thử phản hồi đơn giản cho thấy model không tuân thủ chặt chỉ dẫn đầu ra: với yêu cầu trả lời đúng một câu, model lại viết một đoạn giải thích dài. Hệ thống này cần JSON đúng cấu trúc và lời gọi công cụ ổn định, vì vậy cần chạy bài kiểm tra tích hợp trước khi sử dụng cho phân tích SOC thực tế.

## Bằng chứng đã xác nhận

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Model mới tồn tại | Đạt | `ollama list` có `qwen2.5-7b-8k:latest`, dung lượng 4,7 GB |
| Model cơ sở | Đạt | Dựa trên `qwen2.5:7b-instruct` |
| Context window | Đạt | `ollama show qwen2.5-7b-8k --modelfile` xác nhận `PARAMETER num_ctx 8192` |
| Cấu hình ứng dụng | Đạt | `.env`: `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5-7b-8k` |
| Chạy cục bộ | Đạt | Ollama dùng `127.0.0.1:11434`; không cần API key và prompt không rời máy |
| Sinh phản hồi | Đạt, nhưng chất lượng cần kiểm tra thêm | `ollama run qwen2.5-7b-8k` trả lời được bằng tiếng Việt |
| Tuân thủ chỉ dẫn ngắn | Chưa đạt | Yêu cầu “trả lời đúng một câu” nhưng model sinh thêm phần diễn giải |

## Tác động của context 8K

Lỗi cũ báo prompt 6.627 token trong khi model chỉ có 4.096 token. Model hiện có cửa sổ 8.192 token, do đó về dung lượng có thể nhận prompt này; phần còn lại xấp xỉ 1.565 token dành cho đầu ra và overhead. Đây là mức tối thiểu chấp nhận được, không phải dư dả cho hội thoại dài hoặc nhiều lần sửa JSON.

## Rủi ro còn lại

1. Qwen 7B có thể sinh JSON sai mẫu hoặc không gọi tool đúng cách; dự án có cơ chế sửa lại nhưng chất lượng và thời gian phản hồi phải được đo.
2. Context 8K có thể vẫn hết khi hệ thống đưa vào lịch sử chat, catalog, schema và thông tin MITRE cùng lúc.
3. Model hiện phản hồi chậm đáng kể ở lần chạy kiểm tra đầu tiên; cần đo latency trên máy thật sau khi model đã nạp vào RAM/VRAM.
4. Các bài test Python và kiểm tra cơ sở dữ liệu chưa có kết quả trong lần đánh giá này do môi trường `uv`/Docker không truy cập được từ phiên kiểm tra. Đây là giới hạn của báo cáo, không được coi là test đã đạt.

## Kết quả test tích hợp thực tế

Ngày 22/09/2026, hệ thống đã chạy câu hỏi: **“Vẽ biểu đồ số lần đăng nhập hỏng theo từng giờ”** với `ollama:qwen2.5-7b-8k`.

| Mục | Kết quả |
|---|---|
| Run ID | `8929811b-65eb-45d0-8de9-0de726fd7c38` |
| Trạng thái | `failed` |
| Giai đoạn lỗi | Lập kế hoạch truy vấn (plan) |
| Thời gian ghi nhận | 181.786 ms (khoảng 182 giây) |
| Lỗi | `APITimeoutError: Request timed out.` |
| SQL / biểu đồ | Không sinh ra |

Kết quả này phủ định việc coi model là sẵn sàng cho luồng tác tử hiện tại: model không trả lời kịp thời khi nhận prompt đầy đủ gồm schema, tool và yêu cầu JSON. Context 8K đã giải quyết lỗi vượt context, nhưng chưa giải quyết được độ trễ/khả năng hoàn thành kế hoạch.

## Điều kiện để chấp nhận dùng thử

Chạy các lệnh sau trên máy cục bộ của người vận hành:

```powershell
cd C:\AI_Event_Search
uv run python scripts/check_llm.py
uv run pytest -q
uv run python scripts/verify_clickhouse.py
uv run python scripts/verify_postgres.py
```

Sau đó chạy một luồng giao diện: đăng nhập → Search → hỏi “IP nào đăng nhập SSH thất bại nhiều lần rồi đăng nhập thành công?” → duyệt kế hoạch → xác nhận có kết quả và kết luận MITRE.

Chấp nhận dùng thử khi `check_llm.py` hoàn thành cả `complete()` và `structured()`, toàn bộ test tự động đạt, và luồng Search hoàn thành mà không có lỗi JSON/context. Nếu còn báo vượt context, tạo model 16K thay vì giảm các hàng rào an toàn của hệ thống.

## Khuyến nghị

Giữ `qwen2.5-7b-8k` cho demo hoặc môi trường nội bộ có người duyệt kết quả. Không nên để model tự động đưa ra quyết định an ninh. Với truy vấn dài, nhiều lượt chat hoặc yêu cầu độ chính xác cao, dùng model lớn hơn hoặc tăng lên context 16K sau khi xác nhận máy đủ RAM/VRAM.
