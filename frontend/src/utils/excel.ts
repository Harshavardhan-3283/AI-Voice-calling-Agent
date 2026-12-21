/** Excel (.xlsx) and CSV upload / download helpers (secure browser-native implementation). */
import { readSheet } from 'read-excel-file/browser';
import writeXlsxFile from 'write-excel-file/browser';
import type { Row as XlsxRow } from 'write-excel-file/browser';

export type ExcelRow = Record<string, string | number | boolean | null | undefined>;

const MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // 5 MB safety limit
const MAX_UPLOAD_ROWS = 5000;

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
 * Excel often stores phones as numbers -> scientific notation ("9.19E+11")
 * which fails digit-length checks if we only strip non-digits from the string.
 */
export function cellToString(v: unknown): string {
  if (v == null || v === '') return '';
  if (v instanceof Date) return v.toISOString();
  if (typeof v === 'number' && Number.isFinite(v)) {
    if (Math.abs(v) >= 1e9 || Number.isInteger(v)) {
      return Math.round(v).toLocaleString('fullwide', { useGrouping: false });
    }
    return String(v);
  }
  const s = String(v).trim();
  if (/^\d+(\.\d+)?e[+-]?\d+$/i.test(s)) {
    const n = Number(s);
    if (Number.isFinite(n)) {
      return Math.round(n).toLocaleString('fullwide', { useGrouping: false });
    }
  }
  if (/^#+$/.test(s)) return '';
  return s;
}

/** Digits only from a phone-like value (keeps leading country code digits). */
export function phoneDigits(value: string): string {
  return cellToString(value).replace(/\D/g, '');
}

/** Neutralize formula-triggering prefixes on export while preserving numeric/phone strings like +919848012345. */
function safeExportCell(v: string | number | boolean | null | undefined): string | number | boolean {
  if (v == null) return '';
  if (typeof v === 'number' || typeof v === 'boolean') return v;
  const s = String(v);
  if (/^[=@\t\r]/.test(s) || (/^[+-]/.test(s) && !/^[+-]\d+(\.\d+)?$/.test(s.replace(/\s+/g, '')))) {
    return `'${s}`;
  }
  return s;
}

/** Download rows as .xlsx (Excel-compatible). */
export function downloadExcel(
  filename: string,
  rows: ExcelRow[],
  sheetName = 'Sheet1'
): void {
  const safeName = filename.endsWith('.xlsx') ? filename : `${filename}.xlsx`;
  const effectiveRows = rows.length ? rows : [{ note: 'No records' }];
  const headers = Object.keys(effectiveRows[0]);
  const sheetData: XlsxRow[] = [
    headers.map((h) => ({ value: h, fontWeight: 'bold' as const })),
    ...effectiveRows.map((row) =>
      headers.map((h) => {
        const val = safeExportCell(row[h]);
        return { value: val };
      })
    ),
  ];

  void writeXlsxFile(sheetData, {
    sheet: sheetName.slice(0, 31),
  }).toFile(safeName);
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

function parseCsvText(text: string): ExcelRow[] {
  const cleaned = text.replace(/^\ufeff/, '');
  const matrix: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < cleaned.length; i++) {
    const ch = cleaned[i];
    if (inQuotes) {
      if (ch === '"') {
        if (cleaned[i + 1] === '"') {
          cell += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\r') {
      if (cleaned[i + 1] === '\n') i++;
      row.push(cell);
      matrix.push(row);
      row = [];
      cell = '';
      if (matrix.length > MAX_UPLOAD_ROWS + 1) break;
    } else if (ch === '\n') {
      row.push(cell);
      matrix.push(row);
      row = [];
      cell = '';
      if (matrix.length > MAX_UPLOAD_ROWS + 1) break;
    } else {
      cell += ch;
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    matrix.push(row);
  }

  const nonEmpty = matrix.filter((r) => r.some((c) => c.trim() !== ''));
  if (nonEmpty.length < 2) return [];
  const headers = nonEmpty[0].map((h) => normalizeHeader(h));
  const out: ExcelRow[] = [];
  for (let i = 1; i < nonEmpty.length && out.length < MAX_UPLOAD_ROWS; i++) {
    const line = nonEmpty[i];
    const obj: ExcelRow = {};
    for (let c = 0; c < headers.length; c++) {
      if (headers[c]) obj[headers[c]] = cellToString(line[c] ?? '');
    }
    out.push(obj);
  }
  return out;
}

/**
 * Parse .xlsx or .csv File into row objects.
 * Keys are normalized (lowercase, underscores). Phone-like numbers stay as full digit strings.
 */
export async function parseExcelOrCsv(file: File): Promise<ExcelRow[]> {
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error('Spreadsheet exceeds maximum 5 MB file size limit.');
  }

  const lowerName = (file.name || '').toLowerCase();
  if (lowerName.endsWith('.csv') || file.type === 'text/csv') {
    const text = await file.text();
    return parseCsvText(text);
  }

  const matrix = await readSheet(file);
  if (!matrix.length || matrix.length < 2) return [];

  const headerCells = matrix[0] || [];
  const headers: Array<{ col: number; key: string }> = [];
  for (let col = 0; col < headerCells.length; col++) {
    const key = normalizeHeader(cellToString(headerCells[col]));
    if (key) headers.push({ col, key });
  }
  if (!headers.length) return [];

  const rows: ExcelRow[] = [];
  const maxRow = Math.min(matrix.length, MAX_UPLOAD_ROWS + 1);
  for (let r = 1; r < maxRow; r++) {
    const rawRow = matrix[r] || [];
    const out: ExcelRow = {};
    let hasValue = false;
    for (const { col, key } of headers) {
      const val = cellToString(rawRow[col]);
      if (val !== '') hasValue = true;
      out[key] = val;
    }
    if (hasValue) rows.push(out);
  }
  return rows;
}

/** Pick first matching column from normalized row keys (exact, then contains). */
export function pickField(row: ExcelRow, ...aliases: string[]): string {
  const keys = Object.keys(row);

  for (const a of aliases) {
    const key = normalizeHeader(a);
    const val = row[key];
    if (val != null && String(val).trim() !== '') return cellToString(val);
  }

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
