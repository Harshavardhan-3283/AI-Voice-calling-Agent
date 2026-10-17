/** Excel (.xlsx) and CSV upload / download helpers */
import * as XLSX from 'xlsx';

export type ExcelRow = Record<string, string | number | boolean | null | undefined>;

function normalizeHeader(h: string): string {
  return String(h || '')
    .trim()
    .toLowerCase()
    .replace(/^\ufeff/, '') // BOM
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
}

/**
 * Convert a cell value to a clean string.
 * Excel often stores phones as numbers → scientific notation ("9.19E+11")
 * which fails digit-length checks if we only strip non-digits from the string.
 */
export function cellToString(v: unknown): string {
  if (v == null || v === '') return '';
  if (typeof v === 'number' && Number.isFinite(v)) {
    // Phone / ID style integers — never use scientific notation
    if (Math.abs(v) >= 1e9 || Number.isInteger(v)) {
      return Math.round(v).toLocaleString('fullwide', { useGrouping: false });
    }
    return String(v);
  }
  let s = String(v).trim();
  // Scientific notation as text (raw:false path)
  if (/^\d+(\.\d+)?e[+-]?\d+$/i.test(s)) {
    const n = Number(s);
    if (Number.isFinite(n)) {
      return Math.round(n).toLocaleString('fullwide', { useGrouping: false });
    }
  }
  // Excel display overflow hashes
  if (/^#+$/.test(s)) return '';
  return s;
}

/** Digits only from a phone-like value (keeps leading country code digits). */
export function phoneDigits(value: string): string {
  return cellToString(value).replace(/\D/g, '');
}

/** Download rows as .xlsx (Excel-compatible). */
export function downloadExcel(
  filename: string,
  rows: ExcelRow[],
  sheetName = 'Sheet1'
): void {
  const safeName = filename.endsWith('.xlsx') ? filename : `${filename}.xlsx`;
  const ws = XLSX.utils.json_to_sheet(rows.length ? rows : [{ note: 'No records' }]);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, sheetName.slice(0, 31));
  XLSX.writeFile(wb, safeName);
}

/** Download a blank template with column headers only. */
export function downloadExcelTemplate(
  filename: string,
  headers: string[],
  sampleRow?: ExcelRow,
  sheetName = 'Leads'
): void {
  const rows = sampleRow ? [sampleRow] : [Object.fromEntries(headers.map((h) => [h, '']))];
  downloadExcel(filename, rows, sheetName);
}

/**
 * Parse .xlsx or .csv File into row objects.
 * Keys are normalized (lowercase, underscores). Phone-like numbers stay as full digit strings.
 */
export async function parseExcelOrCsv(file: File): Promise<ExcelRow[]> {
  const buffer = await file.arrayBuffer();
  const wb = XLSX.read(buffer, { type: 'array', cellDates: false });
  const sheet = wb.Sheets[wb.SheetNames[0]];
  if (!sheet) return [];

  // raw:true keeps phones as numbers (not "9.19E+11"); we stringify carefully below
  const raw = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, {
    defval: '',
    raw: true,
  });

  return raw.map((row) => {
    const out: ExcelRow = {};
    for (const [k, v] of Object.entries(row)) {
      out[normalizeHeader(k)] = cellToString(v);
    }
    return out;
  });
}

/** Pick first matching column from normalized row keys (exact, then contains). */
export function pickField(row: ExcelRow, ...aliases: string[]): string {
  const keys = Object.keys(row);

  for (const a of aliases) {
    const key = normalizeHeader(a);
    const val = row[key];
    if (val != null && String(val).trim() !== '') return cellToString(val);
  }

  // Fuzzy: header contains alias token (e.g. "lead_name" for "name", "mobile_no" for "phone")
  for (const a of aliases) {
    const needle = normalizeHeader(a);
    if (!needle || needle.length < 3) continue;
    const matchKey = keys.find((k) => k === needle || k.includes(needle) || needle.includes(k));
    if (!matchKey) continue;
    const val = row[matchKey];
    if (val != null && String(val).trim() !== '') return cellToString(val);
  }

  return '';
}
