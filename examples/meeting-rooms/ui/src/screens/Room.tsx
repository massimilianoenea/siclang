import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation } from "wouter";
import { ApiError, api, codeOf, data, type Schemas } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Field } from "@/components/field";
import { Problem, type Messages } from "@/components/problem";
import { DeleteRoom } from "@/screens/Home";
import { FLOORS, STATES, euro, instant, time } from "@/words";

const MESSAGES: Messages = {
  not_found: { title: "Questa sala non esiste" },
  forbidden: { title: "Non hai il permesso di farlo" },
  conflict: { title: "Esiste già una sala con questo nome" },
  restricted: { title: "La sala ha delle prenotazioni e non si può eliminare", text: "Puoi metterla fuori servizio." },
  room_out_of_service: { title: "La sala è fuori servizio", text: "Non si possono fare nuove prenotazioni per questa sala." },
  bad_interval: { title: "Orario non valido", text: "La fine deve venire dopo l'inizio, al massimo otto ore dopo." },
  organizer_invited: { title: "Chi organizza non va messo tra gli invitati" },
  room_too_small: { title: "La sala non ha posto per tutti gli invitati" },
  not_a_request: { title: "Si può allungare solo una richiesta non ancora confermata" },
  room_busy: { title: "La sala è già occupata in quell'orario", text: "C'è già una prenotazione confermata che si sovrappone." },
  too_late: { title: "Troppo tardi per confermare", text: "La prenotazione è già cominciata." },
  invalid_transition: { title: "Questa prenotazione non può passare a quello stato" },
};

/** For each error, the inputs it speaks of (x-sic-error-fields): marked aria-invalid. */
const FIELDS: Record<string, string[]> = {
  bad_interval: ["starts_at", "ends_at", "booking", "by"],
  organizer_invited: ["attendees"],
  room_too_small: ["attendees"],
  not_a_request: ["booking"],
};
const invalid = (error: unknown, input: string) => (error instanceof ApiError && FIELDS[error.code]?.includes(input)) || undefined;

/** A room: its details, booking it, its bookings, changing and deleting it. */
export function Room({ room }: { room: number }) {
  const client = useQueryClient();
  const [, go] = useLocation();
  const record = useQuery({ queryKey: ["GetRoom", room], queryFn: () => data(api.POST("/queries/GetRoom", { body: { record: room } })) });
  const bookings = useQuery({ queryKey: ["RoomBookings", room], queryFn: () => data(api.POST("/queries/RoomBookings", { body: { room } })) });
  const confirmed = useQuery({ queryKey: ["ConfirmedCount", room], queryFn: () => data(api.POST("/queries/ConfirmedCount", { body: { room } })) });
  const canUpdate = useQuery({ queryKey: ["allowed", "UpdateRoom", room], queryFn: () => data(api.POST("/allowed/UpdateRoom", { body: { record: room } })) });
  const canDelete = useQuery({ queryKey: ["allowed", "DeleteRoom", room], queryFn: () => data(api.POST("/allowed/DeleteRoom", { body: { record: room } })) });
  const refresh = () => client.invalidateQueries({ predicate: (q) => q.queryKey[1] === room || q.queryKey[0] === "RoomBookings" });

  const confirm = useMutation({ mutationFn: (booking: number) => data(api.POST("/operations/ConfirmBooking", { body: { booking } })), onSuccess: refresh });
  const cancel = useMutation({ mutationFn: (booking: number) => data(api.POST("/operations/CancelBooking", { body: { booking } })), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => data(api.POST("/operations/DeleteRoom", { body: { record: room } })), onSuccess: () => go("/") });

  const r = record.data;
  return (
    <>
      <header data-sic-query="GetRoom" className="flex flex-col gap-1">
        <h1 data-sic-record={r?.id} className="text-2xl font-semibold">{r?.name ?? "Sala"}</h1>
        <Link href="/" className="text-sm underline underline-offset-4">Pagina iniziale</Link>
      </header>
      <Problem code={codeOf(record.error)} messages={MESSAGES} />
      {r && (
        <>
          <Card data-sic="details">
            <CardContent>
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                <Detail label="Piano" value={FLOORS[r.floor]} />
                <Detail label="Capienza" value={`${r.capacity} persone`} />
                <Detail label="Prezzo orario" value={euro(r.price_per_hour)} />
                <Detail label="Attiva" value={r.active ? "Sì" : "No"} />
                <Detail label="Prenotazioni confermate" value={confirmed.data ?? "—"} />
              </dl>
            </CardContent>
          </Card>
          <RequestBooking room={room} onDone={refresh} />
          <ExtendBooking bookings={bookings.data ?? []} onDone={refresh} />
          {canUpdate.data?.allowed && <UpdateRoom room={r} onDone={refresh} />}
        </>
      )}

      <section aria-labelledby="bookings" className="flex flex-col gap-3">
        <h2 id="bookings" className="text-lg font-semibold">Prenotazioni della sala</h2>
        <Problem code={codeOf(confirm.error) ?? codeOf(cancel.error) ?? codeOf(bookings.error)} messages={MESSAGES} />
        {bookings.isSuccess && bookings.data.length === 0 && <p className="text-muted-foreground">Nessuna prenotazione per questa sala.</p>}
        <ul aria-labelledby="bookings" data-sic-query="RoomBookings" className="flex flex-col gap-2">
          {bookings.data?.map((b) => (
            <li key={b.id} data-sic-record={b.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{b.title}</span>
                <Badge variant="secondary">{STATES[b.state]}</Badge>
                <span className="text-sm text-muted-foreground">{time(b.starts_at)}</span>
              </span>
              <span className="flex gap-2">
                <Button variant="outline" size="sm" data-sic-op="ConfirmBooking" onClick={() => confirm.mutate(b.id)}>Conferma</Button>
                <Button variant="outline" size="sm" data-sic-op="CancelBooking" onClick={() => cancel.mutate(b.id)}>Annulla</Button>
              </span>
            </li>
          ))}
        </ul>
      </section>

      {r && canDelete.data?.allowed && (
        <div className="flex flex-col gap-3">
          <Problem code={codeOf(remove.error)} messages={MESSAGES} />
          <div><DeleteRoom room={r} onConfirm={() => remove.mutate()} /></div>
        </div>
      )}
    </>
  );
}

function Detail({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

function RequestBooking({ room, onDone }: { room: number; onDone: () => void }) {
  const colleagues = useQuery({ queryKey: ["Colleagues"], queryFn: () => data(api.POST("/queries/Colleagues", { body: {} })) });
  const empty = { title: "", starts: "", ends: "", attendees: [] as number[] };
  const [form, setForm] = useState(empty);
  const request = useMutation({
    mutationFn: () => data(api.POST("/operations/RequestBooking", { body: {
      room, title: form.title, starts_at: instant(form.starts)!, ends_at: instant(form.ends)!, attendees: form.attendees,
    } })),
    onSuccess: () => { setForm(empty); onDone(); },
  });
  const toggle = (id: number, on: boolean) =>
    setForm({ ...form, attendees: (colleagues.data ?? []).map((u) => u.id).filter((x) => (x === id ? on : form.attendees.includes(x))) });
  const submit = (e: FormEvent) => { e.preventDefault(); request.mutate(); };
  const bad = (k: string) => invalid(request.error, k);
  return (
    <Card>
      <CardHeader><CardTitle><h2>Prenota la sala</h2></CardTitle></CardHeader>
      <CardContent>
        <form data-sic-op="RequestBooking" onSubmit={submit} className="flex flex-col gap-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Titolo" required>{(p) => <Input {...p} data-sic-input="title" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
            <Field label="Inizio" required>{(p) => <Input {...p} data-sic-input="starts_at" type="datetime-local" required aria-invalid={bad("starts_at")} value={form.starts} onChange={(e) => setForm({ ...form, starts: e.target.value })} />}</Field>
            <Field label="Fine" required>{(p) => <Input {...p} data-sic-input="ends_at" type="datetime-local" required aria-invalid={bad("ends_at")} value={form.ends} onChange={(e) => setForm({ ...form, ends: e.target.value })} />}</Field>
          </div>
          <fieldset data-sic-input="attendees" data-sic-query="Colleagues" aria-invalid={bad("attendees")} aria-describedby="attendees-hint"
            className="flex flex-col gap-2 rounded-md border p-3 aria-invalid:border-destructive">
            <legend className="px-1 text-sm font-medium">Invitati</legend>
            <p id="attendees-hint" className="text-sm text-muted-foreground">Scegli tra i colleghi chi partecipa; tu non conti tra gli invitati.</p>
            <div className="flex flex-wrap gap-x-6 gap-y-2">
              {colleagues.data?.map((u) => (
                <label key={u.id} data-sic-record={u.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" value={u.id} className="size-4 accent-primary" checked={form.attendees.includes(u.id)}
                    onChange={(e) => toggle(u.id, e.target.checked)} />
                  {u.email}
                </label>
              ))}
            </div>
          </fieldset>
          <Button type="submit" className="self-start" disabled={request.isPending}>Prenota</Button>
          <Problem code={codeOf(request.error)} messages={MESSAGES} />
        </form>
      </CardContent>
    </Card>
  );
}

function ExtendBooking({ bookings, onDone }: { bookings: Schemas["Booking"][]; onDone: () => void }) {
  const [booking, setBooking] = useState("");
  const [minutes, setMinutes] = useState("");
  const extend = useMutation({
    mutationFn: () => data(api.POST("/operations/ExtendBooking", { body: { booking: Number(booking), by: Number(minutes) * 60_000 } })),
    onSuccess: () => { setBooking(""); setMinutes(""); onDone(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); extend.mutate(); };
  const bad = (k: string) => invalid(extend.error, k);
  return (
    <Card>
      <CardHeader><CardTitle><h2>Allunga una richiesta</h2></CardTitle></CardHeader>
      <CardContent>
        <form data-sic-op="ExtendBooking" onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <Field label="Richiesta da allungare" required>
              {(p) => (
                <NativeSelect {...p} data-sic-input="booking" required aria-invalid={bad("booking")} value={booking} onChange={(e) => setBooking(e.target.value)}>
                  <NativeSelectOption value="">—</NativeSelectOption>
                  {bookings.map((b) => <NativeSelectOption key={b.id} value={b.id}>{b.title}, {time(b.starts_at)}</NativeSelectOption>)}
                </NativeSelect>
              )}
            </Field>
            <Field label="Allunga di (minuti)" hint="La richiesta deve restare entro le otto ore dall'inizio." required>
              {(p) => <Input {...p} data-sic-input="by" data-sic-unit="minutes" type="number" min={1} required aria-invalid={bad("by")} value={minutes} onChange={(e) => setMinutes(e.target.value)} />}
            </Field>
            <Button type="submit" disabled={extend.isPending}>Allunga</Button>
          </div>
          <Problem code={codeOf(extend.error)} messages={MESSAGES} />
        </form>
      </CardContent>
    </Card>
  );
}

function UpdateRoom({ room, onDone }: { room: Schemas["Room"]; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const start = { name: room.name, floor: room.floor as string, capacity: String(room.capacity), price: String(room.price_per_hour), active: room.active };
  const [form, setForm] = useState(start);
  const update = useMutation({
    mutationFn: () => data(api.POST("/operations/UpdateRoom", { body: {
      record: room.id, name: form.name, floor: form.floor as Schemas["Room"]["floor"], capacity: Number(form.capacity),
      price_per_hour: Number(form.price), active: form.active,
    } })),
    onSuccess: () => { setOpen(false); onDone(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); update.mutate(); };
  if (!open) {
    return <div><Button variant="outline" data-sic-opens="UpdateRoom" onClick={() => { setForm(start); setOpen(true); }}>Modifica la sala</Button></div>;
  }
  return (
    <Card>
      <CardHeader><CardTitle><h2>Modifica la sala</h2></CardTitle></CardHeader>
      <CardContent>
        <form data-sic-op="UpdateRoom" onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <Field label="Nome">{(p) => <Input {...p} data-sic-input="name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
            <Field label="Piano">
              {(p) => (
                <NativeSelect {...p} data-sic-input="floor" value={form.floor} onChange={(e) => setForm({ ...form, floor: e.target.value })}>
                  {Object.entries(FLOORS).map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}
                </NativeSelect>
              )}
            </Field>
            <Field label="Capienza">{(p) => <Input {...p} data-sic-input="capacity" type="number" min={1} value={form.capacity} onChange={(e) => setForm({ ...form, capacity: e.target.value })} />}</Field>
            <Field label="Prezzo orario (€)">{(p) => <Input {...p} data-sic-input="price_per_hour" type="number" min={0} step="0.01" value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} />}</Field>
            <label className="flex h-9 items-center gap-2 text-sm">
              <input type="checkbox" data-sic-input="active" className="size-4 accent-primary" checked={form.active} onChange={(e) => setForm({ ...form, active: e.target.checked })} />
              Attiva
            </label>
          </div>
          <div className="flex gap-2">
            <Button type="submit" disabled={update.isPending}>Salva</Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Lascia stare</Button>
          </div>
          <Problem code={codeOf(update.error)} messages={MESSAGES} />
        </form>
      </CardContent>
    </Card>
  );
}
