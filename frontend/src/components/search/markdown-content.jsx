"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function MarkdownContent({ children, className = "" }) {
  if (!children) return null;

  return (
    <div className={`markdown-content ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ node, ...props }) => (
            <h1 {...props} className="mb-2 mt-3 text-base font-semibold text-slate-800" />
          ),
          h2: ({ node, ...props }) => (
            <h2 {...props} className="mb-2 mt-3 text-sm font-semibold text-slate-800" />
          ),
          h3: ({ node, ...props }) => (
            <h3 {...props} className="mb-1 mt-2 text-sm font-semibold text-slate-800" />
          ),
          p: ({ node, ...props }) => <p {...props} className="mb-2 last:mb-0" />,
          ul: ({ node, ...props }) => (
            <ul {...props} className="mb-2 list-disc space-y-1 pl-5 last:mb-0" />
          ),
          ol: ({ node, ...props }) => (
            <ol {...props} className="mb-2 list-decimal space-y-1 pl-5 last:mb-0" />
          ),
          li: ({ node, ...props }) => <li {...props} />,
          blockquote: ({ node, ...props }) => (
            <blockquote
              {...props}
              className="my-2 border-l-2 border-slate-300 pl-3 text-slate-500"
            />
          ),
          a: ({ node, ...props }) => (
            <a {...props} target="_blank" rel="noreferrer" />
          ),
          pre: ({ node, ...props }) => (
            <pre
              {...props}
              className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-slate-100"
            />
          ),
          code: ({ node, inline, ...props }) =>
            inline ? (
              <code
                {...props}
                className="rounded bg-slate-100 px-1 py-0.5 text-[0.9em] text-slate-800"
              />
            ) : (
              <code {...props} />
            ),
          table: ({ node, ...props }) => (
            <div className="overflow-x-auto">
              <table
                {...props}
                className="my-2 min-w-full border-collapse text-left text-xs"
              />
            </div>
          ),
          th: ({ node, ...props }) => (
            <th
              {...props}
              className="border-b border-slate-300 px-2 py-1 font-semibold"
            />
          ),
          td: ({ node, ...props }) => (
            <td {...props} className="border-b border-slate-200 px-2 py-1" />
          )
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
