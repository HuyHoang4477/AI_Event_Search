"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import {
  analyzeFile,
  ingestImpact,
  buildYaml,
  commitIngest,
  dbImport,
  dbPreview,
  dryRun,
  downloadSample,
  listSamples,
  getTemplate,
  listIngestJobs,
  listSources,
  sourcesHealth,
  listTemplates,
  mappingColumns,
  me,
  inferPattern,
  previewFields,
  proposeMapping,
  saveTemplate
} from "@/lib/api/chat";
import { isLeadOrAdmin } from "@/lib/roles";
import { TokenUsage } from "@/components/token-usage";
import { DbForm } from "@/components/ingest/db-form";
import { DeriveEditor, blankStep, toApiSteps } from "@/components/ingest/derive-editor";
import { MappingTable, toBuildFields } from "@/components/ingest/mapping-table";

/**
 * Nạp dữ liệu — ba bước.
 *
 *   1. Chọn file   -> hệ thống tự dò định dạng và đoán ánh xạ
 *   2. Ánh xạ      -> bảng hai cột; AI gợi ý phần còn lại; YAML là nâng cao
 *   3. Xem trước   -> chạy thử rồi mới ghi
 *
 * Bước 2 mới là phần khó, nên mọi thứ khác phải nhường chỗ cho nó.
 */

const BUOC = ["Chọn nguồn", "Ánh xạ trường", "Xem trước & nạp"];


function MauCoSan({ mau, onChon }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <h3 className="font-semibold text-slate-500 text-xs">
        Mẫu có sẵn
      </h3>
      <p className="mt-1 text-[11px] text-slate-500">
        Quy tắc lưu lâu dài, dùng lại cho nhiều nguồn cùng định dạng.
      </p>
      <div className="mt-2 space-y-1">
        {(mau.data ?? []).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onChon(t.id)}
            className="block w-full rounded-lg px-2 py-1.5 text-left transition hover:bg-slate-50"
          >
            <div className="flex items-center gap-1.5">
              <span className="truncate text-[12px] font-medium text-slate-800">
                {t.name}
              </span>
              {t.builtin && (
                <span className="shrink-0 rounded bg-slate-100 px-1 text-[9px] text-slate-500">
                  dựng sẵn
                </span>
              )}
            </div>
            <div className="line-clamp-2 text-[10px] text-slate-500">
              {t.description}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

function ThanhBuoc({ buoc }) {
  return (
    <ol className="flex flex-wrap items-center gap-2 text-[12px]">
      {BUOC.map((t, i) => (
        <li key={t} className="flex items-center gap-2">
          <span
            className={
              "flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-semibold " +
              (i < buoc ? "bg-emerald-100 text-emerald-700"
                : i === buoc ? "bg-teal-600 text-white"
                  : "bg-slate-100 text-slate-500")
            }
          >
            {i < buoc ? "✓" : i + 1}
          </span>
          <span className={i === buoc ? "font-medium text-slate-900" : "text-slate-500"}>
            {t}
          </span>
          {i < BUOC.length - 1 && <span className="text-slate-300">—</span>}
        </li>
      ))}
    </ol>
  );
}

/**
 * Điền sẵn bảng ánh xạ từ gợi ý theo luật của bước dò.
 *
 * ĐÃ VẤP hai lần ở đây:
 *  - `parse` từng bị gán cứng "iso8601" -> syslog "Mar  7 03:12:41" không đọc
 *    được, cả file ra timestamp rỗng. Nay dùng định dạng máy chủ đoán từ giá
 *    trị mẫu (`time_format`), không có thì "auto".
 *  - Hai trường cùng được gợi ý một cột (FortiGate `date` và `time` đều ->
 *    timestamp) -> build-yaml báo "cột đích bị ánh xạ nhiều lần". Nay mỗi cột
 *    chỉ điền cho trường ĐẦU TIÊN.
 */
/** Bước derive ban đầu: phần đuôi có k=v mà bước dò đã nhận ra. */
/** Chấm sức khoẻ nguồn: xanh ổn · vàng cảnh báo · đỏ nghiêm trọng · xám đang học. */
function HuyHieuSucKhoe({ h }) {
  if (!h) return <span className="inline-block h-2 w-2 rounded-full bg-slate-200" />;
  const mau = { ok: "bg-emerald-500", warn: "bg-amber-500", critical: "bg-rose-600",
                learning: "bg-slate-300" }[h.status] ?? "bg-slate-200";
  const nhan = { ok: "Ổn định so với các lần nạp trước",
                 warn: "Có dấu hiệu khác thường",
                 critical: "Nghiêm trọng — xem chi tiết bên dưới",
                 learning: `Đang học mức bình thường (${h.jobs_seen} lần nạp)` }[h.status];
  return <span title={nhan} className={`inline-block h-2 w-2 rounded-full ${mau}`} />;
}

function trangThaiJob(j) {
  const started = j.started_at ? new Date(j.started_at).getTime() : 0;
  const stale = j.status === "running" && started > 0 && Date.now() - started > 15 * 60 * 1000;
  if (stale) return { label: "Có thể đã gián đoạn", cls: "bg-amber-100 text-amber-800" };
  if (j.status === "running") return { label: "Đang chạy", cls: "bg-sky-100 text-sky-800" };
  if (j.status !== "success") return { label: "Nạp không thành công", cls: "bg-rose-100 text-rose-800" };
  if ((j.rows_unparsed ?? 0) > 0) {
    return { label: `Đã nạp một phần · bỏ ${j.rows_unparsed} dòng`, cls: "bg-amber-100 text-amber-800" };
  }
  if ((j.quality_failed ?? 0) > 0) {
    return { label: "Đã nạp · có kiểm tra cần xem", cls: "bg-amber-100 text-amber-800" };
  }
  return { label: "Hoàn tất", cls: "bg-emerald-100 text-emerald-800" };
}

function gioNap(iso) {
  return iso ? new Date(iso).toLocaleString("vi-VN") : "chưa có thời gian kết thúc";
}

function deriveBanDau(d) {
  return d?.derive_kv_from ? [{ ...blankStep(d.derive_kv_from), op: "kv" }] : [];
}

/**
 * Sau khi đổi cách bóc: giữ ánh xạ người dùng đã chọn cho trường còn tồn tại,
 * điền gợi ý cho trường MỚI nếu cột đích chưa ai dùng.
 */
function gopAnhXa(cu, fields) {
  const con = new Set((fields ?? []).map((f) => f.name));
  const m = Object.fromEntries(Object.entries(cu).filter(([k]) => con.has(k)));
  const daDung = new Set(Object.values(m).map((v) => v?.target).filter(Boolean));
  for (const [k, v] of Object.entries(dienSanAnhXa(fields))) {
    if (!m[k] && !daDung.has(v.target)) {
      m[k] = v;
      daDung.add(v.target);
    }
  }
  return m;
}

function dienSanAnhXa(fields) {
  const m = {};
  const daDung = new Set();
  for (const f of fields ?? []) {
    const t = f.suggested_column;
    if (!t || daDung.has(t)) continue;
    daDung.add(t);
    m[f.name] = {
      target: t,
      parse: t === "timestamp" || t === "event_end"
        ? (f.time_format || "auto") : undefined
    };
  }
  return m;
}

export default function IngestPage() {
  const [lanNap, setLanNap] = useState(0);
  return <IngestForm key={lanNap} onNapTiep={() => setLanNap((v) => v + 1)} />;
}

function IngestForm({ onNapTiep }) {
  const [buoc, setBuoc] = useState(0);
  // "file" hoac "db". Ba buoc sau GIONG HET nhau — chi khac nguon lay du lieu,
  // nen khong tach thanh hai man hinh.
  const [nguonVao, setNguonVao] = useState("file");
  const [dbCfg, setDbCfg] = useState(null);
  const [file, setFile] = useState(null);
  const [dangKeo, setDangKeo] = useState(false);
  const [loiFile, setLoiFile] = useState("");
  const [sourceKey, setSourceKey] = useState("");
  const [phanTich, setPhanTich] = useState(null);
  const [mapping, setMapping] = useState({});
  const [deXuat, setDeXuat] = useState(null);
  const [yaml, setYaml] = useState("");
  const [moYaml, setMoYaml] = useState(false);
  const [guiMau, setGuiMau] = useState(true);
  const [ketQuaThu, setKetQuaThu] = useState(null);
  const [cheDo, setCheDo] = useState("replace");
  const [tacDong, setTacDong] = useState(null);
  const [ketQuaNap, setKetQuaNap] = useState(null);
  const [derive, setDerive] = useState([]);           // bước derive trên giao diện
  const [deriveDoi, setDeriveDoi] = useState(false);  // có thay đổi chưa "Áp dụng"

  const profile = useQuery({ queryKey: ["current-user"], queryFn: me });
  const canIngest = isLeadOrAdmin(profile.data?.role);

  const cols = useQuery({ queryKey: ["map-columns"], queryFn: mappingColumns, enabled: canIngest });
  const mau = useQuery({ queryKey: ["templates"], queryFn: listTemplates, enabled: canIngest });
  const nguon = useQuery({ queryKey: ["sources"], queryFn: listSources });
  const sucKhoe = useQuery({ queryKey: ["sources-health"], queryFn: sourcesHealth });
  const sucKhoeTheoNguon = Object.fromEntries((sucKhoe.data ?? []).map((h) => [h.source_key, h]));
  const mauFile = useQuery({ queryKey: ["ingest-samples"], queryFn: listSamples, enabled: canIngest });
  const jobs = useQuery({ queryKey: ["ingest-jobs"], queryFn: () => listIngestJobs(8) });

  // ── Bước 1 ─────────────────────────────────────────────────────────
  const phanTichMut = useMutation({
    mutationFn: () => analyzeFile(file, sourceKey || "nguon_moi"),
    onSuccess: (d) => {
      setPhanTich(d);
      setDerive(deriveBanDau(d));
      setDeriveDoi(false);
      // Điền sẵn phần hệ thống đoán được bằng luật.
      setMapping(dienSanAnhXa(d.fields));
      setBuoc(1);
    }
  });

  const dbMut = useMutation({
    mutationFn: (cfg) => { setDbCfg(cfg); return dbPreview(cfg); },
    onSuccess: (d, cfg) => {
      // Dung CHUNG mot hinh dang voi buoc 1 cua duong tai file, nen bang anh
      // xa va cac buoc sau khong phai biet du lieu den tu dau.
      setSourceKey(cfg.source_key);
      setPhanTich({ ...d, file_name: `${cfg.kind}: truy vấn`,
                    line_count: d.row_count, match_rate: 1 });
      setDerive([]);
      setDeriveDoi(false);
      setMapping(dienSanAnhXa(d.fields));
      setBuoc(1);
    }
  });

  // ── Bước 2 ─────────────────────────────────────────────────────────
  // Log text chưa có mẫu: AI đặt lại tên trường cho regex tự suy ra. Kết quả
  // thay phần dò (trường, regex) nhưng giữ thông tin file đã tải lên.
  const suyLuanMut = useMutation({
    mutationFn: () => inferPattern(phanTich?.sample_text ?? "", true),
    onSuccess: (d) => {
      setPhanTich((cu) => ({ ...cu, ...d }));
      setMapping(dienSanAnhXa(d.fields));
      setDerive(deriveBanDau(d));
      setDeriveDoi(false);
      setDeXuat({});
    }
  });

  // Chạy CHÍNH bộ máy nạp trên mẫu với cách bóc hiện tại (kể cả derive,
  // multiline) -> bảng ánh xạ thấy đúng những trường sẽ có lúc nạp.
  const xemTruocMut = useMutation({
    mutationFn: () =>
      previewFields({
        sample_text: phanTich?.sample_text ?? "",
        format: ["jsonl", "csv", "tsv", "xml"].includes(phanTich?.format)
          ? phanTich.format : "text",
        pattern_name: phanTich?.pattern_name || "mau_1",
        regex: phanTich?.format === "text"
          ? (phanTich?.pattern_regex ?? layRegex(phanTich) ?? "") : "",
        delimiter: phanTich?.delimiter ?? null,
        kv_fields: phanTich?.kv_fields ?? [],
        kv_sep: phanTich?.kv_sep ?? null,
        multiline_start: phanTich?.multiline_start || null,
        derive: toApiSteps(derive)
      }),
    onSuccess: (d) => {
      // Danh sách derive trên giao diện giờ là nguồn sự thật cho k=v.
      setPhanTich((cu) => ({ ...cu, ...d, derive_kv_from: null }));
      setMapping((cu) => gopAnhXa(cu, d.fields));
      setDeriveDoi(false);
    }
  });

  const aiMut = useMutation({
    mutationFn: () =>
      proposeMapping(
        (phanTich?.fields ?? []).map((f) => ({
          name: f.name, samples: f.samples ?? []
        })),
        guiMau
      ),
    onSuccess: (d) => {
      const m = {};
      for (const x of d.mappings ?? []) m[x.source_field] = x;
      setDeXuat(m);
    }
  });

  const dungYaml = useMutation({
    mutationFn: () =>
      buildYaml({
        source_key: sourceKey || "nguon_moi",
        display_name: phanTich?.file_name ?? "",
        // Gửi ĐÚNG định dạng bước dò đã nhận ra. Trước đây CSV/TSV/XML bị gửi
        // thành "text" -> máy chủ đòi regex và bước dựng YAML hỏng.
        format: ["jsonl", "csv", "tsv", "xml"].includes(phanTich?.format)
          ? phanTich.format : "text",
        pattern_name: phanTich?.pattern_name || "mau_1",
        regex: phanTich?.format === "text"
          ? (phanTich?.pattern_regex ?? layRegex(phanTich) ?? "") : "",
        delimiter: phanTich?.delimiter ?? null,
        // CEF/LEEF/kv_line: phần khoá=giá trị phải được bung lúc nạp, giống
        // hệt lúc dò — không thì src/dst… ra rỗng.
        kv_fields: phanTich?.kv_fields ?? [],
        kv_sep: phanTich?.kv_sep ?? null,
        derive_kv_from: phanTich?.derive_kv_from ?? null,
        multiline_start: phanTich?.multiline_start || null,
        derive: toApiSteps(derive),
        fields: toBuildFields(mapping),
        constants: []
      }),
    onSuccess: (d) => {
      setYaml(d.yaml);
      setBuoc(2);
      setKetQuaThu(null);
    }
  });

  // ── Bước 3 ─────────────────────────────────────────────────────────
  const thuMut = useMutation({
    mutationFn: () => dryRun(yaml, phanTich.sample_text),
    onSuccess: (d) => {
      setKetQuaThu(d);
      setTacDong(null);
      if (d.ok && nguonVao === "file" && file) impactMut.mutate();
    }
  });
  // Nạp file này động tới dữ liệu nào (theo tháng)? Chỉ cho đường tải file.
  const impactMut = useMutation({
    mutationFn: () => ingestImpact(file, yaml),
    onSuccess: (d) => {
      setTacDong(d);
      // Mặc định an toàn: nếu nguồn đang có dữ liệu cùng tháng thì "thêm vào".
      setCheDo(d.existing_total > 0 ? "append" : "replace");
    }
  });
  const napMut = useMutation({
    mutationFn: () =>
      nguonVao === "db"
        ? // Luôn THÊM VÀO: kéo một lát cắt (vd. 7 ngày, 500 dòng) mà thay
          // thế cả tháng thì mất hết dữ liệu khác của nguồn trong tháng đó.
          dbImport({ ...dbCfg, yaml, commit: true, mode: "append" })
        : commitIngest(file, yaml, cheDo),
    onSuccess: (d) => {
      setKetQuaNap(d);
      nguon.refetch();
      jobs.refetch();
      sucKhoe.refetch();
    }
  });

  const luuMau = useMutation({
    mutationFn: () =>
      saveTemplate({
        template_key: (sourceKey || "mau_moi").slice(0, 40),
        name: `Mẫu cho ${sourceKey || "nguồn mới"}`,
        description: `Lưu từ ${phanTich?.file_name ?? "file tải lên"}`,
        yaml
      }),
    onSuccess: () => mau.refetch()
  });

  function chonFile(files) {
    if (phanTichMut.isPending || !files?.length) return;
    phanTichMut.reset();
    const loi = files.length > 1 ? "Chỉ chọn một file cho mỗi lần nạp."
      : files[0].size > 20 * 1024 * 1024 ? "File vượt quá giới hạn 20 MB."
      : "";
    setLoiFile(loi);
    setFile(loi ? null : files[0]);
  }

  function layRegex(d) {
    // Bản nháp chứa regex hệ thống dò ra; rút lại từ đó để không bắt người
    // dùng gõ lại.
    const m = /regex:\s*\|?\s*\n?\s*(.+)/.exec(d?.draft_yaml ?? "");
    return (m?.[1] ?? "").trim().replace(/^['"]|['"]$/g, "");
  }

  function dungMauKhop(t) {
    // Nguồn của khách mang mã nguồn họ đã nhập, không mang tên mẫu.
    const key = (sourceKey || "").trim();
    setYaml(key ? t.yaml.replace(/^id:.*$/m, `id: ${key}`) : t.yaml);
    setMoYaml(true);
    setBuoc(2);
    setKetQuaThu(null);
  }

  function dungMau(id) {
    getTemplate(id).then((t) => {
      setYaml(t.yaml);
      setMoYaml(true);
      setBuoc(2);
      setKetQuaThu(null);
    });
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">Nạp dữ liệu</h2>
          <p className="text-xs text-slate-500">
            {canIngest
              ? "Tải log của bạn lên. Hệ thống tự dò định dạng và đề xuất ánh xạ — bạn sửa và duyệt."
              : "Theo dõi danh sách nguồn dữ liệu, sức khoẻ nguồn log và lịch sử các lần nạp của tổ chức."}
          </p>
        </div>
        {canIngest && (
          <div className="flex flex-wrap items-center gap-3">
            <ThanhBuoc buoc={buoc} />
            {buoc > 0 && (
              <button
                type="button"
                onClick={onNapTiep}
                className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-slate-900"
              >
                Bắt đầu lại
              </button>
            )}
          </div>
        )}
      </div>

      {!profile.isLoading && !canIngest && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          <strong>Chế độ chỉ xem (Chuyên viên SOC):</strong> Bạn có thể xem trạng thái các nguồn log và lịch sử nạp dữ liệu bên dưới. Cần quyền <strong>Trưởng nhóm / Trưởng ca SOC</strong> hoặc <strong>Quản trị viên</strong> để tải tệp log, kết nối CSDL ngoài và thiết kế / duyệt quy tắc ánh xạ YAML.
        </div>
      )}

      {/* ── BƯỚC 1 ─────────────────────────────────────────────── */}
      {canIngest && buoc === 0 && (
        <div className="flex gap-2">
          {[["file", "Tải file lên"], ["db", "Nối cơ sở dữ liệu có sẵn"]].map(
            ([v, t]) => (
              <button
                key={v}
                type="button"
                onClick={() => setNguonVao(v)}
                className={
                  "rounded-lg px-3.5 py-2 text-[13px] transition " +
                  (nguonVao === v
                    ? "bg-white font-medium text-slate-900 ring-1 ring-slate-300"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200")
                }
              >
                {t}
              </button>
            ))}
        </div>
      )}

      {canIngest && buoc === 0 && nguonVao === "db" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <DbForm
              onPreview={(cfg) => dbMut.mutate(cfg)}
              dangChay={dbMut.isPending}
              loi={dbMut.isError
                ? (dbMut.error?.response?.data?.detail
                   ?? "Không kéo được dữ liệu.")
                : null}
            />
          </div>
          <MauCoSan mau={mau} onChon={dungMau} />
        </div>
      )}

      {canIngest && buoc === 0 && nguonVao === "file" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 lg:col-span-2">
            <label
              onDragOver={(e) => {
                if (!e.dataTransfer.types.includes("Files")) return;
                e.preventDefault();
                e.dataTransfer.dropEffect = phanTichMut.isPending ? "none" : "copy";
                setDangKeo(!phanTichMut.isPending);
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget)) setDangKeo(false);
              }}
              onDrop={(e) => {
                e.preventDefault();
                setDangKeo(false);
                chonFile(e.dataTransfer.files);
              }}
              className={
                "block cursor-pointer rounded-lg border-2 border-dashed p-4 focus-within:ring-2 focus-within:ring-teal-600 " +
                (dangKeo ? "border-teal-500 bg-teal-50" : "border-slate-300 hover:border-teal-500")
              }
            >
              <input
                type="file"
                aria-label="Chọn file log"
                disabled={phanTichMut.isPending}
                onChange={(e) => {
                  chonFile(e.target.files);
                  e.target.value = "";
                }}
                className="sr-only"
              />
              <span className="text-sm font-medium text-teal-700">
                Kéo thả file log vào đây hoặc bấm để chọn file
              </span>
              {file && <span role="status" className="mt-1 block break-all text-sm">{file.name}</span>}
              {loiFile && <span role="alert" className="mt-1 block text-sm text-rose-700">{loiFile}</span>}
              <span className="mt-1 block text-[11px] text-slate-500">
                Vài trăm dòng là đủ để dò. Tối đa 20 MB. Nhận .log .txt .csv .tsv .json .jsonl .xml .evtx, kèm nén .gz / .zip.
              </span>
            </label>

            {(mauFile.data ?? []).length > 0 && (
              <div className="rounded-2xl bg-slate-50 p-3">
                <p className="text-[12px] font-medium text-slate-700">
                  Chưa có file? Tải một file mẫu về rồi chọn ở ô trên:
                </p>
                <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                  {mauFile.data.map((m) => (
                    <button
                      key={m.key}
                      type="button"
                      title={m.desc}
                      onClick={() => {
                        setSourceKey(m.source_key);
                        downloadSample(m.key, m.title.replace(/[^\w.-]+/g, "_") + "." + (m.format.startsWith("CSV") ? "csv" : m.format === "XML" ? "xml" : "log"));
                      }}
                      className="border border-slate-200 bg-white px-2.5 py-1.5 text-left text-[12px] hover:border-teal-400 rounded-full"
                    >
                      <span className="font-medium text-slate-800">{m.title}</span>
                      <span className="ml-1 text-slate-500">· {m.format}</span>
                      <span className="block text-[11px] text-slate-500">{m.desc}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <label className="block">
              <span className="font-medium text-slate-500 text-xs">
                Mã nguồn
              </span>
              <input
                value={sourceKey}
                onChange={(e) => setSourceKey(e.target.value.toLowerCase())}
                placeholder="vd: vpn_gateway"
                className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-[13px] outline-none focus:border-teal-500"
              />
              <span className="mt-1 block text-[11px] text-slate-500">
                Chữ thường, số và gạch dưới. Đây là giá trị cột{" "}
                <code>source_system</code>, dùng để lọc khi hỏi.
              </span>
            </label>

            <button
              type="button"
              disabled={!file || phanTichMut.isPending}
              onClick={() => phanTichMut.mutate()}
              className="bg-teal-600 px-4 py-2 text-sm text-white transition hover:bg-teal-500 disabled:opacity-40 rounded-full"
            >
              {phanTichMut.isPending ? "Đang phân tích…" : "Phân tích file"}
            </button>
            {phanTichMut.isError && (
              <p className="text-[12px] text-rose-700">
                {phanTichMut.error?.response?.data?.detail ?? "Không phân tích được file."}
              </p>
            )}
          </div>

          <MauCoSan mau={mau} onChon={dungMau} />
        </div>
      )}

      {/* ── BƯỚC 2 ─────────────────────────────────────────────── */}
      {canIngest && buoc === 1 && phanTich && (
        <div className="space-y-3">
          {(phanTich.notes ?? []).map((n) => (
            <p key={n} className="rounded-lg bg-amber-50 p-2.5 text-[12px] text-amber-800">
              {n}
            </p>
          ))}
          {phanTich.pattern_name === "suy_luan" && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12px] text-amber-900">
              <p className="font-medium">
                Chưa có mẫu cho loại log này — hệ thống đã tự suy ra cách bóc trường.
              </p>
              <ul className="mt-1 list-disc pl-5 text-[11px]">
                {(phanTich.explanation ?? []).map((x) => <li key={x}>{x}</li>)}
              </ul>
              <code className="mt-1.5 block break-all rounded bg-white/70 px-2 py-1 font-mono text-[10.5px] text-slate-700">
                {phanTich.pattern_regex}
              </code>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => suyLuanMut.mutate()}
                  disabled={suyLuanMut.isPending}
                  className="rounded-lg bg-white px-3 py-1.5 text-[12px] font-medium text-amber-900 ring-1 ring-amber-300 hover:ring-amber-500 disabled:opacity-50"
                >
                  {suyLuanMut.isPending ? "Đang hỏi AI…" : "AI đặt tên trường có nghĩa hơn"}
                </button>
                <span className="text-[10.5px] text-amber-800/80">
                  Gửi tối đa 15 dòng mẫu cho mô hình. Kết quả của AI chỉ được nhận khi
                  chạy đúng trên chính dữ liệu mẫu.
                </span>
              </div>
              {suyLuanMut.data?.ai_rejected && (
                <p className="mt-1.5 text-[11px] text-rose-700">
                  Giữ bản tự suy ra — đề xuất của AI bị loại: {suyLuanMut.data.ai_rejected}
                </p>
              )}
              {suyLuanMut.data?.used_ai && suyLuanMut.data.ai_notes && (
                <p className="mt-1.5 text-[11px] text-emerald-800">AI: {suyLuanMut.data.ai_notes}</p>
              )}
              {suyLuanMut.isError && (
                <p className="mt-1.5 text-[11px] text-rose-700">
                  {suyLuanMut.error?.response?.data?.detail ?? "Không gọi được."}
                </p>
              )}
            </div>
          )}

          {(phanTich.template_matches ?? []).length > 0 && (
            <div className="rounded-xl border border-teal-200 bg-teal-50 px-4 py-3 text-[12px]">
              <p className="font-medium text-teal-900">
                File này khớp mẫu dựng sẵn — dùng mẫu thì khỏi ánh xạ tay:
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {phanTich.template_matches.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => dungMauKhop(t)}
                    className="rounded-lg bg-white px-3 py-1.5 text-left ring-1 ring-teal-200 hover:ring-teal-400"
                  >
                    <span className="font-medium text-slate-900">{t.name}</span>
                    <span className="ml-2 text-[11px] text-slate-500">
                      bóc {Math.round(t.parse_rate * 100)}% · lấp cột {Math.round(t.fill_rate * 100)}%
                    </span>
                  </button>
                ))}
              </div>
              <p className="mt-1.5 text-[11px] text-teal-800/80">
                Mẫu mở ra ở bước Xem trước — vẫn sửa được YAML trước khi nạp.
                Hoặc bỏ qua và ánh xạ tay ở bảng dưới.
              </p>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-[12px]">
            <span className="text-slate-600">
              <strong className="text-slate-900">{phanTich.file_name}</strong> ·{" "}
              {phanTich.format}
              {phanTich.pattern_name && ` · mẫu ${phanTich.pattern_name}`} ·{" "}
              {phanTich.line_count} dòng · khớp{" "}
              {Math.round((phanTich.match_rate ?? 0) * 100)}%
              {phanTich.compression && ` · giải nén ${phanTich.compression}`}
              {phanTich.encoding && phanTich.encoding !== "utf-8" &&
                ` · encoding ${phanTich.encoding}`}
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
                <input
                  type="checkbox"
                  checked={guiMau}
                  onChange={(e) => setGuiMau(e.target.checked)}
                  className="h-3.5 w-3.5 accent-teal-600"
                />
                gửi kèm giá trị mẫu
              </label>
              <button
                type="button"
                disabled={aiMut.isPending}
                onClick={() => aiMut.mutate()}
                className="border border-teal-300 bg-teal-50 px-3 py-1.5 text-[12px] font-medium text-teal-700 transition hover:bg-teal-100 disabled:opacity-40 rounded-full"
              >
                {aiMut.isPending ? "AI đang xem…" : "AI gợi ý ánh xạ"}
              </button>
            </div>
          </div>

          {guiMau && (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-[11px] text-amber-800">
              Bật tuỳ chọn này thì <strong>tên trường và vài giá trị mẫu</strong>{" "}
              được gửi cho mô hình. Nếu đang dùng mô hình đám mây thì dữ liệu đó
              rời khỏi hệ thống. Tắt đi vẫn gợi ý được, chỉ kém chính xác hơn
              với tên viết tắt.
            </p>
          )}

          {aiMut.data && (
            <p className="text-[12px] text-slate-600">
              Gợi ý ánh xạ · <TokenUsage usage={aiMut.data.usage} />
            </p>
          )}
          {aiMut.data && !aiMut.data.used_ai && (
            <p className="rounded-lg bg-slate-100 px-3 py-2 text-[11px] text-slate-600">
              {aiMut.data.notes}
            </p>
          )}

          {phanTich.sample_text && (
            <details className="group" open={derive.length > 0 || !!phanTich.multiline_start}>
              <summary className="cursor-pointer select-none text-[12px] font-medium text-slate-600 hover:text-slate-900">
                Bóc thêm trường · log nhiều dòng (nâng cao)
                {derive.length > 0 && ` — ${derive.length} bước`}
              </summary>
              <div className="mt-2">
                <DeriveEditor
                  fieldNames={(phanTich.fields ?? []).map((f) => f.name)}
                  steps={derive}
                  onChange={(s) => { setDerive(s); setDeriveDoi(true); }}
                  isText={phanTich.format === "text"}
                  multiline={phanTich.multiline_start}
                  onMultiline={(v) => {
                    setPhanTich((cu) => ({ ...cu, multiline_start: v }));
                    setDeriveDoi(true);
                  }}
                  onApply={() => xemTruocMut.mutate()}
                  applying={xemTruocMut.isPending}
                  dirty={deriveDoi}
                  error={xemTruocMut.isError
                    ? (xemTruocMut.error?.response?.data?.detail ?? "Không chạy được trên mẫu.")
                    : null}
                />
              </div>
            </details>
          )}

          <MappingTable
            fields={phanTich.fields}
            mapping={mapping}
            onChange={setMapping}
            columns={cols.data}
            deXuat={deXuat}
          />

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => dungYaml.mutate()}
              disabled={dungYaml.isPending}
              className="bg-teal-600 px-4 py-2 text-sm text-white transition hover:bg-teal-500 disabled:opacity-40 rounded-full"
            >
              Tiếp tục →
            </button>
            <button
              type="button"
              onClick={() => setBuoc(0)}
              className="border border-slate-200 px-3 py-2 text-sm text-slate-600 hover:border-slate-300 rounded-full"
            >
              ← Chọn nguồn khác
            </button>
            {dungYaml.isError && (
              <span className="text-[12px] text-rose-700">
                {dungYaml.error?.response?.data?.detail ?? "Không dựng được quy tắc."}
              </span>
            )}
          </div>
        </div>
      )}

      {/* ── BƯỚC 3 ─────────────────────────────────────────────── */}
      {canIngest && buoc === 2 && (
        <div className="space-y-3">
          <div className="rounded-xl border border-slate-200 bg-white">
            <button
              type="button"
              onClick={() => setMoYaml((v) => !v)}
              className="flex w-full items-center justify-between px-4 py-2.5 text-left text-[12px]"
            >
              <span className="text-slate-600">
                {moYaml ? "▾" : "▸"} Quy tắc ánh xạ (YAML) — sửa tay được
              </span>
              <span className="text-[11px] text-slate-400">
                {yaml.split("\n").length} dòng
              </span>
            </button>
            {moYaml && (
              <textarea
                value={yaml}
                onChange={(e) => { setYaml(e.target.value); setKetQuaThu(null); }}
                spellCheck={false}
                rows={22}
                className="w-full border-t border-slate-200 bg-slate-50 p-3 font-mono text-[11.5px] leading-relaxed text-slate-800 outline-none"
              />
            )}
          </div>

          {tacDong && tacDong.existing_total > 0 && (
            <div className="space-y-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-[12px] text-amber-900">
              <p className="font-medium">
                Nguồn <code>{tacDong.source_key}</code> đã có {tacDong.existing_total.toLocaleString("vi-VN")} sự kiện
                trong các tháng file này chạm tới.
              </p>
              <ul className="list-disc pl-5">
                {tacDong.months.map((m) => (
                  <li key={m.month}>
                    Tháng {m.month}: file có {m.incoming.toLocaleString("vi-VN")} sự kiện, đang có{" "}
                    {m.existing.toLocaleString("vi-VN")}
                  </li>
                ))}
              </ul>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name="che-do"
                  checked={cheDo === "append"}
                  onChange={() => setCheDo("append")}
                  className="mt-0.5 accent-teal-600"
                />
                <span>
                  <strong>Thêm vào</strong> (khuyên dùng): giữ dữ liệu cũ, chỉ ghi sự kiện chưa
                  có. Nạp lại cùng file không bị nhân đôi.
                </span>
              </label>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name="che-do"
                  checked={cheDo === "replace"}
                  onChange={() => setCheDo("replace")}
                  className="mt-0.5 accent-rose-600"
                />
                <span>
                  <strong>Thay thế</strong>: xoá toàn bộ tháng nói trên của nguồn này rồi ghi lại.
                  {tacDong.replace_loses > 0 && (
                    <span className="font-semibold text-rose-700">
                      {" "}Sẽ mất {tacDong.replace_loses.toLocaleString("vi-VN")} sự kiện hiện có.
                    </span>
                  )}
                </span>
              </label>
            </div>
          )}
          {impactMut.isError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-800">
              <span>Chưa kiểm tra được dữ liệu sẽ bị ảnh hưởng. Mình đã khóa nút nạp để tránh xóa nhầm tháng.</span>
              <button type="button" onClick={() => impactMut.mutate()} className="rounded-full bg-white px-3 py-1.5 font-medium ring-1 ring-rose-200 hover:bg-rose-100">
                Kiểm tra lại
              </button>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => thuMut.mutate()}
              disabled={thuMut.isPending}
              className="border border-slate-200 px-4 py-2 text-sm text-slate-700 transition hover:border-slate-300 disabled:opacity-40 rounded-full"
            >
              {thuMut.isPending ? "Đang chạy thử…" : "Chạy thử (không ghi gì)"}
            </button>
            <button
              type="button"
              onClick={() => napMut.mutate()}
              disabled={napMut.isPending || !!ketQuaNap || !ketQuaThu?.ok ||
                (nguonVao === "file" && (!tacDong || impactMut.isPending || impactMut.isError))}
              title={!ketQuaThu?.ok ? "Chạy thử đạt rồi mới nạp được"
                : nguonVao === "file" && !tacDong ? "Cần kiểm tra tác động trước khi nạp" : ""}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-40"
            >
              {napMut.isPending ? "Đang nạp…" : "Nạp vào hệ thống"}
            </button>
            <button
              type="button"
              onClick={() => luuMau.mutate()}
              disabled={luuMau.isPending}
              className="border border-slate-200 px-3 py-2 text-[13px] text-slate-600 hover:border-slate-300 rounded-full"
            >
              {luuMau.isSuccess ? "Đã lưu mẫu ✓" : "Lưu thành mẫu dùng lại"}
            </button>
            <button
              type="button"
              disabled={napMut.isPending}
              onClick={() => { setKetQuaNap(null); setBuoc(1); }}
              className="border border-slate-200 px-3 py-2 text-[13px] text-slate-600 hover:border-slate-300 rounded-full"
            >
              ← Sửa ánh xạ
            </button>
          </div>

          {thuMut.isError && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3">
              <p className="text-[12px] font-medium text-rose-700">
                Quy tắc chưa dùng được
              </p>
              <pre className="mt-1 whitespace-pre-wrap text-[11px] text-slate-700">
                {thuMut.error?.response?.data?.detail ?? "Lỗi không rõ."}
              </pre>
            </div>
          )}

          {ketQuaThu && (
            <div className={
              "space-y-3 rounded-2xl border p-4 " +
              (ketQuaThu.ok ? "border-emerald-200 bg-emerald-50/50"
                : "border-rose-200 bg-rose-50")
            }>
              <div className="flex flex-wrap items-center gap-3 text-[12px]">
                <span className={ketQuaThu.ok ? "font-medium text-emerald-700"
                  : "font-medium text-rose-700"}>
                  {ketQuaThu.ok ? "Chạy thử đạt" : "Chưa đạt"}
                </span>
                <span className="text-slate-600">
                  bóc được {ketQuaThu.rows_out}/{ketQuaThu.rows_in} dòng (
                  {Math.round((ketQuaThu.parse_rate ?? 0) * 100)}%)
                </span>
              </div>

              {ketQuaThu.rows_unparsed > 0 && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[12px] text-amber-950">
                  <p className="font-semibold">{ketQuaThu.rows_unparsed} dòng không bóc được sẽ không được ghi vào ClickHouse.</p>
                  <p className="mt-0.5">Sửa ánh xạ, chọn lại file và chạy thử lại. Nếu muốn thay dữ liệu cũ, chỉ chọn “Thay thế” khi file có đủ toàn bộ log của các tháng bị ảnh hưởng.</p>
                </div>
              )}

              <div className="flex flex-wrap gap-1.5">
                {(ketQuaThu.quality ?? []).map((q, i) => (
                  <span
                    key={i}
                    className={
                      "rounded px-1.5 py-0.5 text-[10px] " +
                      (q.passed ? "bg-white text-slate-600 ring-1 ring-slate-200"
                        : "bg-rose-100 font-medium text-rose-700")
                    }
                  >
                    {q.passed ? "✓" : "✕"} {q.check}
                    {q.column ? `(${q.column})` : ""}
                  </span>
                ))}
              </div>

              {(ketQuaThu.drift ?? []).length > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-amber-900">
                    Khác thường so với các lần nạp trước của nguồn này
                  </p>
                  {ketQuaThu.drift.map((d, i) => (
                    <p key={i} className="text-[11px] text-amber-900">• {d.detail}</p>
                  ))}
                </div>
              )}

              {Object.keys(ketQuaThu.cast_failures ?? {}).length > 0 && (
                <div className="rounded-lg bg-amber-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-amber-800">
                    Giá trị không đọc / ép kiểu được (cột ra rỗng)
                  </p>
                  {Object.entries(ketQuaThu.cast_failures).map(([cot, x]) => (
                    <div key={cot} className="font-mono text-[10.5px] text-amber-900">
                      {cot}: {x.count} dòng{x.sample ? ` — vd "${x.sample}"` : ""}
                      {(cot === "timestamp" || cot === "event_end") &&
                        " → sửa định dạng giờ ở ⚙ (thử \"Tự đoán\")"}
                    </div>
                  ))}
                </div>
              )}

              {ketQuaThu.unparsed_samples?.length > 0 && (
                <div>
                  <p className="text-[11px] font-medium text-slate-600">
                    Dòng không bóc được
                  </p>
                  {ketQuaThu.unparsed_samples.map((s, i) => (
                    <div key={i} className="truncate font-mono text-[10.5px] text-slate-500">
                      {s}
                    </div>
                  ))}
                </div>
              )}

              {ketQuaThu.preview?.length > 0 && (
                <div>
                  <p className="mb-1 text-[11px] font-medium text-slate-600">
                    Dòng đầu sau khi ánh xạ
                  </p>
                  <div className="overflow-x-auto rounded-lg bg-white p-2.5">
                    {Object.entries(ketQuaThu.preview[0]).map(([k, v]) => (
                      <div key={k} className="flex gap-2 text-[11px]">
                        <span className="w-44 shrink-0 text-slate-500">{k}</span>
                        <span className="break-all font-mono text-slate-800">
                          {v !== null && typeof v === "object" ? JSON.stringify(v) : String(v)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {napMut.isError && (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              {napMut.error?.response?.data?.detail ?? "Không nạp được."}
            </p>
          )}

          {ketQuaNap && (
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4">
              <p className="text-sm font-semibold text-emerald-800">
                Đã nạp {ketQuaNap.rows_out} sự kiện vào nguồn{" "}
                <code>{ketQuaNap.source_key}</code>
              </p>
              <p className="mt-1 text-[12px] text-slate-600">
                {ketQuaNap.mode === "append"
                  ? `Chế độ thêm vào: ${ketQuaNap.rows_skipped_duplicate ?? 0} sự kiện đã có sẵn nên bỏ qua. `
                  : "Chế độ thay thế: đã ghi đè các tháng liên quan của nguồn này. "}
                Giờ bạn hỏi được trên nguồn này ở trang Điều tra.
              </p>
              {ketQuaNap.rows_unparsed > 0 && (
                <p className="mt-2 rounded-lg bg-amber-100 px-3 py-2 text-[12px] text-amber-900">
                  Đã lưu {ketQuaNap.rows_out} dòng parse được; {ketQuaNap.rows_unparsed} dòng lỗi được ghi nhận trong lịch sử nhưng không lưu thành sự kiện.
                </p>
              )}
              {(ketQuaNap.suggested_questions ?? []).length > 0 && (
                <div className="mt-3">
                  <p className="text-[12px] font-medium text-slate-700">
                    Thử hỏi ngay trên nguồn này:
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {ketQuaNap.suggested_questions.map((q) => (
                      <a
                        key={q}
                        href={`/search?q=${encodeURIComponent(q)}&source=${encodeURIComponent(ketQuaNap.source_key)}`}
                        className="rounded-full border border-emerald-300 bg-white px-3 py-1 text-[12px] text-emerald-800 hover:bg-emerald-100"
                      >
                        {q}
                      </a>
                    ))}
                  </div>
                </div>
              )}
              <button
                type="button"
                onClick={onNapTiep}
                className="mr-4 mt-3 rounded-lg bg-teal-700 px-3 py-2 text-sm font-medium text-white hover:bg-teal-800"
              >
                ↺ Nạp lại file / nguồn khác
              </button>
              <a href="/search" className="mt-2 inline-block text-[13px] font-medium text-teal-700">
                Sang trang Điều tra →
              </a>
            </div>
          )}
        </div>
      )}

      {/* ── Nguồn hiện có + lịch sử nạp ─────────────────────────── */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 font-semibold text-slate-500 text-xs">
            Nguồn hiện có
          </h3>
          {(nguon.data ?? []).length === 0 && (
            <p className="text-[12px] text-slate-500">Chưa có nguồn nào.</p>
          )}
          {(nguon.data ?? []).map((s) => {
            const h = sucKhoeTheoNguon[s.source_key];
            return (
              <div key={s.id} className="border-b border-slate-200 py-1.5 last:border-0 text-[12px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5">
                    <HuyHieuSucKhoe h={h} />
                    <span className="font-mono text-slate-800">{s.source_key}</span>
                  </span>
                  <span className="text-slate-500">
                    {s.event_count.toLocaleString("vi-VN")} sự kiện · quy tắc v
                    {s.rule_version ?? "?"}
                  </span>
                </div>
                {(h?.issues ?? []).map((i, k) => (
                  <p key={k} className={`mt-0.5 pl-5 text-[11px] ${i.severity === "critical" ? "text-rose-700" : "text-amber-700"}`}>
                    {i.detail}
                  </p>
                ))}
              </div>
            );
          })}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 font-semibold text-slate-500 text-xs">
            Lần nạp gần đây
          </h3>
          <p className="mb-2 text-[11px] leading-relaxed text-slate-500">
            Dòng lỗi parse chỉ được lưu trong lịch sử, không thành sự kiện. Muốn làm lại, chọn lại file và chạy thử. “Thay thế” xóa dữ liệu của đúng nguồn trong cả tháng file chạm tới; dùng khi file là bản đầy đủ của tháng đó. Nếu chỉ nạp bổ sung, chọn “Thêm vào”.
          </p>
          {(jobs.data ?? []).length === 0 && (
            <p className="text-[12px] text-slate-500">Chưa có lần nạp nào.</p>
          )}
          {(jobs.data ?? []).map((j) => (
            <div key={j.id} className="border-b border-slate-100 py-2 last:border-0 text-[12px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="truncate font-mono font-medium text-slate-800">{j.source_key}</span>
                {(() => { const status = trangThaiJob(j); return (
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${status.cls}`}>
                    {status.label}
                  </span>
                ); })()}
              </div>
              <div className="mt-1 flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 text-[11px] text-slate-500">
                <span>{j.rows_out}/{j.rows_in} dòng parse được · {Math.round((j.parse_rate ?? 0) * 100)}% · {j.quality_failed ?? 0} kiểm tra lỗi</span>
                <span>{gioNap(j.finished_at ?? j.started_at)}</span>
              </div>
              {j.error && <p className="mt-1 break-words text-[11px] text-rose-700">{j.error}</p>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
