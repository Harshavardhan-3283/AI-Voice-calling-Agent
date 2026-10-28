import { describe, it, expect } from "vitest";
import { normalizeIndianPhone, validateIndianPhone } from "../utils/phone";

describe("Indian Phone Validation and Normalization", () => {
  it("normalizes standard 10-digit Indian mobile numbers starting with 6, 7, 8, 9", () => {
    expect(normalizeIndianPhone("9876543210")).toBe("+919876543210");
    expect(normalizeIndianPhone("8123456789")).toBe("+918123456789");
    expect(normalizeIndianPhone("7012345678")).toBe("+917012345678");
    expect(normalizeIndianPhone("6301234567")).toBe("+916301234567");
  });

  it("normalizes numbers with existing +91 country prefix", () => {
    expect(normalizeIndianPhone("+919876543210")).toBe("+919876543210");
    expect(normalizeIndianPhone("+91 9876543210")).toBe("+919876543210");
  });

  it("normalizes numbers with 91 prefix without plus", () => {
    expect(normalizeIndianPhone("919876543210")).toBe("+919876543210");
  });

  it("normalizes numbers with 0 leading trunk prefix", () => {
    expect(normalizeIndianPhone("09876543210")).toBe("+919876543210");
  });

  it("handles formatting with spaces, hyphens, and brackets", () => {
    expect(normalizeIndianPhone("+91 98765-43210")).toBe("+919876543210");
    expect(normalizeIndianPhone("098-765-43210")).toBe("+919876543210");
    expect(normalizeIndianPhone("(+91) 98765 43210")).toBe("+919876543210");
  });

  it("rejects numbers starting with invalid digits (0-5)", () => {
    expect(normalizeIndianPhone("5123456789")).toBeNull();
    expect(normalizeIndianPhone("4123456789")).toBeNull();
    expect(normalizeIndianPhone("1234567890")).toBeNull();
  });

  it("rejects numbers that do not have 10 digits", () => {
    expect(normalizeIndianPhone("987654321")).toBeNull(); // 9 digits
    expect(normalizeIndianPhone("98765432101")).toBeNull(); // 11 digits
    expect(normalizeIndianPhone("")).toBeNull();
  });

  it("rejects non-numeric characters", () => {
    expect(normalizeIndianPhone("98765ABCD0")).toBeNull();
  });

  it("validateIndianPhone returns structured validation status", () => {
    const valid = validateIndianPhone("9876543210");
    expect(valid.isValid).toBe(true);
    expect(valid.normalized).toBe("+919876543210");

    const invalid = validateIndianPhone("12345");
    expect(invalid.isValid).toBe(false);
    expect(invalid.error).toBeDefined();
  });
});
