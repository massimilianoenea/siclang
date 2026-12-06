import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** What the screen says for an error code, in the project's language. */
export type Messages = Record<string, { title: string; text?: string }>;

const GENERIC: Messages = {
  forbidden: { title: "You are not allowed to do this" },
  not_found: { title: "It no longer exists", text: "Someone may have just removed it." },
  invalid_input: { title: "Invalid data", text: "Check the values and try again." },
  conflict: { title: "Someone else changed it in the meantime", text: "Try again." },
  unreachable: { title: "The server is not responding", text: "Try again shortly." },
};

/** An error the API answered, marked data-sic-error for the screens' gate. */
export function Problem({ code, messages = {} }: { code: string | null; messages?: Messages }) {
  if (!code) return null;
  const m = messages[code] ?? GENERIC[code] ?? { title: "Something went wrong", text: code };
  // not shadcn/ui's destructive variant: it dims the description below a readable contrast
  return (
    <Alert data-sic-error={code} className="border-destructive/50">
      <AlertTitle className="text-destructive">{m.title}</AlertTitle>
      {m.text && <AlertDescription>{m.text}</AlertDescription>}
    </Alert>
  );
}
