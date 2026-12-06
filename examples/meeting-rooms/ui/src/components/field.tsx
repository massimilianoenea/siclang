import { useId, type ReactNode } from "react";
import { Label } from "@/components/ui/label";

/** A label, a hint between the label and the control, the control. */
export function Field({ label, hint, required, children }: {
  label: string; hint?: string; required?: boolean; children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-1 basis-48 flex-col gap-2">
      <Label htmlFor={id}>
        {label}
        {required && <span aria-hidden="true" className="text-muted-foreground">*</span>}
      </Label>
      {hint && <p id={`${id}-hint`} className="text-sm text-muted-foreground">{hint}</p>}
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
    </div>
  );
}
