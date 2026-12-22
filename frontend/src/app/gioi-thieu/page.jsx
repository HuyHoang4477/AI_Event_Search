import Link from "next/link";
import { BrandLockup } from "@/components/brand";

export const metadata = {
  title: "Giới thiệu và hướng dẫn sử dụng | AI Event Search",
  description:
    "Tìm hiểu kiến trúc an toàn của AI Event Search và hướng dẫn từng bước từ đăng nhập 2FA, thu thập log tự động, nạp dữ liệu đến điều tra sự kiện SOC bằng tiếng Việt."
};

const PILLARS = [
  {
    badge: "Đa tác tử · Chốt duyệt con người",
    title: "Hỏi bằng tiếng Việt, kiểm soát 100% câu lệnh SQL",
    body: "Data Agent chuyển câu hỏi tự nhiên thành phiếu truy vấn và SQL ClickHouse chuẩn hoá. Mọi truy vấn đều dừng ở bước chờ chuyên viên SOC kiểm tra, chỉnh sửa nếu cần rồi mới thực thi."
  },
  {
    badge: "Biên giới quyền riêng tư vật lý",
    title: "Mô hình AI không bao giờ nhìn thấy dòng log gốc",
    body: "Bản ghi thô được tách sang bảng riêng không cấp quyền cho tài khoản cơ sở dữ liệu của AI. Mô hình ngôn ngữ chỉ nhận tên cột và số liệu tổng hợp đã qua bộ kiểm duyệt."
  },
  {
    badge: "Cách ly đa tổ chức 4 lớp",
    title: "Mỗi công ty một không gian dữ liệu độc lập",
    body: "Phiên đăng nhập Google OAuth + Google Authenticator (TOTP) gắn chặt với mã tổ chức, được cưỡng chế đồng thời ở bộ dịch SQL, tài khoản ClickHouse riêng và Row-Level Security."
  },
  {
    badge: "MITRE ATT&CK & Sức khoẻ nguồn log",
    title: "Phát hiện cả dấu hiệu tấn công lẫn lỗi im lặng",
    body: "Security Agent đối chiếu số liệu với kỹ thuật MITRE ATT&CK (dò mật khẩu T1110, chiếm tài khoản T1078, rà quét T1046) kèm kiểm chứng chống bịa số, đồng thời báo động khi nguồn log tụt tỉ lệ bóc tách hoặc collector mất kết nối."
  }
];

const GUIDE_STEPS = [
  {
    step: "Bước 1",
    title: "Đăng nhập, xác thực 2 lớp và tham gia tổ chức",
    summary: "Thiết lập tài khoản an toàn với Google OAuth và Google Authenticator.",
    details: [
      "Mở trang Đăng nhập, chọn Tiếp tục với Google để xác thực danh tính.",
      "Nếu chưa thuộc tổ chức nào, nhập Mã tổ chức do quản trị viên cung cấp để gửi yêu cầu tham gia (hoặc mở trực tiếp liên kết mời 24 giờ do quản trị viên gửi).",
      "Ở lần đăng nhập đầu tiên sau khi được duyệt, quét mã QR bằng ứng dụng Google Authenticator, nhập mã 6 chữ số để kích hoạt 2FA và bấm Tải mã khôi phục (.txt) lưu ở nơi an toàn."
    ],
    href: "/login",
    cta: "Đi tới trang Đăng nhập"
  },
  {
    step: "Bước 2",
    title: "Thu log liên tục từ máy chủ bằng Collector",
    summary: "Cài đặt agent chạy nền cho Windows Security và Linux SSH chỉ với một dòng lệnh.",
    details: [
      "Vào mục Collectors trên thanh bên, chọn hệ điều hành Windows (Event ID 4624/4625/4634) hoặc Linux (SSH journald / auth.log), sau đó bấm Tạo lệnh cài và Sao chép lệnh.",
      "Trên máy cần giám sát: mở PowerShell bằng quyền Run as administrator (Windows) hoặc Terminal có sudo (Linux), dán lệnh và nhấn Enter. Một mã cài đặt dùng được cho nhiều máy trong 24 giờ.",
      "Agent tự đăng ký tên máy, chạy thử một chu kỳ kiểm tra quyền đọc log rồi cài dịch vụ chạy nền tự khởi động cùng máy; trạng thái trên web sẽ chuyển sang Đang gửi."
    ],
    href: "/collectors",
    cta: "Mở trang Collectors"
  },
  {
    step: "Bước 3",
    title: "Nạp tệp log hoặc kết nối cơ sở dữ liệu sẵn có",
    summary: "Chuẩn hoá log CSV, JSONL, Syslog, CEF/LEEF, XML sang lược đồ thống nhất.",
    details: [
      "Mở mục Nạp dữ liệu và thực hiện tuần tự 3 bước: Chọn nguồn → Ánh xạ trường → Xem trước & nạp.",
      "Tại Chọn nguồn, tải tệp log lên (hoặc chọn mẫu dựng sẵn / kết nối cơ sở dữ liệu). Hệ thống tự nhận diện định dạng và tách thử các trường dữ liệu.",
      "Tại Ánh xạ trường, đối chiếu cột thời gian, IP nguồn, tài khoản, kết quả xác thực (có thể nhờ AI gợi ý ánh xạ). Sang Xem trước & nạp, bấm Chạy thử để kiểm tra tỉ lệ bóc tách trước khi bấm Nạp vào hệ thống."
    ],
    href: "/ingest",
    cta: "Mở trang Nạp dữ liệu"
  },
  {
    step: "Bước 4",
    title: "Điều tra bằng tiếng Việt và duyệt truy vấn SQL",
    summary: "Hỏi nối tiếp nhiều lượt, kiểm tra SQL trước khi chạy và xem dòng log thật.",
    details: [
      "Vào mục Điều tra, chọn phạm vi nguồn log (hoặc để tất cả nguồn) và đặt câu hỏi tự nhiên, ví dụ: “Trong 24 giờ qua, IP nào đăng nhập thất bại nhiều nhất?”.",
      "Đọc câu lệnh SQL ClickHouse do Data Agent đề xuất cùng các nhãn kiểm duyệt an toàn (Guardrail). Bạn có thể bấm Duyệt và chạy ngay, hoặc tự chỉnh sửa câu SQL (hệ thống sẽ kiểm duyệt lại câu đã sửa).",
      "Xem bảng kết quả, biểu đồ trực quan và báo cáo đánh giá MITRE ATT&CK từ Security Agent. Bấm trực tiếp vào một cột hoặc nhóm trên biểu đồ để mở ngăn Chi tiết sự kiện xem các dòng log gốc liên quan."
    ],
    href: "/search",
    cta: "Bắt đầu Điều tra"
  },
  {
    step: "Bước 5",
    title: "Giám sát Tổng quan, Cần chú ý và Nhật ký kiểm toán",
    summary: "Theo dõi sức khoẻ toàn hệ thống SOC và truy vết mọi thao tác truy vấn.",
    details: [
      "Tại trang Tổng quan, theo dõi hộp Cần chú ý ở đầu trang để xử lý ngay 3 nhóm cảnh báo: máy có nhiều lần đăng nhập thất bại, collector mất kết nối, hoặc nguồn log bị tụt tỉ lệ bóc tách do thiết bị đổi định dạng.",
      "Sử dụng bộ lọc khoảng thời gian (24 giờ, 7 ngày, 30 ngày), lọc theo từng nguồn log và bật/tắt ẩn tài khoản hệ thống (SYSTEM, DWM, tài khoản máy $) để tập trung vào người dùng thật.",
      "Mở mục Nhật ký để tra cứu lịch sử kiểm toán đầy đủ: ai đã hỏi câu gì, câu SQL thực tế nào đã chạy trên ClickHouse, kết quả kiểm duyệt và độ trễ xử lý."
    ],
    href: "/dashboard",
    cta: "Xem trang Tổng quan"
  }
];

const SAMPLE_PROMPTS = [
  {
    category: "Xác thực & Dò mật khẩu (T1110)",
    prompt: "Trong 24 giờ qua, những địa chỉ IP nào có nhiều lần đăng nhập thất bại nhất theo từng máy chủ?",
    note: "Phát hiện tấn công brute-force hoặc password spraying trên SSH và Windows."
  },
  {
    category: "Chiếm quyền tài khoản (T1078)",
    prompt: "Có IP hoặc tài khoản nào đăng nhập thành công sau nhiều lần thất bại liên tiếp không?",
    note: "Tìm dấu hiệu kẻ tấn công dò trúng mật khẩu sau chuỗi thử sai."
  },
  {
    category: "Rà quét mạng & Web (T1046)",
    prompt: "Liệt kê các IP nguồn truy cập nhiều cổng đích hoặc gây ra nhiều mã lỗi HTTP 404 nhất.",
    note: "Nhận diện hành vi dò cổng dịch vụ và quét đường dẫn ứng dụng web."
  }
];

const WORKSPACE_MODULES = [
  {
    module: "Tổng quan",
    route: "/dashboard",
    purpose: "Thẻ chỉ số, cảnh báo Cần chú ý, tín hiệu MITRE ATT&CK, biểu đồ xu hướng và sức khoẻ nguồn log.",
    access: "Xem: mọi thành viên · Vận hành & chấm điểm ML: Trưởng nhóm / Trưởng ca SOC, Quản trị viên"
  },
  {
    module: "Nạp dữ liệu",
    route: "/ingest",
    purpose: "Tải tệp log, kết nối CSDL, thiết kế và duyệt quy tắc ánh xạ YAML 3 bước có chạy thử.",
    access: "Xem nguồn & lịch sử: mọi thành viên · Nạp log / CSDL & duyệt YAML: Trưởng nhóm / Trưởng ca SOC, Quản trị viên"
  },
  {
    module: "Collectors",
    route: "/collectors",
    purpose: "Tạo lệnh cài đặt agent 1 dòng cho Windows & Linux, theo dõi trạng thái gửi log, tạm dừng hoặc gỡ máy.",
    access: "Xem: mọi thành viên · Cấp / điều khiển / gỡ máy: Trưởng nhóm / Trưởng ca SOC, Quản trị viên"
  },
  {
    module: "Điều tra",
    route: "/search",
    purpose: "Hỏi log bằng tiếng Việt, duyệt/sửa SQL ClickHouse, xem biểu đồ, phân tích MITRE và đối chiếu log gốc.",
    access: "Điều tra cá nhân: mọi thành viên · Xem phiên của thành viên: Trưởng nhóm / Trưởng ca SOC, Quản trị viên"
  },
  {
    module: "Nhật ký",
    route: "/audit",
    purpose: "Nhật ký kiểm toán bất biến ghi lại câu hỏi, SQL thực thi, phán quyết Guardrail và thời gian phản hồi.",
    access: "Mọi thành viên tổ chức"
  },
  {
    module: "Quản lý người dùng",
    route: "/users",
    purpose: "Duyệt yêu cầu xin gia nhập bằng mã tổ chức, tạo liên kết mời qua email và phân quyền vai trò.",
    access: "Chỉ Quản trị viên tổ chức (admin)"
  }
];

const DEMO_ROWS = [
  { ip: "203.0.113.45", failures: 87, target: "sshd · web-prod-01", ratio: 100 },
  { ip: "198.51.100.23", failures: 34, target: "winsec_logon · dc-01", ratio: 39 },
  { ip: "192.0.2.91", failures: 12, target: "sshd · bastion-01", ratio: 14 }
];

export default function IntroductionPage() {
  return (
    <div className="min-h-screen bg-white text-slate-900">
      <a
        href="#intro-title"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-teal-600 focus:px-4 focus:py-2.5 focus:text-sm focus:font-semibold focus:text-white"
      >
        Chuyển đến nội dung chính
      </a>

      {/* ── Thanh điều hướng đầu trang ─────────────────────────────── */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[980px] flex-wrap items-center justify-between gap-4 px-5 py-3 sm:px-6">
          <Link href="/gioi-thieu" aria-label="AI Event Search — Trang giới thiệu">
            <BrandLockup />
          </Link>

          <nav aria-label="Chính" className="flex flex-wrap items-center gap-1 sm:gap-2">
            <a
              href="#kien-truc-an-toan"
              className="inline-flex min-h-[44px] items-center rounded-full px-3 text-sm text-slate-700 transition hover:text-teal-700 hover:underline"
            >
              Tính năng &amp; An toàn
            </a>
            <a
              href="#huong-dan"
              className="inline-flex min-h-[44px] items-center rounded-full px-3 text-sm text-slate-700 transition hover:text-teal-700 hover:underline"
            >
              Hướng dẫn sử dụng
            </a>
            <a
              href="#tham-chieu"
              className="hidden min-h-[44px] items-center rounded-full px-3 text-sm text-slate-700 transition hover:text-teal-700 hover:underline md:inline-flex"
            >
              Chức năng &amp; Phân quyền
            </a>
            <Link
              href="/login"
              className="inline-flex min-h-[44px] items-center rounded-full border border-slate-300 px-5 text-sm font-semibold text-slate-900 transition hover:bg-slate-100"
            >
              Đăng nhập
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex min-h-[44px] items-center rounded-full bg-teal-600 px-5 text-sm font-semibold text-white transition hover:bg-teal-700"
            >
              Mở ứng dụng
            </Link>
          </nav>
        </div>
      </header>

      <main>
        {/* ── Hero ───────────────────────────────────────────────────── */}
        <section className="mx-auto grid max-w-[980px] items-center gap-10 px-5 py-14 sm:px-6 sm:py-20 lg:grid-cols-[1.08fr_0.92fr] lg:gap-12">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-teal-700">
              Trợ lý điều tra an ninh mạng đa tác tử
            </p>
            <h1
              id="intro-title"
              tabIndex={-1}
              className="mt-3 font-display text-[36px] font-semibold leading-[1.08] tracking-apple-tight text-slate-950 sm:text-[48px] focus:outline-none"
            >
              Tra cứu và điều tra log SOC bằng tiếng Việt.
            </h1>
            <p className="mt-5 text-[17px] leading-relaxed text-slate-600">
              AI Event Search chuyển câu hỏi tiếng Việt thành truy vấn SQL ClickHouse đã qua kiểm duyệt, đối chiếu kỹ thuật tấn công MITRE ATT&amp;CK và giữ toàn bộ dòng log gốc cách ly khỏi mô hình ngôn ngữ.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3.5">
              <a
                href="#huong-dan"
                className="inline-flex min-h-[44px] items-center rounded-full bg-teal-600 px-6 text-[15px] font-semibold text-white transition hover:bg-teal-700"
              >
                Xem hướng dẫn 5 bước
              </a>
              <Link
                href="/login"
                className="inline-flex min-h-[44px] items-center rounded-full border border-slate-300 bg-white px-6 text-[15px] font-semibold text-slate-900 transition hover:bg-slate-100"
              >
                Đăng nhập vào tổ chức
              </Link>
            </div>

            <dl className="mt-10 grid grid-cols-3 gap-4 border-t border-slate-200 pt-6">
              <div>
                <dt className="text-xs text-slate-500">Bảo vệ quyền riêng tư</dt>
                <dd className="mt-1 font-display text-lg font-semibold text-slate-950">0 dòng thô</dd>
                <dd className="text-xs text-slate-500">gửi tới LLM</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Kiểm soát thực thi</dt>
                <dd className="mt-1 font-display text-lg font-semibold text-slate-950">100% duyệt</dd>
                <dd className="text-xs text-slate-500">trước khi chạy SQL</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Thu thập liên tục</dt>
                <dd className="mt-1 font-display text-lg font-semibold text-slate-950">Win &amp; Linux</dd>
                <dd className="text-xs text-slate-500">cài đặt 1 dòng lệnh</dd>
              </div>
            </dl>
          </div>

          <figure className="rounded-[28px] bg-slate-100 p-5 sm:p-7">
            <figcaption className="mb-3 flex items-center justify-between gap-2 text-xs font-semibold text-slate-500">
              <span>Minh hoạ luồng điều tra</span>
              <span className="rounded-full bg-white px-2.5 py-1 text-[11px] text-slate-700">Dữ liệu giả lập</span>
            </figcaption>

            <div className="rounded-2xl bg-white p-4">
              <div className="text-xs font-semibold text-teal-700">Câu hỏi của chuyên viên SOC</div>
              <p className="mt-1 text-[15px] font-medium text-slate-950">
                “Trong 24 giờ qua, IP nào đăng nhập thất bại nhiều nhất?”
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5 text-[11px] font-medium">
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">✓ Chỉ đọc (SELECT)</span>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">✓ Khóa tenant_id</span>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">✓ Chỉ trả số tổng hợp</span>
              </div>
            </div>

            <div className="mt-3 rounded-2xl bg-white p-4">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span className="font-semibold text-slate-800">Kết quả sau khi bấm Duyệt và chạy</span>
                <span className="font-mono">MITRE · T1110</span>
              </div>
              <table className="mt-3 w-full text-left text-sm">
                <caption className="sr-only">Ví dụ kết quả các IP đăng nhập thất bại nhiều nhất</caption>
                <thead className="text-xs text-slate-500">
                  <tr>
                    <th scope="col" className="pb-2 font-medium">IP nguồn</th>
                    <th scope="col" className="pb-2 text-right font-medium">Thất bại</th>
                  </tr>
                </thead>
                <tbody>
                  {DEMO_ROWS.map((row) => (
                    <tr key={row.ip} className="border-t border-slate-200">
                      <th scope="row" className="py-2.5 pr-3 font-normal">
                        <div className="font-mono text-[13px] font-medium text-slate-900">{row.ip}</div>
                        <div className="text-xs text-slate-500">{row.target}</div>
                        <span
                          aria-hidden="true"
                          className="mt-1.5 block h-1 rounded-full bg-teal-600"
                          style={{ width: `${row.ratio}%` }}
                        />
                      </th>
                      <td className="py-2.5 text-right font-mono text-sm font-semibold tabular-nums text-slate-950">
                        {row.failures}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </figure>
        </section>

        {/* ── Kiến trúc & Điểm khác biệt ─────────────────────────────── */}
        <section id="kien-truc-an-toan" className="bg-slate-100 py-16 sm:py-20">
          <div className="mx-auto max-w-[980px] px-5 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-teal-700">
                Kiến trúc &amp; An toàn
              </p>
              <h2 className="mt-2 font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950 sm:text-[36px]">
                Thiết kế cho môi trường giám sát an ninh thực tế.
              </h2>
              <p className="mt-3 text-[16px] leading-relaxed text-slate-600">
                Mọi giới hạn an toàn đều được cưỡng chế bằng kiến trúc cơ sở dữ liệu và bộ biên dịch tất định, không dựa vào lời dặn trong câu nhắc AI.
              </p>
            </div>

            <ul role="list" className="mt-10 grid gap-5 sm:grid-cols-2">
              {PILLARS.map((item) => (
                <li key={item.title} className="rounded-[24px] bg-white p-6 sm:p-7">
                  <div className="text-xs font-semibold text-teal-700">{item.badge}</div>
                  <h3 className="mt-2 font-display text-[19px] font-semibold leading-snug text-slate-950">
                    {item.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-slate-600">{item.body}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* ── Hướng dẫn sử dụng từng bước ────────────────────────────── */}
        <section id="huong-dan" className="bg-white py-16 sm:py-20">
          <div className="mx-auto max-w-[980px] px-5 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-teal-700">
                Hướng dẫn sử dụng
              </p>
              <h2 className="mt-2 font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950 sm:text-[36px]">
                Quy trình 5 bước từ lúc đăng nhập đến khi kết luận điều tra.
              </h2>
              <p className="mt-3 text-[16px] leading-relaxed text-slate-600">
                Nếu tổ chức của bạn đã cấu hình sẵn nguồn dữ liệu hoặc Collector, bạn có thể chuyển thẳng tới Bước 4 để đặt câu hỏi điều tra ngay.
              </p>
            </div>

            <ol role="list" className="mt-10 divide-y divide-slate-200 border-t border-slate-200">
              {GUIDE_STEPS.map((item, idx) => (
                <li key={item.title} className="grid gap-6 py-8 md:grid-cols-[220px_1fr]">
                  <div>
                    <span className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700">
                      <span
                        aria-hidden="true"
                        className="flex h-7 w-7 items-center justify-center rounded-full bg-teal-50 font-mono text-xs font-semibold text-teal-700"
                      >
                        {idx + 1}
                      </span>
                      {item.step}
                    </span>
                    <h3 className="mt-2.5 font-display text-[20px] font-semibold leading-snug text-slate-950">
                      {item.title}
                    </h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-slate-500">{item.summary}</p>
                  </div>

                  <div className="space-y-3">
                    <ul role="list" className="space-y-2.5 text-[15px] leading-relaxed text-slate-700">
                      {item.details.map((line) => (
                        <li key={line} className="flex items-start gap-2.5">
                          <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600" />
                          <span>{line}</span>
                        </li>
                      ))}
                    </ul>
                    <div className="pt-1">
                      <Link
                        href={item.href}
                        className="inline-flex min-h-[44px] items-center text-sm font-semibold text-teal-700 hover:underline"
                      >
                        {item.cta} →
                      </Link>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ── Câu hỏi mẫu gợi ý khi điều tra ─────────────────────────── */}
        <section id="cau-hoi-mau" className="bg-slate-100 py-16 sm:py-20">
          <div className="mx-auto max-w-[980px] px-5 sm:px-6">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="max-w-2xl">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-teal-700">
                  Gợi ý thực hành
                </p>
                <h2 className="mt-2 font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950 sm:text-[32px]">
                  Một số câu hỏi điều tra mẫu bạn có thể thử ngay.
                </h2>
              </div>
              <Link
                href="/search"
                className="inline-flex min-h-[44px] items-center rounded-full bg-teal-600 px-5 text-sm font-semibold text-white transition hover:bg-teal-700"
              >
                Thử trong trang Điều tra
              </Link>
            </div>

            <ul role="list" className="mt-8 grid gap-4 md:grid-cols-3">
              {SAMPLE_PROMPTS.map((item) => (
                <li key={item.category} className="flex flex-col justify-between rounded-[24px] bg-white p-6">
                  <div>
                    <div className="text-xs font-semibold text-teal-700">{item.category}</div>
                    <p className="mt-2.5 text-[15px] font-medium leading-snug text-slate-950">
                      “{item.prompt}”
                    </p>
                  </div>
                  <p className="mt-4 border-t border-slate-200 pt-3 text-xs leading-relaxed text-slate-500">
                    {item.note}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* ── Bảng tham chiếu chức năng & phân quyền ─────────────────── */}
        <section id="tham-chieu" className="bg-white py-16 sm:py-20">
          <div className="mx-auto max-w-[980px] px-5 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-teal-700">
                Bản đồ không gian làm việc
              </p>
              <h2 className="mt-2 font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950 sm:text-[32px]">
                Các trang chức năng và quyền truy cập theo vai trò.
              </h2>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-labelledby="workspace-modules-caption"
              className="table-region mt-8 rounded-[24px] border border-slate-200 bg-white"
            >
              <table
                style={{
                  "--label-2": '"Đường dẫn"',
                  "--label-3": '"Công dụng chính"',
                  "--label-4": '"Quyền truy cập"'
                }}
              >
                <caption id="workspace-modules-caption" className="sr-only">
                  Danh sách các phân hệ trong AI Event Search và phân quyền theo vai trò
                </caption>
                <thead className="bg-slate-100 text-left text-xs font-semibold text-slate-600">
                  <tr>
                    <th scope="col" className="px-5 py-3.5">Phân hệ</th>
                    <th scope="col" className="px-5 py-3.5">Đường dẫn</th>
                    <th scope="col" className="px-5 py-3.5">Công dụng chính</th>
                    <th scope="col" className="px-5 py-3.5">Quyền truy cập</th>
                  </tr>
                </thead>
                <tbody className="text-sm text-slate-700">
                  {WORKSPACE_MODULES.map((row) => (
                    <tr key={row.route} className="border-t border-slate-200">
                      <th scope="row" className="px-5 py-4 text-left font-semibold text-slate-950">
                        <Link href={row.route} className="hover:text-teal-700 hover:underline">
                          {row.module}
                        </Link>
                      </th>
                      <td className="px-5 py-4 font-mono text-xs text-slate-500">{row.route}</td>
                      <td className="px-5 py-4 leading-relaxed">{row.purpose}</td>
                      <td className="px-5 py-4 text-xs font-medium text-slate-600">{row.access}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </main>

      {/* ── Chân trang ─────────────────────────────────────────────── */}
      <footer className="border-t border-slate-200 bg-slate-100 py-10 text-xs text-slate-500">
        <div className="mx-auto flex max-w-[980px] flex-wrap items-center justify-between gap-4 px-5 sm:px-6">
          <div>
            <span className="font-semibold text-slate-800">AI Event Search</span> · Nền tảng hỗ trợ truy vấn và điều tra sự kiện an ninh mạng SOC.
          </div>
          <nav aria-label="Liên kết nhanh chân trang" className="flex flex-wrap items-center gap-5">
            <Link href="/login" className="hover:text-slate-900 hover:underline">Đăng nhập</Link>
            <Link href="/dashboard" className="hover:text-slate-900 hover:underline">Tổng quan</Link>
            <Link href="/collectors" className="hover:text-slate-900 hover:underline">Collectors</Link>
            <Link href="/ingest" className="hover:text-slate-900 hover:underline">Nạp dữ liệu</Link>
            <Link href="/search" className="hover:text-slate-900 hover:underline">Điều tra</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
