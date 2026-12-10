import { Request } from "express";

export const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: string): boolean {
  return UUID_PATTERN.test(value);
}

/** Extracts a single route param string, handling Express's string | string[] union. */
export function paramString(req: Request, name = "id"): string {
  const value = req.params[name];
  return String((Array.isArray(value) ? value[0] : value) || "").trim();
}
