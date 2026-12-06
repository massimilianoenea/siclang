import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "wouter";
import { api, codeOf, data } from "@/api";
import { Button } from "@/components/ui/button";
import { Problem } from "@/components/problem";

/** Home: the lists of the households the user belongs to, a page at a time (MyLists). */
export function Home() {
  const lists = useInfiniteQuery({
    queryKey: ["MyLists"],
    initialPageParam: null as number | null,
    queryFn: ({ pageParam }) => data(api.POST("/queries/MyLists", { body: pageParam ? { after: pageParam } : {} })),
    getNextPageParam: (page) => page.next,
  });
  const items = lists.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <h1 className="text-2xl font-semibold">My lists</h1>
      <Problem code={codeOf(lists.error)} />
      {lists.isSuccess && items.length === 0 && <p className="text-muted-foreground">You are not on any list.</p>}
      <ul aria-label="Lists" data-sic-query="MyLists" className="flex flex-col divide-y rounded-lg border">
        {items.map((list) => (
          <li key={list.id} data-sic-record={list.id} className="p-3">
            <Link href={`/lists/${list.id}`} className="font-medium underline-offset-4 hover:underline">{list.name}</Link>
          </li>
        ))}
      </ul>
      {lists.hasNextPage && (
        <Button variant="outline" className="self-start" onClick={() => lists.fetchNextPage()}>More lists</Button>
      )}
    </>
  );
}
