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
  listTemplates,
  mappingColumns,
  proposeMapping,
  saveTemplate
} from "@/lib/api/chat";
import { DbForm } from "@/components/ingest/db-form";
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
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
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

export default function IngestPage() {
  const [buoc, setBuoc] = useState(0);
  // "file" hoac "db". Ba buoc sau GIONG HET nhau — chi khac nguon lay du lieu,
  // nen khong tach thanh hai man hinh.
  const [nguonVao, setNguonVao] = useState("file");
  const [dbCfg, setDbCfg] = useState(null);
  const [file, setFile] = useState(null);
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

  const cols = useQuery({ queryKey: ["map-columns"], queryFn: mappingColumns });
  const mau = useQuery({ queryKey: ["templates"], queryFn: listTemplates });
  const nguon = useQuery({ queryKey: ["sources"], queryFn: listSources });
  const mauFile = useQuery({ queryKey: ["ingest-samples"], queryFn: listSamples });
  const jobs = useQuery({ queryKey: ["ingest-jobs"], queryFn: () => listIngestJobs(8) });

  // ── Bước 1 ─────────────────────────────────────────────────────────
  const phanTichMut = useMutation({
    mutationFn: () => analyzeFile(file, sourceKey || "nguon_moi"),
    onSuccess: (d) => {
      setPhanTich(d);
      // Điền sẵn phần hệ thống đoán được bằng luật.
      const m = {};
      for (const f of d.fields) {
        if (f.suggested_column) {
          m[f.name] = {
            target: f.suggested_column,
            parse: f.suggested_column === "timestamp" ? "iso8601" : undefined
          };
        }
      }
      setMapping(m);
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
      const m = {};
      for (const f of d.fields) {
        if (f.suggested_column) {
          m[f.name] = {
            target: f.suggested_column,
            parse: f.suggested_column === "timestamp" ? "iso8601" : undefined
          };
        }
      }
      setMapping(m);
      setBuoc(1);
    }
  });

  // ── Bước 2 ─────────────────────────────────────────────────────────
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
        format: phanTich?.format === "jsonl" ? "jsonl" : "text",
        pattern_name: phanTich?.pattern_name || "mau_1",
        regex: phanTich?.pattern_regex ?? layRegex(phanTich),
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
        ? dbImport({ ...dbCfg, yaml, commit: true })
        : commitIngest(file, yaml, cheDo),
    onSuccess: (d) => {
      setKetQuaNap(d);
      nguon.refetch();
      jobs.refetch();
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

  function layRegex(d) {
    // Bản nháp chứa regex hệ thống dò ra; rút lại từ đó để không bắt người
    // dùng gõ lại.
    const m = /regex:\s*\|?\s*\n?\s*(.+)/.exec(d?.draft_yaml ?? "");
    return (m?.[1] ?? "").trim().replace(/^['"]|['"]$/g, "");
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
          <h2 className="text-lg font-semibold text-slate-900">Nạp dữ liệu</h2>
          <p className="text-xs text-slate-500">
            Tải log của bạn lên. Hệ thống tự dò định dạng và đề xuất ánh xạ —
            bạn sửa và duyệt.
          </p>
        </div>
        <ThanhBuoc buoc={buoc} />
      </div>

      {/* ── BƯỚC 1 ─────────────────────────────────────────────── */}
      {buoc === 0 && (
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

      {buoc === 0 && nguonVao === "db" && (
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

      {buoc === 0 && nguonVao === "file" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 lg:col-span-2">
            <label className="block">
              <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                File log mẫu
              </span>
              <input
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1.5 block w-full text-[12px] text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-teal-600 file:px-3 file:py-1.5 file:text-[12px] file:font-medium file:text-white hover:file:bg-teal-700"
              />
              <span className="mt-1 block text-[11px] text-slate-500">
                Vài trăm dòng là đủ để dò. Tối đa 20 MB. Nhận .log .txt .csv .tsv .json .jsonl .xml, kèm nén .gz / .zip.
              </span>
            </label>

            {(mauFile.data ?? []).length > 0 && (
              <div className="rounded-lg bg-slate-50 p-3">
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
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-[12px] hover:border-teal-400"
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
              <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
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
              className="rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-teal-700 disabled:opacity-40"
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
      {buoc === 1 && phanTich && (
        <div className="space-y-3">
          {(phanTich.notes ?? []).map((n) => (
            <p key={n} className="rounded-lg bg-amber-50 p-2.5 text-[12px] text-amber-800">
              {n}
            </p>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-[12px]">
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
                className="rounded-lg border border-teal-300 bg-teal-50 px-3 py-1.5 text-[12px] font-medium text-teal-700 transition hover:bg-teal-100 disabled:opacity-40"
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

          {aiMut.data && !aiMut.data.used_ai && (
            <p className="rounded-lg bg-slate-100 px-3 py-2 text-[11px] text-slate-600">
              {aiMut.data.notes}
            </p>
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
              className="rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-teal-700 disabled:opacity-40"
            >
              Tiếp tục →
            </button>
            <button
              type="button"
              onClick={() => setBuoc(0)}
              className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600 hover:border-slate-300"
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
      {buoc === 2 && (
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
            <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[12px] text-amber-900">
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
            <p className="text-[12px] text-amber-700">
              Không kiểm tra được tác động lên dữ liệu hiện có; nạp sẽ dùng chế độ thay thế.
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => thuMut.mutate()}
              disabled={thuMut.isPending}
              className="rounded-lg border border-slate-200 px-4 py-2 text-sm text-slate-700 transition hover:border-slate-300 disabled:opacity-40"
            >
              {thuMut.isPending ? "Đang chạy thử…" : "Chạy thử (không ghi gì)"}
            </button>
            <button
              type="button"
              onClick={() => napMut.mutate()}
              disabled={napMut.isPending || !ketQuaThu?.ok}
              title={!ketQuaThu?.ok ? "Chạy thử đạt rồi mới nạp được" : ""}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-40"
            >
              {napMut.isPending ? "Đang nạp…" : "Nạp vào hệ thống"}
            </button>
            <button
              type="button"
              onClick={() => luuMau.mutate()}
              disabled={luuMau.isPending}
              className="rounded-lg border border-slate-200 px-3 py-2 text-[13px] text-slate-600 hover:border-slate-300"
            >
              {luuMau.isSuccess ? "Đã lưu mẫu ✓" : "Lưu thành mẫu dùng lại"}
            </button>
            <button
              type="button"
              onClick={() => setBuoc(1)}
              className="rounded-lg border border-slate-200 px-3 py-2 text-[13px] text-slate-600 hover:border-slate-300"
            >
              ← Sửa ánh xạ
            </button>
          </div>

          {thuMut.isError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3">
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
              "space-y-3 rounded-xl border p-4 " +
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
                          {String(v)}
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
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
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
              <a href="/search" className="mt-2 inline-block text-[13px] font-medium text-teal-700">
                Sang trang Điều tra →
              </a>
            </div>
          )}
        </div>
      )}

      {/* ── Nguồn hiện có + lịch sử nạp ─────────────────────────── */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Nguồn hiện có
          </h3>
          {(nguon.data ?? []).length === 0 && (
            <p className="text-[12px] text-slate-500">Chưa có nguồn nào.</p>
          )}
          {(nguon.data ?? []).map((s) => (
            <div key={s.id} className="flex items-center justify-between border-b border-slate-200 py-1.5 last:border-0 text-[12px]">
              <span className="font-mono text-slate-800">{s.source_key}</span>
              <span className="text-slate-500">
                {s.event_count.toLocaleString("vi-VN")} sự kiện · quy tắc v
                {s.rule_version ?? "?"}
              </span>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Lần nạp gần đây
          </h3>
          {(jobs.data ?? []).length === 0 && (
            <p className="text-[12px] text-slate-500">Chưa có lần nạp nào.</p>
          )}
          {(jobs.data ?? []).map((j) => (
            <div key={j.id} className="flex items-center justify-between border-b border-slate-200 py-1.5 last:border-0 text-[12px]">
              <span className="truncate font-mono text-slate-800">
                {j.source_key}
              </span>
              <span className={j.status === "success" ? "text-slate-500" : "text-rose-600"}>
                {j.rows_out} dòng · {Math.round((j.parse_rate ?? 0) * 100)}%
                {j.quality_failed > 0 && ` · ${j.quality_failed} lỗi`}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
