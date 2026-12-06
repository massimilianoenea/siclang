import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** What the screen says for an error code, in the project's language. */
export type Messages = Record<string, { title: string; text?: string }>;

const GENERIC: Messages = {
  forbidden: { title: "Non hai il permesso di farlo" },
  not_found: { title: "Non esiste più", text: "Forse qualcuno l'ha appena tolto." },
  invalid_input: { title: "Dati non validi", text: "Controlla i valori e riprova." },
  conflict: { title: "Qualcun altro l'ha cambiato nel frattempo", text: "Riprova." },
  unreachable: { title: "Il server non risponde", text: "Riprova tra poco." },
};

/** An error the API answered, marked data-sic-error for the screens' gate. */
export function Problem({ code, messages = {} }: { code: string | null; messages?: Messages }) {
  if (!code) return null;
  const m = messages[code] ?? GENERIC[code] ?? { title: "Qualcosa non è andato", text: code };
  // not shadcn/ui's destructive variant: it dims the description below a readable contrast
  return (
    <Alert data-sic-error={code} className="border-destructive/50">
      <AlertTitle className="text-destructive">{m.title}</AlertTitle>
      {m.text && <AlertDescription>{m.text}</AlertDescription>}
    </Alert>
  );
}
