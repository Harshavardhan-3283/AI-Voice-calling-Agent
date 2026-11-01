import { describe, expect, it } from "vitest";
import { normalizeLanguageCode } from "../utils/language";

describe("normalizeLanguageCode", () => {
  it("turns CRM labels and codes into language codes", () => {
    expect(normalizeLanguageCode("English")).toBe("en-IN");
    expect(normalizeLanguageCode("Telugu (తెలుగు)")).toBe("te-IN");
    expect(normalizeLanguageCode("Kannada (ಕನ್ನಡ)")).toBe("kn-IN");
    expect(normalizeLanguageCode("hi-IN")).toBe("hi-IN");
    expect(normalizeLanguageCode("od-IN")).toBe("or-IN");
  });

  it("falls back to Telugu when nothing usable is given", () => {
    expect(normalizeLanguageCode(null)).toBe("te-IN");
    expect(normalizeLanguageCode("")).toBe("te-IN");
    expect(normalizeLanguageCode("Klingon")).toBe("te-IN");
  });
});
