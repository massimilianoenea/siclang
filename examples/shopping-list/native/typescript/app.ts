// The shopping list: what each operation, query, reaction, schedule and logic of the
// specification does, on the runtime (runtime.ts). No line of the specification is
// written here: every error takes its line from the IR (a `require` by its error, the
// rest by the runtime).
import type { App, Rec, Tx } from "./runtime.ts";
import { compareText, days, equal, fold, instant } from "./runtime.ts";
import { orderForShopping } from "./ordering.ts";

// ------------------------------------------------------------------------------ rules

/** is_member (spec/households.md): me in household.members. */
const isMember = (tx: Tx, household: number) => tx.me !== null && tx.get("Household", household).members.includes(tx.me);

const householdOfList = (tx: Tx, list: number) => tx.get("ShoppingList", list).household as number;
const householdOfItem = (tx: Tx, item: number) => householdOfList(tx, tx.get("Item", item).list);

const ofList = (tx: Tx, input: { list: number }) => isMember(tx, householdOfList(tx, input.list));
const ofItem = (tx: Tx, input: { item: number }) => isMember(tx, householdOfItem(tx, input.item));
const ofRecord = (tx: Tx, input: { record: number }) => isMember(tx, householdOfList(tx, input.record));

/** The items of a list still to buy, by name (an ItemName: without case). */
const toBuy = (tx: Tx, list: number) => tx.order("Item", tx.all("Item", { list, state: "to_buy" }), ["name"]);

// ------------------------------------------------------------------------------ OrderForShopping

type Location = { aisle: number; shelf: number } | null;
const pairs = (xs: Rec[]) => xs.slice(1).map((b, i) => ({ a: xs[i], b }));
const has = (l: Location) => l !== null;
const nameKey = (r: Rec) => fold(r.name);

// ------------------------------------------------------------------------------ the application

export const app: App = {
  permissions: {
    InviteMember: (tx, i) => isMember(tx, i.household),
    CreateShoppingList: (tx, i) => isMember(tx, i.household),
    GetShoppingList: ofRecord,
    UpdateShoppingList: ofRecord,
    DeleteShoppingList: ofRecord,
    AddItem: ofList,
    MarkBought: ofItem,
    UnmarkBought: ofItem,
    RemoveItem: ofItem,
    ItemsToBuy: ofList,
    ShoppingRoute: ofList,
  },

  operations: {
    // Households
    CreateHousehold: (tx, i) => tx.create("Household", { name: i.name, members: [tx.me] }),

    InviteMember: (tx, i) => {
      const user = tx.one("User", { email: i.email });
      tx.require(user !== null, "unknown_user");
      const household = tx.get("Household", i.household);
      tx.require(!household.members.includes(user!.id), "already_member");
      tx.update("Household", household, { members: [...household.members, user!.id] });
    },

    // crud: ShoppingList, allow: is_member(record.household)
    CreateShoppingList: (tx, i) => {
      const record = tx.create("ShoppingList", { name: i.name, household: i.household });
      tx.require(isMember(tx, record.household), "forbidden");
      return record;
    },
    GetShoppingList: (tx, i) => {
      const record = tx.get("ShoppingList", i.record);
      tx.require(isMember(tx, record.household), "forbidden");
      return record;
    },
    UpdateShoppingList: (tx, i) => {
      let record = tx.get("ShoppingList", i.record);
      tx.require(isMember(tx, record.household), "forbidden", 0);
      const set: Record<string, unknown> = {};
      if (i.name !== null) set.name = i.name;
      if (i.household !== null) set.household = i.household;
      record = tx.update("ShoppingList", record, set);
      tx.require(isMember(tx, record.household), "forbidden", 1);
      return record;
    },
    DeleteShoppingList: (tx, i) => {
      const record = tx.get("ShoppingList", i.record);
      tx.require(isMember(tx, record.household), "forbidden");
      tx.delete("ShoppingList", record);
    },

    MyLists: (tx, i) => {
      const mine = tx.all("ShoppingList", {}, (l) => isMember(tx, l.household));
      return tx.page("ShoppingList", mine, ["name"], i.after, i.limit);
    },

    // Items
    AddItem: (tx, i) => {
      const existing = tx.one("Item", { list: i.list, state: "to_buy" }, (item) => tx.same("Item", "name", item.name, i.name));
      if (existing !== null) return tx.update("Item", existing, { quantity: existing.quantity + i.quantity });
      const added = tx.create("Item", { list: i.list, name: i.name, quantity: i.quantity });
      tx.emit("ItemAdded", { item: added });
      return added;
    },

    MarkBought: (tx, i) => {
      tx.apply("Item", "buy", i.item);
    },

    UnmarkBought: (tx, i) => {
      const item = tx.get("Item", i.item);
      const again = tx.one("Item", { list: item.list, state: "to_buy" },
        (x) => x.id !== item.id && tx.same("Item", "name", x.name, item.name));
      if (again !== null) {
        const merged = tx.update("Item", again, { quantity: again.quantity + item.quantity });
        tx.delete("Item", item);
        return merged;
      }
      return tx.apply("Item", "unbuy", item);
    },

    RemoveItem: (tx, i) => tx.delete("Item", i.item),

    ItemsToBuy: (tx, i) => toBuy(tx, i.list),

    // Ordering
    ShoppingRoute: (tx, i) => tx.logic("OrderForShopping", { items: toBuy(tx, i.list) }),
  },

  reactions: {
    LocateNewItem: async (tx, event) => {
      const item = tx.get("Item", event.item);
      const location = await tx.integration("ProductLocator", "locate", [item.name]);
      tx.update("Item", item, { location });
    },
  },

  schedules: {
    // Bought items disappear after a week; now - days(7) is computed only when an item
    // reaches it, as the `where` reads it.
    ArchiveBought: (tx) => {
      const at = tx.atNode({ k: "binary", op: "-" });
      let limit: number | undefined;
      const weekAgo = () => (limit ??= instant(tx.now - days(7, at), at));
      for (const item of tx.all("Item", { state: "bought" }, (x) => x.bought_at !== null && x.bought_at < weekAgo())) {
        tx.delete("Item", item);
      }
    },
  },

  logic: {
    OrderForShopping: {
      requires: {
        distinct_names: (i) => new Set(i.items.map(nameKey)).size === i.items.length,
      },
      run: orderForShopping,
      guarantees: {
        same_items: (i, o) =>
          o.length === i.items.length && equal([...o.map((r: Rec) => r.id)].sort(), [...i.items.map((r: Rec) => r.id)].sort()),
        unknown_last: (_, o) => pairs(o).every((p) => has(p.a.location) || !has(p.b.location)),
        aisles_ascending: (_, o) =>
          pairs(o).every((p) => !has(p.a.location) || !has(p.b.location) || p.a.location.aisle <= p.b.location.aisle),
        serpentine: (_, o) =>
          pairs(o).every((p) => !has(p.a.location) || !has(p.b.location) || p.a.location.aisle !== p.b.location.aisle
            || (p.a.location.aisle % 2 === 1 ? p.a.location.shelf <= p.b.location.shelf : p.a.location.shelf >= p.b.location.shelf)),
        tie_break: (_, o) =>
          pairs(o).every((p) => !equal(p.a.location, p.b.location) || compareText(nameKey(p.a), nameKey(p.b)) <= 0),
      },
    },
  },
};
