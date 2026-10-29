import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Building2, Check, ChevronDown } from 'lucide-react';

export type SearchableSelectOption = {
  value: string;
  label: string;
};

interface SearchableSelectProps {
  value: string;
  options: SearchableSelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  className?: string;
  inputClassName?: string;
  showBuildingIcon?: boolean;
}

/**
 * Single-field combobox: type in the same input to filter options.
 * Option values (ids) are never shown — labels only.
 */
export const SearchableSelect: React.FC<SearchableSelectProps> = ({
  value,
  options,
  onChange,
  placeholder = 'Select…',
  disabled = false,
  className = '',
  inputClassName = '',
  showBuildingIcon = false,
}) => {
  const listId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [highlight, setHighlight] = useState(0);

  const selected = useMemo(
    () => options.find((o) => o.value === value) || null,
    [options, value]
  );

  const displayValue = open ? query : selected?.label || '';

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || !open) return options;
    return options.filter((o) => o.label.toLowerCase().includes(q));
  }, [options, query, open]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) {
        setOpen(false);
        setQuery('');
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  useEffect(() => {
    setHighlight((h) => (filtered.length === 0 ? 0 : Math.min(h, filtered.length - 1)));
  }, [filtered.length]);

  const openList = () => {
    if (disabled) return;
    setOpen(true);
    setQuery('');
    setHighlight(0);
  };

  const pick = (v: string) => {
    onChange(v);
    setOpen(false);
    setQuery('');
    inputRef.current?.blur();
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!open) openList();
      else setHighlight((h) => Math.min(h + 1, Math.max(filtered.length - 1, 0)));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setHighlight((h) => Math.max(h - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (!open) {
        openList();
        return;
      }
      const opt = filtered[highlight];
      if (opt) pick(opt.value);
    } else if (e.key === 'Escape') {
      setOpen(false);
      setQuery('');
    }
  };

  return (
    <div ref={rootRef} className={`relative min-w-[180px] ${className}`.trim()}>
      <div
        className={`flex items-center gap-1.5 w-full rounded-lg border bg-white px-2.5 py-1.5 ${
          open ? 'border-emerald-500 ring-1 ring-emerald-600' : 'border-zinc-200'
        } ${disabled ? 'opacity-50' : ''}`}
      >
        {showBuildingIcon ? (
          <Building2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        ) : null}
        <input
          ref={inputRef}
          type="text"
          disabled={disabled}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          value={displayValue}
          placeholder={selected?.label || placeholder}
          onFocus={openList}
          onClick={openList}
          onChange={(e) => {
            setOpen(true);
            setQuery(e.target.value);
            setHighlight(0);
          }}
          onKeyDown={onKeyDown}
          className={`flex-1 min-w-0 bg-transparent text-xs font-semibold text-zinc-900 placeholder:text-zinc-400 outline-none ${inputClassName}`.trim()}
        />
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          aria-label="Toggle options"
          onClick={() => {
            if (open) {
              setOpen(false);
              setQuery('');
            } else {
              openList();
              inputRef.current?.focus();
            }
          }}
          className="p-0.5 text-zinc-400 hover:text-zinc-700 shrink-0"
        >
          <ChevronDown className={`w-3.5 h-3.5 transition ${open ? 'rotate-180' : ''}`} />
        </button>
      </div>

      {open && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-50 mt-1 w-full min-w-[220px] max-h-56 overflow-y-auto bg-white border border-zinc-200 rounded-xl shadow-lg py-1"
        >
          {filtered.length === 0 ? (
            <li className="px-3 py-2.5 text-xs text-zinc-400">No matches</li>
          ) : (
            filtered.map((opt, idx) => {
              const active = opt.value === value;
              const hi = idx === highlight;
              return (
                <li key={opt.value} role="option" aria-selected={active}>
                  <button
                    type="button"
                    onMouseEnter={() => setHighlight(idx)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => pick(opt.value)}
                    className={`w-full flex items-center justify-between gap-2 px-3 py-2 text-left text-xs transition ${
                      hi
                        ? 'bg-zinc-900 text-white'
                        : active
                          ? 'bg-zinc-100 text-zinc-900'
                          : 'text-zinc-800 hover:bg-zinc-50'
                    }`}
                  >
                    <span className="truncate font-medium">{opt.label}</span>
                    {active ? (
                      <Check
                        className={`w-3.5 h-3.5 shrink-0 ${hi ? 'text-emerald-300' : 'text-emerald-600'}`}
                      />
                    ) : null}
                  </button>
                </li>
              );
            })
          )}
        </ul>
      )}
    </div>
  );
};

export default SearchableSelect;
