// A row of tabs that scrolls sideways by itself, never the page.
import { useEffect, useRef, type KeyboardEvent } from "react";

export interface Tab {
  key: string;
  label: string;
}

export const tabId = (id: string, index: number) => `${id}-tab-${index}`;
export const panelId = (id: string) => `${id}-panel`;

export function Tabs({
  id,
  label,
  tabs,
  chosen,
  onChoose,
}: {
  id: string;
  label: string;
  tabs: readonly Tab[];
  chosen: string;
  onChoose: (key: string) => void;
}) {
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Not scrollIntoView: that may move the page as well.
    const row = strip.current;
    const tab = row?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (row && tab) row.scrollLeft = tab.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2;
  }, [chosen, tabs.length]);

  function move(event: KeyboardEvent) {
    // Alt and Left is the browser's Back.
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const at = tabs.findIndex((tab) => tab.key === chosen);
    const places: Record<string, number | undefined> = {
      ArrowLeft: at - 1,
      ArrowRight: at + 1,
      Home: 0,
      End: tabs.length - 1,
    };
    const place = places[event.key];
    if (place === undefined) return;
    event.preventDefault();
    const index = (place + tabs.length) % tabs.length;
    const buttons = strip.current?.querySelectorAll<HTMLElement>('[role="tab"]');
    buttons?.[index]?.focus({ preventScroll: true });
    onChoose(tabs[index]!.key);
  }

  return (
    <div ref={strip} className="tabs-row scrolls" role="tablist" aria-label={label} onKeyDown={move}>
      {tabs.map((tab, index) => (
        <button
          key={tab.key}
          type="button"
          role="tab"
          id={tabId(id, index)}
          aria-selected={tab.key === chosen}
          aria-controls={panelId(id)}
          tabIndex={tab.key === chosen ? 0 : -1}
          onClick={() => onChoose(tab.key)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
