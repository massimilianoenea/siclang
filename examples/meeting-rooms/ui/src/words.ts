// The words of the screens, in Italian, and how values are shown.
import type { Schemas } from "./api";

export const FLOORS: Record<Schemas["Room"]["floor"], string> = { ground: "Piano terra", first: "Primo piano", second: "Secondo piano" };
export const STATES: Record<Schemas["Booking"]["state"], string> = {
  requested: "Richiesta", confirmed: "Confermata", cancelled: "Annullata", expired: "Scaduta",
};

const when = new Intl.DateTimeFormat("it-IT", { dateStyle: "medium", timeStyle: "short" });
export const time = (iso: string) => when.format(new Date(iso));
export const euro = (n: number) => new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR" }).format(n);

/** A datetime-local value (the browser's time zone) as the API's instant, and back. */
export const instant = (local: string) => (local ? new Date(local).toISOString() : null);
