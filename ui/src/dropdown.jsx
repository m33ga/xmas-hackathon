import { Children, isValidElement, useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";

// A drop-in for <select>: same <option> children, same onChange(event) with event.target.value.
// The browser's own list looks dated and differs on every system, so the list is drawn here.
// A hidden native <select> keeps the value for forms (name) and for scripts that set .value.

function optionsOf(children) {
  const out = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child) || child.type !== "option") return;
    const label = Children.toArray(child.props.children).join("");
    out.push({ value: String(child.props.value ?? label), label, disabled: !!child.props.disabled });
  });
  return out;
}

export function Dropdown({
  value,
  defaultValue,
  onChange,
  name,
  className = "",
  children,
  "aria-label": ariaLabel,
  ...rest
}) {
  const options = optionsOf(children);
  const controlled = value !== undefined;
  const [own, setOwn] = useState(String(defaultValue ?? options[0]?.value ?? ""));
  const current = controlled ? String(value) : own;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef(null);
  const native = useRef(null);
  const listId = useId();
  const typed = useRef({ text: "", at: 0 });
  const selected = options.find((o) => o.value === current) || options[0];

  const choose = (v) => {
    if (!controlled) setOwn(v);
    if (native.current) native.current.value = v;
    onChange?.({ target: { value: v, name } });
  };
  const pick = (i) => {
    const o = options[i];
    if (!o || o.disabled) return;
    choose(o.value);
    setOpen(false);
    root.current?.querySelector("button")?.focus();
  };
  const step = (from, dir) => {
    for (let k = 1; k <= options.length; k++) {
      const i = (from + dir * k + options.length * k) % options.length;
      if (!options[i].disabled) return i;
    }
    return from;
  };

  useEffect(() => {
    if (!open) return;
    setActive(Math.max(0, options.findIndex((o) => o.value === current)));
    const away = (e) => root.current && !root.current.contains(e.target) && setOpen(false);
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  useEffect(() => {
    if (open) root.current?.querySelector(`[data-i="${active}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [open, active]);

  const onKey = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) return setOpen(true);
      setActive((i) => step(i, e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      open ? pick(active) : setOpen(true);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
    } else if (e.key === "Tab") {
      setOpen(false);
    } else if (e.key.length === 1 && /\S/.test(e.key)) {
      const now = Date.now();
      const t = typed.current;
      t.text = (now - t.at < 700 ? t.text : "") + e.key.toLowerCase();
      t.at = now;
      const i = options.findIndex((o) => !o.disabled && o.label.toLowerCase().startsWith(t.text));
      if (i >= 0) (open ? setActive(i) : choose(options[i].value));
    }
  };

  return (
    <span className={"dd" + (open ? " open" : "")} ref={root}>
      <button
        type="button"
        className={"dd-btn " + className}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={ariaLabel ? `${ariaLabel}: ${selected?.label ?? ""}` : undefined}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={onKey}
        {...rest}
      >
        <span className="dd-value">{selected?.label}</span>
        <ChevronDown size={18} aria-hidden="true" className="dd-chev" />
      </button>
      {open && (
        <ul className="dd-list" role="listbox" id={listId} aria-label={ariaLabel}>
          {options.map((o, i) => (
            <li
              key={o.value + i}
              data-i={i}
              role="option"
              aria-selected={o.value === current}
              aria-disabled={o.disabled || undefined}
              className={(i === active ? "active " : "") + (o.disabled ? "disabled" : "")}
              onPointerEnter={() => !o.disabled && setActive(i)}
              onPointerDown={(e) => e.preventDefault()}
              onClick={(e) => {
                // the dropdown usually sits in a <label>: keep the label from clicking the button again
                e.preventDefault();
                e.stopPropagation();
                pick(i);
              }}
            >
              <span>{o.label}</span>
              {o.value === current && <Check size={16} aria-hidden="true" />}
            </li>
          ))}
        </ul>
      )}
      <select
        ref={native}
        className="dd-native"
        name={name}
        aria-label={ariaLabel}
        aria-hidden="true"
        tabIndex={-1}
        value={current}
        onChange={(e) => choose(e.target.value)}
      >
        {children}
      </select>
    </span>
  );
}
