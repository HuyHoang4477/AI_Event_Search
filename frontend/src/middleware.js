import { NextResponse } from "next/server";

export function middleware(request) {
  const { pathname } = request.nextUrl;

  // Cho phép truy cập trang login, tài nguyên tĩnh, font, ảnh, api
  if (
    pathname.startsWith("/login") ||
    pathname.startsWith("/_next") ||
    pathname.startsWith("/api") ||
    pathname.includes(".")
  ) {
    return NextResponse.next();
  }

  // Nếu chưa có cookie phiên làm việc, chuyển hướng ngay lập tức về /login
  const session = request.cookies.get("aes_session");
  if (!session?.value) {
    const loginUrl = new URL("/login", request.url);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    /*
     * Áp dụng cho mọi đường dẫn ngoại trừ api, _next/static, _next/image, favicon.ico
     */
    "/((?!api|_next/static|_next/image|favicon.ico).*)",
  ],
};

