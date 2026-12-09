import { act, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { DICTS, ENUMS, I18nProvider, LANGS, LOCALES, useI18n } from "./i18n";

const schema = readFileSync(resolve(process.cwd(), "src/lib/api/schema.d.ts"), "utf8");

/** Values of a string-literal union in the generated OpenAPI types, e.g. ShipmentStatus. */
function enumValues(name: string): string[] {
  const m = schema.match(new RegExp(`^\\s+${name}: ((?:"[A-Za-z_]+"(?: \\| )?)+);`, "m"));
  if (!m) throw new Error(`enum ${name} not found in schema.d.ts`);
  return [...m[1].matchAll(/"([A-Za-z_]+)"/g)].map((x) => x[1]);
}

const API_ENUMS = ["ShipmentStatus", "AlertEventType", "ZoneType", "UserRole", "DeviceType", "CompanyType"];

describe("translations", () => {
  it("offers every language the API accepts", () => {
    expect(LANGS.map((l) => l.code).sort()).toEqual(enumValues("Language").sort());
    for (const l of LANGS) expect(LOCALES[l.code]).toBeTruthy();
  });

  it.each(Object.keys(DICTS))("%s has a non-empty string for every key", (lang) => {
    const dict = DICTS[lang as keyof typeof DICTS] as Record<string, string>;
    expect(Object.keys(dict).sort()).toEqual(Object.keys(DICTS.en).sort());
    for (const [key, value] of Object.entries(dict)) expect(value.trim(), key).not.toBe("");
  });

  it("actually translates Nepali and Chinese (not copies of English)", () => {
    for (const lang of ["ne", "zh"] as const) {
      const same = Object.keys(DICTS.en).filter((k) => (DICTS[lang] as Record<string, string>)[k] === (DICTS.en as Record<string, string>)[k]);
      // A few brand names/units may legitimately match; most strings must differ.
      expect(same.length / Object.keys(DICTS.en).length).toBeLessThan(0.1);
    }
  });

  it.each(API_ENUMS)("labels every %s value in every language", (name) => {
    for (const value of enumValues(name)) {
      for (const lang of Object.keys(ENUMS)) {
        expect(ENUMS[lang as keyof typeof ENUMS][value], `${lang}.${value}`).toBeTruthy();
      }
    }
  });
});

function Probe() {
  const { t, te, lang, setLang } = useI18n();
  return (
    <div>
      <span data-testid="lang">{lang}</span>
      <span data-testid="title">{t("dashboard.title")}</span>
      <span data-testid="status">{te("IN_TRANSIT")}</span>
      <span data-testid="unknown">{te("SOMETHING_NEW")}</span>
      <button onClick={() => setLang("zh")}>zh</button>
    </div>
  );
}

describe("I18nProvider", () => {
  it("uses the user's preferred language and switches at runtime", () => {
    render(<I18nProvider userLang="ne"><Probe /></I18nProvider>);
    expect(screen.getByTestId("lang")).toHaveTextContent("ne");
    expect(screen.getByTestId("title")).toHaveTextContent(DICTS.ne["dashboard.title"]);
    expect(screen.getByTestId("status")).toHaveTextContent(ENUMS.ne.IN_TRANSIT);

    act(() => screen.getByText("zh").click());
    expect(screen.getByTestId("title")).toHaveTextContent(DICTS.zh["dashboard.title"]);
    expect(document.documentElement.lang).toMatch(/^zh/);
  });

  it("shows unknown enum values verbatim instead of crashing", () => {
    render(<I18nProvider userLang="en"><Probe /></I18nProvider>);
    expect(screen.getByTestId("unknown")).toHaveTextContent("SOMETHING_NEW");
  });
});
