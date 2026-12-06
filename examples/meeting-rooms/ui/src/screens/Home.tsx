import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "wouter";
import { api, codeOf, data, type Schemas } from "@/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger, AlertDialogDescription,
} from "@/components/ui/alert-dialog";
import { Field } from "@/components/field";
import { Problem, type Messages } from "@/components/problem";
import { FLOORS } from "@/words";

const MESSAGES: Messages = {
  conflict: { title: "Esiste già una sala con questo nome" },
  forbidden: { title: "Non hai il permesso di farlo" },
  restricted: { title: "La sala ha delle prenotazioni e non si può eliminare", text: "Puoi lasciarla fuori servizio." },
  not_found: { title: "La sala non esiste più" },
};

/** Home: the rooms out of service, and a new room. */
export function Home() {
  const client = useQueryClient();
  const out = useQuery({ queryKey: ["OutOfService"], queryFn: () => data(api.POST("/queries/OutOfService", { body: {} })) });
  const remove = useMutation({
    mutationFn: (record: number) => data(api.POST("/operations/DeleteRoom", { body: { record } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["OutOfService"] }),
  });
  return (
    <>
      <h1 className="text-2xl font-semibold">Sale riunioni</h1>
      <section aria-labelledby="out" className="flex flex-col gap-3">
        <h2 id="out" className="text-lg font-semibold">Fuori servizio</h2>
        <Problem code={codeOf(out.error) ?? codeOf(remove.error)} messages={MESSAGES} />
        {out.isSuccess && out.data.length === 0 && <p className="text-muted-foreground">Nessuna sala fuori servizio.</p>}
        <ul aria-labelledby="out" data-sic-query="OutOfService" className="flex flex-col gap-2">
          {out.data?.map((room) => (
            <li key={room.id} data-sic-record={room.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
              <Link href={`/rooms/${room.id}`} className="font-medium underline-offset-4 hover:underline">{room.name}</Link>
              <DeleteRoom room={room} onConfirm={() => remove.mutate(room.id)} />
            </li>
          ))}
        </ul>
      </section>
      <CreateRoom />
    </>
  );
}

export function DeleteRoom({ room, onConfirm }: { room: Schemas["Room"]; onConfirm: () => void }) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="destructive" size="sm" data-sic-op="DeleteRoom">Elimina sala</Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Eliminare la sala?</AlertDialogTitle>
          <AlertDialogDescription>{room.name} sparisce con la sua storia.</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Annulla</AlertDialogCancel>
          <AlertDialogAction data-sic-confirm variant="destructive" onClick={onConfirm}>Elimina sala</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function CreateRoom() {
  const empty = { name: "", floor: "", capacity: "", price: "", active: true };
  const [form, setForm] = useState(empty);
  const set = (k: keyof typeof empty) => (e: { target: { value: string; checked?: boolean } }) =>
    setForm({ ...form, [k]: k === "active" ? !!e.target.checked : e.target.value });
  const create = useMutation({
    mutationFn: () => data(api.POST("/operations/CreateRoom", { body: {
      name: form.name, floor: form.floor as Schemas["Room"]["floor"], capacity: Number(form.capacity),
      price_per_hour: Number(form.price), active: form.active,
    } })),
    onSuccess: () => setForm(empty),
  });
  const submit = (e: FormEvent) => { e.preventDefault(); create.mutate(); };
  return (
    <Card>
      <CardHeader><CardTitle><h2>Nuova sala</h2></CardTitle></CardHeader>
      <CardContent>
        <form data-sic-op="CreateRoom" onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <Field label="Nome" required>{(p) => <Input {...p} data-sic-input="name" required value={form.name} onChange={set("name")} />}</Field>
            <Field label="Piano" required>
              {(p) => (
                <NativeSelect {...p} data-sic-input="floor" required value={form.floor} onChange={set("floor")}>
                  <NativeSelectOption value="">—</NativeSelectOption>
                  {Object.entries(FLOORS).map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}
                </NativeSelect>
              )}
            </Field>
            <Field label="Capienza" required>{(p) => <Input {...p} data-sic-input="capacity" type="number" min={1} required value={form.capacity} onChange={set("capacity")} />}</Field>
            <Field label="Prezzo orario (€)" required>{(p) => <Input {...p} data-sic-input="price_per_hour" type="number" min={0} step="0.01" required value={form.price} onChange={set("price")} />}</Field>
            <label className="flex h-9 items-center gap-2 text-sm">
              <input type="checkbox" data-sic-input="active" className="size-4 accent-primary" checked={form.active} onChange={set("active")} />
              Attiva
            </label>
            <Button type="submit" disabled={create.isPending}>Crea sala</Button>
          </div>
          <Problem code={codeOf(create.error)} messages={MESSAGES} />
          {create.isSuccess && (
            <p role="status" className="text-sm">
              Sala creata: <Link href={`/rooms/${create.data.id}`} className="underline underline-offset-4">{create.data.name}</Link>
            </p>
          )}
        </form>
      </CardContent>
    </Card>
  );
}
