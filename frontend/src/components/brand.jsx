/**
 * Thương hiệu AI Event Search — dùng chung cho thanh bên và trang đăng nhập.
 *
 * Biểu tượng: dải ruy-băng chữ "A" kèm ngôi sao, cắt từ
 * public/image/indentity/Futuristic Blue Ribbon A Logo.png thành ô vuông
 * (public/brand/logo-mark*.png; favicon ở src/app/icon.png, apple-icon.png).
 * Ảnh gốc nền đen; bản dùng ở đây đã tách thành nền TRONG SUỐT (độ trong =
 * độ sáng điểm ảnh, màu chia lại theo độ sáng để giữ sắc xanh) nên đặt thẳng
 * trên nền trắng. Riêng apple-icon.png là nền trắng đặc vì iOS tô đen vùng
 * trong suốt.
 *
 * Tên bằng chữ thật (không dùng ảnh wordmark): chữ trong ảnh gốc gần như chìm
 * vào nền đen, và chữ thật thì sắc nét ở mọi cỡ.
 */

export function BrandMark({ size = 40 }) {
  const src = size > 96 ? "/brand/logo-mark.png" : "/brand/logo-mark-192.png";
  return (
    <span className="inline-flex shrink-0" style={{ width: size, height: size }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" width={size} height={size} decoding="async" className="h-full w-full" />
    </span>
  );
}

/** Logo ngang: biểu tượng + tên + dòng phụ. Dùng ở thanh bên. */
export function BrandLockup() {
  return (
    <div className="flex items-center gap-3">
      <BrandMark size={40} />
      <div className="min-w-0 leading-tight">
        <div className="font-display text-[17px] font-semibold tracking-apple-tight text-slate-950">
          AI Event Search
        </div>
        <div className="text-xs text-slate-500">Nền tảng điều tra SOC</div>
      </div>
    </div>
  );
}
