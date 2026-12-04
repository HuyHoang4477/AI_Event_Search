import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import HomeClient from "./home-client";

/**
 * Trang chủ - Server Component kiểm tra phiên làm việc ngay tại server.
 * Nếu chưa đăng nhập, chuyển hướng tức thì (HTTP 307) về /gioi-thieu mà không
 * render bất kỳ mã HTML nào ra trình duyệt, loại bỏ hoàn toàn hiện tượng chớp nháy (flash).
 */
export default async function HomePage() {
  const cookieStore = await cookies();
  const session = cookieStore.get("aes_session");

  if (!session?.value) {
    redirect("/gioi-thieu");
  }

  return <HomeClient />;
}
