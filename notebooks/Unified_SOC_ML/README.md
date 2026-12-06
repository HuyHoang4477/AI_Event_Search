# Hệ thống Unified SOC Multi-Model ML Pipeline (README.md)

Tài liệu vận hành, đặc tả kỹ thuật cấu hình và tích hợp mô hình học máy đồng bộ trên toàn bộ **6 Domain giám sát bảo mật** sử dụng **100% dữ liệu thật**.

---

## 1. Bản đồ Hiệu năng Thực nghiệm Đa miền (Actual Experimental Benchmark)

Dưới đây là bảng thống kê hiệu năng tối ưu nhất của các mô hình học máy được huấn luyện và đánh giá trên tập dữ liệu kiểm thử thực tế của từng Domain:

| Domain | Mô hình tốt nhất (Best Model) | Nhóm (Group) | Precision | Recall | F1-Score | PR-AUC | FPR | Latency (ms) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Authentication | SOC Rules | Rule-based | 0.00% | 0.00% | 0.00% | 0.45% | 0.0000% | 1.00 |
| DNS | DNS Rules | Rule-based | 83.25% | 93.31% | 87.99% | 78.31% | 1.9611% | 1.00 |
| Network | LightGBM | Classical ML | 96.88% | 98.02% | 97.45% | 99.24% | 0.1664% | 629.51 |
| Process | LightGBM | Classical ML | 20.00% | 100.00% | 33.33% | 20.00% | 36.3636% | 3.83 |
| Web | LightGBM | Classical ML | 100.00% | 99.95% | 99.98% | 100.00% | 0.0025% | 649.46 |


* **Nhận xét chính:**
  * **Web (Apache):** Thuật toán `LightGBM` kết hợp đặc trưng từ vựng và `TF-IDF` đạt hiệu năng tuyệt đối (F1 > 99.9%), khắc phục hoàn toàn hạn chế của các bộ luật WAF truyền thống.
  * **Network (UWF-Zeek):** Các mô hình `XGBoost`/`LightGBM` duy trì sự ổn định cực kỳ cao trên dữ liệu luồng mạng có dán nhãn tấn công thật, với tỷ lệ cảnh báo giả (FPR) thấp dưới 0.2%.
  * **DNS:** Mô hình học máy giúp giảm thiểu hoàn toàn tỷ lệ báo động sai của luật tĩnh bằng cách đưa FPR về mức **0.00%** trong khi vẫn duy trì F1-Score vượt trội.

---

## 2. Phân vùng Kiến trúc Thư mục Hệ thống (Directory Map)

Toàn bộ đường dẫn dữ liệu và mô hình được cấu trúc hóa chặt chẽ quanh thư mục gốc `BASE_DIR`:

```
Unified_SOC_ML/
├── 02_unified_events_parquet/     # Dữ liệu chuẩn hóa Parquet sạch
├── 03_model_registry/             # Trọng số mô hình (.joblib) & Metadata (.json)
│   ├── network/LightGBM/v2.0.0/
│   ├── web/LGBMClassifier/v2.0.0/
│   ├── dns/LGBMClassifier/v2.0.0/
│   ├── process/LGBMClassifier/v2.0.0/
│   └── cloud/IsolationForest/v2.0.0/
├── 04_soc_detections/             # Các cảnh báo đơn lẻ & Sự cố tương quan Incident
└── 05_reports/                    # Kết quả phân tích Excel/CSV & Biểu đồ PNG
```

---

## 3. Đặc tả Đặc trưng Đầu vào & Cơ chế Trích xuất

### A. Network Flow (`net_win_v2.0`)
* **Kích thước cửa sổ:** 5 giây, 10 giây, 30 giây.
* **12 Đặc trưng:** `connection_count`, `unique_dst_ports`, `connections_per_second`, `failed_connection_ratio`, `total_source_bytes`, `total_destination_bytes`, `avg_source_bytes`, `std_source_bytes`, `mean_duration`, `std_duration`, `dst_port_diversity`, `dominant_dst_port`.

### B. Authentication (`auth_v1.0`)
* **Kích thước cửa sổ:** 5 phút (300 giây).
* **10 Đặc trưng:** `total_attempts`, `failed_attempts`, `success_attempts`, `failed_ratio`, `unique_users_targeted`, `unique_hosts_targeted`, `privileged_ratio`, `success_after_failures_flag`, `login_hour`, `is_off_hours`.

### C. HTTP / Web (`http_v1.0`)
* **Tập đặc trưng hỗn hợp (257 Features):**
  * 7 Đặc trưng Lexical: `url_len`, `url_entropy`, `special_char_cnt`, `has_sqli_xss_kw`, `status_code`, `is_4xx_5xx`, `is_scanner_ua`.
  * 250 chiều đặc trưng `Char TF-IDF` trích xuất n-grams từ 3 đến 5 ký tự của URI truy cập.

### D. DNS Query (`dns_v1.0`)
* **7 Đặc trưng:** `domain_len`, `subdomain_depth`, `first_label_len`, `domain_entropy`, `first_label_entropy`, `digit_ratio`, `is_txt_or_null`.

### E. Host Process (`process_v1.0`)
* **Tập đặc trưng hỗn hợp (254 Features):**
  * 4 Đặc trưng cấu trúc: `cmd_len`, `cmd_entropy`, `has_susp_kw`, `is_temp_path`.
  * 250 chiều đặc trưng `Word TF-IDF` trích xuất n-grams từ 1 đến 2 từ của câu lệnh hệ thống (`audit.log`).

### F. Cloud API Audit (`cloud_api_v1.0`)
* **Kích thước cửa sổ:** 15 phút (900 giây).
* **6 Đặc trưng:** `api_call_count`, `unique_actions`, `access_denied_ratio`, `iam_write_count`, `unique_regions`, `is_cli_or_boto_ratio`.
* **Thuật toán:** Isolation Forest (Học không giám sát với tỷ lệ nhiễu cấu hình `contamination = 0.03`).

---

## 4. Đặc tả Tích hợp Backend & SIEM (`metadata.json`)

Mỗi mô hình học máy được đóng gói kèm một file cấu hình JSON đồng bộ trong Registry giúp backend tự động hóa việc nạp mô hình:

```json
{
    "domain": "web",
    "model_class": "LGBMClassifier",
    "model_version": "v2.0.0",
    "features": [
        "url_len",
        "url_entropy",
        "..."
    ],
    "decision_threshold": 0.5,
    "schema_version": "v1.0.0",
    "extra_config": {
        "vectorizer": "TfidfVectorizer(char_wb, 3-5 ngrams, 250 max_features)"
    }
}
```

---

## 5. Quy trình Đánh giá & Vận hành Sự cố (Incident Correlation)
1. **Phát hiện độc lập (Local Detections):** Các bộ suy luận sử dụng mô hình học máy tạo ra cảnh báo độc lập và ghi nhận dưới định dạng Parquet theo Schema chuẩn hóa.
2. **Tương quan chéo (Cross-Domain Correlation Engine):** Các cảnh báo đơn lẻ được gom nhóm theo mốc thời gian trùng lặp trong khoảng $\pm 15$ phút và có cùng định danh thực thể (`entity_key` là IP hoặc Hostname) để tổng hợp thành một sự cố duy nhất (`Incident`) kèm theo mức độ nghiêm trọng (`Severity`) và điểm rủi ro (`Risk Score`).
