/**
 * Minimal multipart/form-data parser for text fields only (Exotel status callbacks are documented
 * as "multipart/form-data" in the legacy support article). File parts are ignored.
 */
export function parseMultipartFields(body: Buffer, contentType: string): Record<string, string> {
  const match = /boundary=(?:"([^"]+)"|([^;]+))/i.exec(contentType || "");
  const boundary = match ? (match[1] || match[2]).trim() : "";
  if (!boundary || !body || body.length === 0) return {};
  const fields: Record<string, string> = {};
  const parts = body.toString("utf8").split(`--${boundary}`);
  for (const part of parts) {
    const trimmed = part.replace(/^\r?\n/, "");
    if (!trimmed || trimmed.startsWith("--")) continue;
    const sep = trimmed.indexOf("\r\n\r\n") >= 0 ? "\r\n\r\n" : "\n\n";
    const headerEnd = trimmed.indexOf(sep);
    if (headerEnd < 0) continue;
    const headers = trimmed.slice(0, headerEnd);
    if (/filename=/i.test(headers)) continue;
    const name = /name="([^"]+)"/i.exec(headers)?.[1];
    if (!name) continue;
    fields[name] = trimmed.slice(headerEnd + sep.length).replace(/\r?\n$/, "");
  }
  return fields;
}
