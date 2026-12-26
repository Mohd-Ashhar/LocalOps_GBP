"use client";

import { useId, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

import { Icon } from "./icon";

/** A label, its control, and help or an error below it. */
export function Field({ label, help, children }: { label: ReactNode; help?: ReactNode; children: ReactNode }) {
  return (
    <div>
      <label>
        <span className="mb-1 block font-medium">{label}</span>
        {children}
      </label>
      {help && <p className="mt-1 text-meta text-muted">{help}</p>}
    </div>
  );
}

/** A filter: its name is read out, and the chosen value says the rest. Coloured while it narrows the list. */
export function FilterSelect({
  label,
  value,
  className = "",
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  return (
    <select
      aria-label={label}
      value={value}
      {...props}
      className={`field max-w-full ${value ? "border-accent! bg-accent-soft font-medium text-accent" : ""} ${className}`}
    >
      {children}
    </select>
  );
}

/** Searches on Enter, or when you leave the field, so that every letter does not ask the server. */
export function SearchInput({
  label,
  value,
  onSearch,
  className = "",
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "value"> & { label: string; value: string; onSearch: (text: string) => void }) {
  const [text, setText] = useState(value);
  const [known, setKnown] = useState(value);
  if (known !== value) {
    setKnown(value); // changed from outside, for example by "Clear filters"
    setText(value);
  }
  const search = (words: string) => words.trim() !== value && onSearch(words.trim());
  return (
    <span className={`relative block ${className}`}>
      <Icon name="search" className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted" />
      <input
        type="search"
        aria-label={label}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          if (!event.target.value) search(""); // the clear button of the browser
        }}
        onKeyDown={(event) => event.key === "Enter" && search(text)}
        onBlur={() => search(text)}
        {...props}
        className="field w-full pl-8"
      />
    </span>
  );
}

/** A checkbox with an explanation that does not become part of its name. */
export function Choice({ label, help, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode; help?: ReactNode }) {
  const id = useId();
  return (
    <div className="flex items-start gap-2.5">
      <input id={id} type="checkbox" aria-describedby={help ? `${id}-help` : undefined} {...props} className="mt-0.5" />
      <div>
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        {help && (
          <p id={`${id}-help`} className="text-muted">
            {help}
          </p>
        )}
      </div>
    </div>
  );
}
