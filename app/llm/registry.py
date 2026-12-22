"""Khởi tạo nhà cung cấp từ cấu hình.

Đây là nơi duy nhất trong hệ thống biết tên các nhà cung cấp cụ thể. Mọi chỗ
khác chỉ làm việc với giao diện `LLMProvider`.
"""

from __future__ import annotations

from functools import lru_cache

from app.config import Settings, settings as default_settings
from app.llm.base import LLMProvider, LLMUnavailable

# Endpoint tuong thich OpenAI cua cac nha cung cap khac. Nho vay mot lop
# OpenAICompatProvider phu duoc ca thi truong.
KNOWN_BASE_URLS = {
    "deepseek": "https://api.deepseek.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    # 127.0.0.1 chu KHONG phai localhost. Tren Windows, `localhost` phan giai
    # ra ::1 (IPv6) truoc, ma Ollama chi lang nghe tren IPv4 — moi lan goi se
    # cho het connect_timeout roi moi lui ve IPv4. Da do duoc dung hien tuong
    # nay voi PostgreSQL: 127.0.0.1 = 44ms, localhost = 10.070ms.
    # Voi LLM thi no con te hon vi moi luot goi cong cu la mot ket noi moi.
    "ollama": "http://127.0.0.1:11434/v1",
    # Ollama Cloud: chay tren may chu cua ho, xac thuc bang API key. Dung khi
    # may khong du RAM cho model local. Cung mot lop OpenAICompatProvider —
    # chi khac base_url va co them api_key.
    #
    # LUU Y CHO BAO CAO: day KHONG con la "chay local" nua. Neu bao cao noi
    # "mo hinh chay tren may, du lieu khong roi khoi he thong" thi phai dung
    # `ollama` (local), khong phai `ollama_cloud`. Dung nham la mot cau sai su
    # that trong phan quan trong nhat cua de tai.
    "ollama_cloud": "https://ollama.com/v1",
    "viettelai": "https://viettelai.vn/model-as-a-service/v1",
    "vllm": "http://127.0.0.1:8000/v1",
}

# Model mac dinh cho tung nha cung cap, de khoi phai nho ten chinh xac.
DEFAULT_MODELS = {
    # deepseek-flash la V4.1 Flash (nhanh, re); deepseek-v4-pro manh hon, cham
    # va dat hon. Data Agent dung flash la du — no dien mot phieu JSON chu khong
    # phai giai toan. (deepseek-chat / deepseek-reasoner la ten cu.)
    "deepseek": "deepseek-flash",
    "viettelai": "VAI-1.3",
    "ollama": "qwen2.5:7b-instruct",
}

# Nha cung cap nao KHONG ho tro che do strict cua OpenAI. Biet truoc thi khong
# phi mot vong goi de phat hien.
# DeepSeek ho tro response_format json_object (JSON_MODE) nhung KHONG ho tro
# json_schema che do strict. Biet truoc thi khong phi mot vong goi de phat hien.
NO_STRICT_SCHEMA = {"deepseek", "gemini", "ollama", "ollama_cloud", "groq", "viettelai"}


def build_provider(cfg: Settings | None = None,
                   model: str | None = None,
                   kind: str | None = None) -> LLMProvider:
    """Dung mot nha cung cap.

    `kind` cho phep NGUOI DUNG chon nha cung cap tren giao dien thay vi phai
    sua .env rồi khoi dong lai. Khoa thi KHONG do nguoi dung nhap: he thong tu
    tra `cfg.key_for(kind)` trong .env.

    Vi sao khong cho truyen base_url tu ngoai vao: do la mot duong SSRF thang
    bang — nguoi dung tro he thong sang may chu cua ho va doc duoc moi prompt,
    trong do co ca danh muc cot va so lieu tong hop. Chi nhung `kind` trong
    danh sach duoi day moi chay duoc, va base_url luon lay tu KNOWN_BASE_URLS.
    """
    cfg = cfg or default_settings
    kind = (kind or cfg.llm_provider or "").strip().lower()
    model = model or cfg.llm_model or DEFAULT_MODELS.get(kind, "")

    if not model:
        raise LLMUnavailable(
            "chua cau hinh LLM_MODEL. Dat bien moi truong LLM_MODEL, "
            "hoac them vao file .env")

    api_key = cfg.key_for(kind)

    if kind == "anthropic":
        from app.llm.openai_compat import AnthropicProvider
        return AnthropicProvider(model=model, api_key=api_key)

    if kind in {"openai_compat", "openai", "deepseek", "gemini", "groq",
                "ollama_cloud", "viettelai",
                "ollama", "vllm"}:
        from app.llm.openai_compat import OpenAICompatProvider
        # base_url tu .env chi duoc dung cho nha cung cap MAC DINH. Nguoi dung
        # chon mot nha cung cap khac thi phai lay base_url chinh chu cua no,
        # khong phai base_url cua nha cung cap dang cau hinh san.
        macdinh = kind == (cfg.llm_provider or "").strip().lower()
        base_url = (cfg.llm_base_url if macdinh else None) \
            or KNOWN_BASE_URLS.get(kind)
        return OpenAICompatProvider(
            model=model,
            api_key=api_key,
            base_url=base_url,
            strict_schema=(kind not in NO_STRICT_SCHEMA),
        )

    if kind == "fake":
        from app.llm.fake import FakeProvider
        return FakeProvider(responses=[], model=model)

    raise LLMUnavailable(
        f"khong biet nha cung cap '{kind}'. Cac gia tri hop le: "
        f"openai_compat, openai, anthropic, deepseek, gemini, groq, viettelai, "
        f"ollama (chay local), ollama_cloud (co API key), vllm, fake")


@lru_cache
def get_provider() -> LLMProvider:
    return build_provider()


def provider_info(p: LLMProvider) -> dict:
    """Thong tin hien tren badge cua giao dien (GET /api/meta/provider)."""
    from app.config import LOCAL_PROVIDERS

    url = getattr(p, "base_url", None) or ""
    tren_may = (p.name in LOCAL_PROVIDERS
                or url.startswith(("http://127.0.0.1", "http://localhost")))
    return {
        "provider": p.name,
        "model": p.model,
        "structured_mode": p.supported_modes[0].value if p.supported_modes else None,
        "tool_mode": getattr(p, "tool_mode", None) and p.tool_mode.value,
        # Hỏi thẳng hệ thống được: prompt đang đi ra ngoài hay ở lại trên máy.
        # Kiểm bằng ĐỊA CHỈ THẬT chứ không bằng tên nhà cung cấp — trỏ
        # `llm_base_url` sang một máy khác thì tên vẫn là "ollama" nhưng dữ
        # liệu đã rời khỏi máy rồi.
        "local": tren_may,
    }


# ══════════════════════════════════════════════════════════════════════
# Danh muc cho nguoi dung chon
# ══════════════════════════════════════════════════════════════════════

# Goi y model cho tung nha cung cap. Chi la GOI Y hien trong hop chon — nguoi
# dung van go duoc ten model khac, vi danh sach model cua moi hang doi lien
# tuc va ghi cung o day thi thang nao cung cu.
GOI_Y_MODEL = {
    "deepseek": ["deepseek-flash", "deepseek-v4-pro"],
    "openai": ["gpt-4o-mini", "gpt-4o"],
    "anthropic": ["claude-sonnet-5", "claude-haiku-4-5-20251001"],
    "gemini": ["gemini-3.5-flash-lite", "gemini-2.0-flash", "gemini-2.0-pro"],
    "groq": ["llama-3.3-70b-versatile"],
    "ollama": ["qwen2.5:7b-instruct", "llama3.1:8b"],
    "ollama_cloud": ["gpt-oss:20b", "gemma4:31b"],
    "viettelai": ["VAI-1.3"],
    "vllm": [],
}

NHAN = {
    "deepseek": "DeepSeek",
    "viettelai": "Viettel AI",
    "openai": "OpenAI",
    "anthropic": "Anthropic Claude",
    "gemini": "Google Gemini",
    "groq": "Groq",
    "ollama": "Ollama (chạy trên máy)",
    "ollama_cloud": "Ollama Cloud",
    "vllm": "vLLM (chạy trên máy)",
}


THU_TU = ("deepseek", "viettelai", "openai", "anthropic", "gemini", "groq",
          "ollama", "ollama_cloud", "vllm")


def _kha_dung(kind: str, cfg: Settings) -> tuple[bool, str, str]:
    """Nha cung cap nay dung duoc chua — kem hai loi giai thich cho HAI NGUOI.

    Nguoi dung he thong nay la chuyen vien SOC. Ho khong biet `.env` la gi, va
    khong nen biet — do la viec cua nguoi van hanh. Bao ho "chua co
    DEEPSEEK_API_KEY trong .env" la day mot viec khong phai cua ho sang cho ho,
    bang mot thuat ngu ho khong co ngu canh de hieu.

    Nen tach hai:
      `reason`      — cho chuyen vien doc: noi TRANG THAI va phai hoi ai.
      `admin_hint`  — cho nguoi van hanh: ten bien cu the can them.

    Ten bien khong phai bi mat (no nam trong .env.example da commit), nen tach
    la de DOC DE, khong phai de giau.
    """
    from app.config import LOCAL_PROVIDERS

    if kind in LOCAL_PROVIDERS:
        return True, "", ""
    if cfg.key_for(kind):
        return True, "", ""
    return (False,
            "Chưa được bật trên hệ thống này — liên hệ người quản trị",
            f"{kind.upper()}_API_KEY")


def liet_ke(cfg: Settings | None = None) -> list[dict]:
    """Danh muc nha cung cap cho giao dien.

    KHONG BAO GIO tra ve gia tri khoa — chi tra ve `available: true/false`.
    Mot endpoint tien tay tra ca khoa ra cho giao dien la cach lam ro ri khoa
    pho bien nhat, va no khong bao gio bao loi.
    """
    from app.config import LOCAL_PROVIDERS

    cfg = cfg or default_settings
    hien_tai = (cfg.llm_provider or "").strip().lower()
    out = []
    for kind in THU_TU:
        tren_may = kind in LOCAL_PROVIDERS
        ok, vi_sao, goi_y = _kha_dung(kind, cfg)
        out.append({
            "kind": kind,
            "label": NHAN.get(kind, kind),
            "models": GOI_Y_MODEL.get(kind, []),
            "default_model": DEFAULT_MODELS.get(kind)
            or (GOI_Y_MODEL.get(kind) or [None])[0],
            # `local` co hau qua that: chi khi no True thi cau "du lieu khong
            # roi khoi he thong" moi dung. Giao dien phai noi ro dieu nay.
            "local": tren_may,
            "available": ok,
            "reason": vi_sao,          # cho chuyên viên đọc
            "admin_hint": goi_y,       # cho người vận hành
            "dang_dung": kind == hien_tai,
        })
    return out


def liet_ke_model(cfg: Settings | None = None) -> list[dict]:
    """Danh sach PHANG tung model mot, moi model mot dong.

    Khac `liet_ke()` o cho nay: kia gom theo nha cung cap, day la danh sach
    de chon thang. Giao dien nao muon mot hop chon duy nhat thi dung ham nay;
    muon gom nhom thi dung ham kia. Ca hai doc cung mot nguon, nen khong lech
    nhau duoc.

    `available: false` khi chua co khoa cho nha cung cap cua model do. Model
    van HIEN RA chu khong bi an di — an di thi nguoi dung khong biet he thong
    ho tro model do va co the yeu cau bat len.
    """
    from app.config import LOCAL_PROVIDERS

    cfg = cfg or default_settings
    hien_tai_kind = (cfg.llm_provider or "").strip().lower()
    hien_tai_model = (cfg.llm_model or "").strip()

    out = []
    for kind in THU_TU:
        ok, vi_sao, goi_y = _kha_dung(kind, cfg)
        models = list(GOI_Y_MODEL.get(kind, []))
        # Model dat trong .env co the khong nam trong danh sach goi y — van
        # phai hien, vi no chinh la model he thong dang chay.
        if kind == hien_tai_kind and hien_tai_model and hien_tai_model not in models:
            models.insert(0, hien_tai_model)
        for m in models:
            out.append({
                "id": f"{kind}:{m}",
                "provider": kind,
                "provider_label": NHAN.get(kind, kind),
                "model": m,
                "label": f"{NHAN.get(kind, kind)} · {m}",
                "local": kind in LOCAL_PROVIDERS,
                "available": ok,
                "reason": vi_sao,          # cho chuyên viên đọc
                "admin_hint": goi_y,       # cho người vận hành
                "is_default": kind == hien_tai_kind and m == hien_tai_model,
            })
    return out
