const format = new Intl.NumberFormat("vi-VN");

export function TokenUsage({ usage }) {
  if (!usage || (usage.incomplete && !usage.measured_calls)) {
    return <span>Chưa có số liệu token</span>;
  }
  return (
    <span>
      {format.format(usage.total_tokens)} token
      {" · "}{format.format(usage.prompt_tokens)} đầu vào
      {" · "}{format.format(usage.completion_tokens)} đầu ra
      {usage.incomplete && " · mới tính các lần gọi có số liệu"}
    </span>
  );
}
