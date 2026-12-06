# Database migrations

When the specification changes, the schema of the database that serves it changes: a
new entity is a new table, a new field a new column. A database in production already
has its data, and must be brought from the previous schema to the current one without
losing it. This is what migrations do.

The move from one schema to the other is mechanical translation of what the
specification says, so SicLang writes it: the database pack (`postgres@0.1`,
[`targets/postgres/migrate.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/postgres/migrate.py)) writes the SQL. Applying it
to a database, keeping track of what is already applied, deciding when to do it in the
deploy (a job before the servers, a pipeline step, by hand) belongs to the project, with
the tool it chooses: SicLang puts the migrations in the build in the format those tools
read, and nothing else.

## The `migrations/` folder

The migrations live in the project, versioned with the specification:

```text
examples/shopping-list/
  migrations/
    0001_init.sql        # the schema from scratch
    0002_note.sql        # the next specification change
    schema.json          # the schema after the last migration
```

Each file is written once, when the specification changes, and is never modified again:
a database that has already applied it would not read it again. `schema.json` is the
schema the migrations produce, so `sic` knows where the next one starts from.

## `sic migrate`

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py migrate examples/shopping-list --name note
```

`sic migrate` compares the schema the specification asks for with `schema.json` and
writes the next migration. The first time it writes the whole schema. It is run when a
version of the specification goes to a database that already has data, not at every
change: between one version and the next, the tests and development mode use a fresh
schema every time.

The schema is that of the tables, not of the text: moving an entity within the file, or
adding prose above it, changes nothing and writes no migrations.

Most of a migration is stated by the specification change:

| In the specification | In the migration |
| --- | --- |
| a new entity | `CREATE TABLE`, with its foreign keys and its indexes |
| a new optional field | `ADD COLUMN` |
| a new required field with `default` | `ADD COLUMN ... DEFAULT`: the existing records take the default |
| a field that becomes required, with `default` | the records without a value take the default, then `SET NOT NULL` |
| a field that becomes optional | `DROP NOT NULL` |
| an `Integer` that becomes `Decimal` | `ALTER COLUMN ... TYPE` |
| new values of an enum or of the states | the `CHECK` constraint rewritten |
| `on_delete` changed | the foreign key rewritten |
| a `many<...>` added or removed | the trigger that removes deleted ids, rewritten |
| `unlinkable` added or removed | the id's `DEFAULT` changed: new records take random ids (or from the sequence again). The existing records keep their ids, which still follow the order in which they were created: renumbering them, if needed, belongs to the project |

What the change cannot say is what happened to what is no longer there: was it renamed
(the data stays) or removed (the data is lost)? `sic migrate` does not guess: it stops
and asks to be told.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py migrate examples/shopping-list --name rename --rename Household.color=colour --rename Tag=Label
```

| Option | What it says |
| --- | --- |
| `--rename Entity=New` | an entity renamed: the table changes name, the data stays |
| `--rename Entity.field=new` | a field renamed (of the entity under its new name) |
| `--rename Entity.field.value=new` | a value of an enum or of the states renamed: the records that have it move to the new one |
| `--drop Entity`, `--drop Entity.field` | removed, with its data |

## Errors

| Code | When |
| --- | --- |
| `E0520` | a required field without `default`, new or previously optional: the existing records need a value. Give a `default` in the specification |
| `E0521` | an entity or a field that is no longer there, without `--rename` or `--drop` |
| `E0522` | the type of a field changes and the existing values do not convert: add a new field and remove the old one |
| `E0523` | a value of an enum or of the states is no longer there, and records may have it: rename it to another value |
| `E0524` | there are migrations but `schema.json` is missing |
| `W0524` | the specification's schema is no longer that of the last migration: `sic build` and `sic migrate --check` (which exits with 1) say so |
| `W0525` | `sic build`, on a database: a read with conditions or an ordering the database cannot evaluate, or a `unique` or an invariant it cannot check. The app evaluates them record by record, which is slow on a large table; rewrite the rule in a form the database evaluates |

## In the build

If the project has `migrations/`, the target packs bring them into the build in the
format established tools read. The server does not apply them: it starts on a database
that already has the schema.

| Target | In the build | For example, applied by |
| --- | --- | --- |
| TypeScript | `drizzle/<name>.sql` and `drizzle/meta/_journal.json` | `drizzle-kit migrate` (with `drizzle.config.ts` and `DATABASE_URL`) |
| Rust | `migrations/V<n>__<name>.sql` | the refinery CLI, Flyway, or any tool that applies them in order |

Without `migrations/` the build is the usual one, and the database must already have the
schema.

## The test

[`tests/check_migrations.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_migrations.py) changes the shopping list
four times (new fields with and without a default, a new entity, a field and an entity
renamed, a field that becomes required, an entity removed) and checks that:

- what the specification cannot say stops `sic migrate` with its code;
- on Postgres the four migrations applied one after the other, with records written in
  between, keep the records and reach the same catalog as the schema of the last
  specification written from scratch: tables, columns, types, constraints, indexes,
  triggers, functions;
- `drizzle-kit migrate` applies the TypeScript build's `drizzle/` folder on an empty
  database, only once, and reaches that catalog; the Rust build's `V<n>__<name>.sql`
  files, applied in order, reach it too;
- the servers answer on the migrated database without migrating it themselves.

## Limits

- A rename is stated, not recognized: even when a field disappears and one of the same
  type appears in the same entity, `sic migrate` asks.
- Data is transformed only in the ways in the table: a value computed from other fields,
  or a field split in two, do not yet have a way to be stated in the specification.
- The names of the indexes of a renamed table stay the ones from before.
