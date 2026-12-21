import { useEffect, useMemo, useRef, useState } from "react";

export interface CommandItem {
  id: string;
  label: string;
  hint: string;
  action: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  items: CommandItem[];
  onClose: () => void;
}

export default function CommandPalette({ open, items, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      inputRef.current?.focus();
    }
  }, [open]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(needle) ||
        item.hint.toLowerCase().includes(needle),
    );
  }, [items, query]);

  if (!open) return null;

  return (
    <div className="palette-overlay" role="presentation" onClick={onClose}>
      <div
        className="command-palette"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={(event) => event.stopPropagation()}
      >
        <input
          ref={inputRef}
          type="search"
          aria-label="Command palette search"
          placeholder="搜索页面或操作（Esc 关闭）"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              onClose();
            } else if (event.key === "Enter" && filtered.length > 0) {
              event.preventDefault();
              filtered[0].action();
              onClose();
            }
          }}
        />
        <ul role="listbox" aria-label="Commands">
          {filtered.map((item) => (
            <li key={item.id} role="option" aria-selected="false">
              <button
                type="button"
                onClick={() => {
                  item.action();
                  onClose();
                }}
              >
                <strong>{item.label}</strong>
                <span>{item.hint}</span>
              </button>
            </li>
          ))}
          {filtered.length === 0 && <li className="panel-message">无匹配命令</li>}
        </ul>
      </div>
    </div>
  );
}
