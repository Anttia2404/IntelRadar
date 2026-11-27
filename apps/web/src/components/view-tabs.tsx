"use client";

import * as Tabs from "@radix-ui/react-tabs";
import { CalendarDays, ListFilter, Newspaper } from "lucide-react";
import { useRouter } from "next/navigation";

type View = "feed" | "watchlist" | "briefing";

const views: ReadonlyArray<{ id: View; label: string; icon: typeof Newspaper }> = [
  { id: "feed", label: "Intelligence Feed", icon: Newspaper },
  { id: "watchlist", label: "Watchlist", icon: ListFilter },
  { id: "briefing", label: "Bản tin ngày", icon: CalendarDays },
];

export function ViewTabs({ value }: { value: View }) {
  const router = useRouter();
  return (
    <Tabs.Root
      value={value}
      onValueChange={(next) => {
        if (next === "feed") router.push("/");
        else if (next === "watchlist" || next === "briefing") router.push(`/?view=${next}`);
      }}
      activationMode="automatic"
    >
      <Tabs.List className="tabs" aria-label="Chọn khu vực Intelligence Radar">
        {views.map(({ id, label, icon: Icon }) => (
          <Tabs.Trigger className="tab-trigger" key={id} value={id}>
            <Icon aria-hidden="true" />
            {label}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
    </Tabs.Root>
  );
}
