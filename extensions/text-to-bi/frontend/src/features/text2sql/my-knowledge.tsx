import { useEffect, useState } from "react"
import useSWR from "swr"
import { BookOpenIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { apiFetch, type ApiError } from "@/lib/api"
import type { OwnEntry } from "../own-knowledge/types"

type MyEntry = Pick<OwnEntry, "id" | "kind" | "name" | "concept" | "definition" | "review_status" | "active_for_agent"> & {
  dataset_name: string
  aliases: { name: string; definition: string }[]
}

const kinds: Record<string, string> = { glossary: "Thuật ngữ", metric: "Metric", expert_rule: "Quy tắc" }
const statuses: Record<string, string> = {
  pending: "Chờ xem xét", kept_own: "Giữ riêng", promoted: "Đã đưa vào kho chung",
}

export function MyKnowledge({ databaseId, busy }: { databaseId: number; busy: boolean }) {
  const [open, setOpen] = useState(false)
  const { data, error, isLoading, mutate } = useSWR<MyEntry[], ApiError>(
    open ? `/own-knowledge/my/entries?database_id=${databaseId}` : null,
    async (path: string) => (await apiFetch<{ entries: MyEntry[] }>(path)).entries,
    { revalidateOnFocus: false, refreshInterval: busy ? 2000 : 0 },
  )

  useEffect(() => {
    if (open && !busy) void mutate()
  }, [busy, open, mutate])

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <Button variant="ghost" size="sm" className="h-7 gap-1 px-2 text-xs text-muted-foreground"
        onClick={() => setOpen(true)}>
        <BookOpenIcon className="size-3.5" /> Tri thức riêng
      </Button>
      <SheetContent side="right" className="w-full sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>Tri thức riêng của tôi</SheetTitle>
          <SheetDescription>Những định nghĩa của bạn trong nguồn dữ liệu đang chọn.</SheetDescription>
        </SheetHeader>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 pb-4">
          {isLoading && <p>Đang tải tri thức riêng…</p>}
          {error && <div><p>Không tải được tri thức riêng.</p><Button variant="outline" onClick={() => mutate()}>Thử lại</Button></div>}
          {!isLoading && !error && data?.length === 0 && <p>Chưa có tri thức riêng trong nguồn dữ liệu này.</p>}
          {data?.map((entry) => (
            <article key={entry.id} className="space-y-1 rounded-lg border p-3">
              <h3 className="font-medium">{entry.name}</h3>
              {entry.aliases.length > 0 && <p className="text-xs text-muted-foreground">Tên tương đương: {entry.aliases.map((item) => item.name).join(", ")}</p>}
              <p className="text-xs text-muted-foreground">{kinds[entry.kind]} · {entry.dataset_name} · {statuses[entry.review_status]}</p>
              {entry.concept && <p className="text-sm">{entry.concept}</p>}
              <p className="whitespace-pre-wrap break-words text-sm">{entry.definition}</p>
              {entry.aliases.map((alias) => alias.definition !== entry.definition && (
                <p key={alias.name} className="whitespace-pre-wrap break-words text-sm"><span className="font-medium">{alias.name}:</span> {alias.definition}</p>
              ))}
              <p className="text-xs text-muted-foreground">{entry.active_for_agent ? "AI có thể sử dụng" : "AI chưa sử dụng"}</p>
            </article>
          ))}
        </div>
      </SheetContent>
    </Sheet>
  )
}
