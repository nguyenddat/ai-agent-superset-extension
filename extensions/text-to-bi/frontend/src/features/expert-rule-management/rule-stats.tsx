import { useMemo } from "react"
import { ArrowRightIcon, CircleXIcon, ScaleIcon } from "lucide-react"

import { ColumnBars } from "@/components/stat-charts"
import { Coverage, RankList, ShareBar } from "@/components/stat-bars"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"
import { Link, pageHref } from "@/lib/navigation"

import { useDictionarySummary } from "../data-dictionary/api"
import { allDatasets } from "../data-dictionary/dataset-groups"
import { useRulesOfDatasets } from "./api"
import { RULE_STATES, ruleState, type RuleState } from "./labels"

const TOP = 5

// Same colors as the glossary card for the states both share; the bar keeps this order.
const ORDER: RuleState[] = ["active", "changed", "draft", "stale", "revoked"]
const COLORS: Record<RuleState, string> = {
  active: "var(--chart-1)",
  changed: "var(--chart-2)",
  draft: "var(--chart-3)",
  stale: "var(--chart-4)",
  revoked: "var(--muted-foreground)",
}

// The standalone card covers one connection; here it covers every dataset the user may read, which the backend only
// lists one dataset at a time, so the card reads each dataset's rules.
export function RuleStatsCard() {
  const { data: summary, error: summaryError } = useDictionarySummary()
  const datasets = useMemo(() => (summary ? allDatasets(summary) : null), [summary])
  const { data: byDataset, error: rulesError } = useRulesOfDatasets(
    datasets ? datasets.map((dataset) => dataset.dataset_id) : null,
  )
  const error = summaryError ?? rulesError
  const rules = byDataset ? [...byDataset.values()].flat() : undefined

  const states = new Map<RuleState, number>()
  for (const rule of rules ?? []) states.set(ruleState(rule), (states.get(ruleState(rule)) ?? 0) + 1)
  const live = (rules ?? []).filter((rule) => rule.serving && rule.is_discoverable)
  const content = [
    { name: "Điều kiện", value: live.reduce((sum, rule) => sum + (rule.serving?.conditions.length ?? 0), 0) },
    { name: "Ngoại lệ", value: live.reduce((sum, rule) => sum + (rule.serving?.exceptions.length ?? 0), 0) },
    { name: "Ví dụ", value: live.reduce((sum, rule) => sum + (rule.serving?.examples.length ?? 0), 0) },
    { name: "Thuật ngữ", value: live.reduce((sum, rule) => sum + (rule.serving?.glossary_term_ids.length ?? 0), 0) },
    { name: "Metric", value: live.reduce((sum, rule) => sum + (rule.serving?.metric_refs.length ?? 0), 0) },
  ]
  const tables = new Map(datasets?.map((dataset) => [dataset.dataset_id, dataset]))
  const perTable = new Map<number, number>()
  for (const rule of live) perTable.set(rule.dataset_id, (perTable.get(rule.dataset_id) ?? 0) + 1)
  const top = [...perTable].sort(([, a], [, b]) => b - a).slice(0, TOP)
  const rulesHref = pageHref({ section: "rules" })

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Quy tắc AI đang áp dụng</CardTitle>
        {rules && rules.length > 0 ? (
          <CardDescription>
            {live.length} quy tắc còn hiệu lực trên {perTable.size} bảng.
          </CardDescription>
        ) : null}
        <CardAction>
          <Button variant="ghost" size="sm" nativeButton={false} render={<Link href={rulesHref} />}>
            Mở quy tắc
            <ArrowRightIcon data-icon="inline-end" />
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-5">
        {error ? (
          <Alert variant="destructive">
            <CircleXIcon />
            <AlertDescription>{error.message}</AlertDescription>
          </Alert>
        ) : !rules ? (
          <Skeleton className="h-72" />
        ) : rules.length === 0 ? (
          <Empty className="flex-1 p-4">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <ScaleIcon />
              </EmptyMedia>
              <EmptyTitle>Chưa có quy tắc</EmptyTitle>
              <EmptyDescription>Ghi lại cách chuyên gia hiểu dữ liệu, như thế nào là Ngày nắng nóng.</EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button size="sm" variant="outline" nativeButton={false} render={<Link href={rulesHref} />}>
                Thêm quy tắc
              </Button>
            </EmptyContent>
          </Empty>
        ) : (
          <>
            <Coverage
              label="Quy tắc"
              unit="quy tắc"
              doneLabel="AI đang áp dụng"
              done={live.length}
              total={rules.length}
              large
            />
            <ShareBar
              label="Trạng thái quy tắc"
              unit="quy tắc"
              parts={ORDER.map((state) => ({
                key: state,
                label: RULE_STATES[state].label,
                value: states.get(state) ?? 0,
                color: COLORS[state],
              }))}
            />
            <div className="flex flex-col gap-4 border-t pt-4">
              <ColumnBars title="Nội dung của các quy tắc còn hiệu lực" unit="mục" rows={content} height={140} />
              {top.length ? (
                <div className="flex flex-col gap-2">
                  <h3 className="text-sm font-medium">Bảng nhiều quy tắc nhất</h3>
                  <RankList
                    unit="quy tắc"
                    items={top.map(([id, count]) => {
                      const table = tables.get(id)
                      return {
                        id,
                        label: table?.display_name ?? "Bảng đã xóa",
                        title: table
                          ? `${table.schema_name ? `${table.schema_name}.` : ""}${table.table_name}`
                          : String(id),
                        value: count,
                        href: pageHref({ section: "rules", dataset: id }),
                      }
                    })}
                  />
                </div>
              ) : null}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
