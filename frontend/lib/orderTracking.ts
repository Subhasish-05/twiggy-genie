import { API_BASE, OrderRecord } from "./api";

export async function watchOrder(
  orderId: string,
  token: string,
  onUpdate: (data: OrderRecord) => void,
  signal?: AbortSignal,
) {
  const response = await fetch(
    `${API_BASE}/api/orders/${encodeURIComponent(orderId)}/events`,
    {
      headers: { Authorization: `Bearer ${token}` },
      signal,
      cache: "no-store",
    },
  );

  if (!response.ok || !response.body) {
    const body = await response.text().catch(() => "");
    throw new Error(
      `Unable to start order tracking (${response.status}): ${body}`,
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      const lines = block.split(/\r?\n/);
      const eventName = lines.find((line) => line.startsWith("event:"));
      const dataLine = lines.find((line) => line.startsWith("data:"));
      if (!dataLine) continue;

      const payload = JSON.parse(dataLine.slice(5).trim());
      if (eventName?.includes("error")) {
        throw new Error(payload.message || "Order tracking failed.");
      }
      onUpdate(payload as OrderRecord);
    }
  }
}
