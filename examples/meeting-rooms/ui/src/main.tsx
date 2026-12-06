import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider, useIsFetching, useIsMutating } from "@tanstack/react-query";
import { Route, Switch } from "wouter";
import { queryClient } from "./api";
import { Home } from "./screens/Home";
import { Room } from "./screens/Room";
import "./index.css";

// One <main> for every screen, busy while something loads (the gate waits for it).
function App() {
  const busy = useIsFetching() + useIsMutating() > 0;
  return (
    <main aria-busy={busy} className="mx-auto flex w-full max-w-4xl flex-col gap-6 p-4 sm:p-6">
      <Switch>
        <Route path="/" component={Home} />
        <Route path="/rooms/:room">{(p) => <Room key={p.room} room={Number(p.room)} />}</Route>
        <Route>
          <h1 className="text-2xl font-semibold">Pagina non trovata</h1>
        </Route>
      </Switch>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
