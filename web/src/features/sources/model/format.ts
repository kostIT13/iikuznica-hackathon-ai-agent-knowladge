import type { Citation } from "../../../entities/citation";

export const VERSION_LABEL = { current: "Действует", archived: "Архивная", future: "Будущая" };
export const FILE_PATH = /^\/api\/v1\/documents\/([A-Za-z0-9_-]+)\/versions\/([A-Za-z0-9_-]+)\/file$/;
const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeZone: "UTC" });

export function formatDate(date: string): string {
  return dateFormat.format(new Date(date + "T00:00:00Z"));
}

export function locatorLabel(locator: Citation["locator"]): string {
  if (locator.kind === "page") return [
    "Страница " + locator.page,
    locator.section ? "пункт " + locator.section : null,
    locator.part && locator.part > 1 ? "фрагмент " + locator.part : null,
  ].filter(Boolean).join(" · ");
  return [
    "Пункт " + locator.section,
    locator.part && locator.part > 1 ? "фрагмент " + locator.part : null,
    locator.subsection,
    locator.table_rows,
  ].filter(Boolean).join(" · ");
}

export function formatPeriod(from: string, to: string | null): string {
  return "С " + formatDate(from) + (to ? " по " + formatDate(to) + " (не включительно)" : "");
}
