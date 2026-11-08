/**
 * Bản lưu trang Tổng quan trong localStorage, để tải lại trang (F5) thấy số
 * liệu NGAY rồi cập nhật ngầm, thay vì trang trống một nhịp.
 *
 * An toàn dữ liệu — đây là dữ liệu của khách hàng, nên:
 *   - khoá có tenant + user + khoảng giờ + trường top (người khác dùng chung
 *     trình duyệt không đọc nhầm bản của người trước);
 *   - KHÔNG lưu `recent` (chứa dòng log thô); chỉ lưu số liệu tổng hợp;
 *   - bản quá 24 giờ bị bỏ;
 *   - xoá sạch khi đăng xuất hoặc gặp 401 (xoaDash).
 * Mọi truy cập bọc try/catch: chế độ riêng tư hay bị chặn lưu trữ thì trang vẫn
 * chạy bình thường, chỉ không có bản lưu.
 */
const PREFIX = "aes:dash:v1:";
const MAX_AGE_MS = 24 * 3600 * 1000;

export function docDash(key) {
  try {
    const raw = window.localStorage.getItem(PREFIX + key);
    if (!raw) return null;
    const { t, d } = JSON.parse(raw);
    if (!d || Date.now() - t > MAX_AGE_MS) return null;
    return d;
  } catch {
    return null;
  }
}

export function luuDash(key, data) {
  try {
    // eslint-disable-next-line no-unused-vars
    const { recent, ...tongHop } = data;
    window.localStorage.setItem(
      PREFIX + key,
      JSON.stringify({ t: Date.now(), d: tongHop })
    );
  } catch {
    /* đầy bộ nhớ hoặc bị chặn: bỏ qua */
  }
}

export function xoaDash() {
  try {
    const ls = window.localStorage;
    for (const k of Object.keys(ls)) {
      if (k.startsWith(PREFIX)) ls.removeItem(k);
    }
  } catch {
    /* bỏ qua */
  }
}
