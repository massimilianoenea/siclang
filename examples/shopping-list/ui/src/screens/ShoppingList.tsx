import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "wouter";
import { api, codeOf, data } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Field } from "@/components/field";
import { Problem, type Messages } from "@/components/problem";

const MESSAGES: Messages = {
  forbidden: { title: "You are not in this household", text: "Only its members see and change its lists." },
  invalid_input: { title: "Check the item", text: "The name is 1 to 80 characters long, the quantity at least 1." },
  invalid_transition: { title: "The item has already been picked up" },
};

/** A shopping list: what is left to buy (ItemsToBuy), adding an item, ticking it off. */
export function ShoppingList({ list }: { list: number }) {
  const client = useQueryClient();
  const record = useQuery({ queryKey: ["GetShoppingList", list], queryFn: () => data(api.POST("/queries/GetShoppingList", { body: { record: list } })) });
  const items = useQuery({ queryKey: ["ItemsToBuy", list], queryFn: () => data(api.POST("/queries/ItemsToBuy", { body: { list } })) });
  const canAdd = useQuery({ queryKey: ["allowed", "AddItem", list], queryFn: () => data(api.POST("/allowed/AddItem", { body: { list } })) });
  const refresh = () => client.invalidateQueries({ queryKey: ["ItemsToBuy", list] });

  const [name, setName] = useState("");
  const [quantity, setQuantity] = useState("1");
  const add = useMutation({
    mutationFn: () => data(api.POST("/operations/AddItem", { body: { list, name, quantity: quantity === "" ? null : Number(quantity) } })),
    onSuccess: () => { setName(""); setQuantity("1"); return refresh(); },
  });
  const bought = useMutation({ mutationFn: (item: number) => data(api.POST("/operations/MarkBought", { body: { item } })), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (item: number) => data(api.POST("/operations/RemoveItem", { body: { item } })), onSuccess: refresh });

  const submit = (e: FormEvent) => { e.preventDefault(); add.mutate(); };
  const listError = codeOf(record.error) ?? codeOf(items.error);
  return (
    <>
      <header data-sic-query="GetShoppingList" className="flex flex-col gap-1">
        <h1 data-sic-record={record.data?.id} className="text-2xl font-semibold">{record.data?.name ?? "Shopping list"}</h1>
        <Link href="/" className="text-sm underline underline-offset-4">All lists</Link>
      </header>
      <Problem code={listError} messages={MESSAGES} />

      {canAdd.data?.allowed && (
        <Card data-sic="add">
          <CardHeader><CardTitle><h2>Add an item</h2></CardTitle></CardHeader>
          <CardContent>
            <form data-sic-op="AddItem" onSubmit={submit} className="flex flex-col gap-4">
              <div className="flex flex-wrap items-end gap-4">
                <Field label="Item" required>
                  {(p) => <Input {...p} data-sic-input="name" required placeholder="milk, bread..." value={name} onChange={(e) => setName(e.target.value)} />}
                </Field>
                <Field label="Quantity">
                  {(p) => <Input {...p} data-sic-input="quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />}
                </Field>
                <Button type="submit" disabled={add.isPending}>Add</Button>
              </div>
              <Problem code={codeOf(add.error)} messages={MESSAGES} />
            </form>
          </CardContent>
        </Card>
      )}

      <section aria-labelledby="to-buy" className="flex flex-col gap-3">
        <h2 id="to-buy" className="text-lg font-semibold">To buy</h2>
        <Problem code={codeOf(bought.error) ?? codeOf(remove.error)} messages={MESSAGES} />
        {items.isSuccess && items.data.length === 0 && <p className="text-muted-foreground">Nothing to buy.</p>}
        <ul aria-labelledby="to-buy" data-sic-query="ItemsToBuy" className="flex flex-col gap-2">
          {items.data?.map((item) => (
            <li key={item.id} data-sic-record={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
              <span className="flex items-center gap-2">
                <span>{item.name}</span>
                <Badge variant="secondary">× {item.quantity}</Badge>
              </span>
              <span className="flex gap-2">
                <Button variant="outline" size="sm" data-sic-op="MarkBought" onClick={() => bought.mutate(item.id)}>Got it</Button>
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button variant="destructive" size="sm" data-sic-op="RemoveItem">Remove</Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Remove the item?</AlertDialogTitle>
                      <AlertDialogDescription>{item.name} disappears from the list.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancel</AlertDialogCancel>
                      <AlertDialogAction data-sic-confirm variant="destructive" onClick={() => remove.mutate(item.id)}>Remove</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
