"use client";

import { useEffect, useId, useMemo, useState, type FormEvent } from "react";
import { apiFetch, postJson } from "@/lib/api";
import type { CatalogCommand, CommandField } from "@/lib/types";
import { Button, Card, ErrorText, inputClass } from "./ui";

type Value = string | boolean;

function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function initialValue(field: CommandField): Value {
  switch (field.kind) {
    case "bool":
      return typeof field.default === "boolean" ? field.default : false;
    case "choice":
      return String(field.default ?? field.choices[0]?.value ?? "");
    case "unix_time":
      return toLocalInput(new Date(Date.now() + 10 * 60 * 1000));
    default:
      return field.default == null ? "" : String(field.default);
  }
}

function buildArgs(fields: CommandField[], values: Record<string, Value>): Record<string, unknown> {
  const args: Record<string, unknown> = {};
  for (const field of fields) {
    const value = values[field.name];
    if (field.kind === "bool") {
      args[field.name] = Boolean(value);
    } else if (typeof value === "string" && value.trim() !== "") {
      args[field.name] =
        field.kind === "unix_time" ? Math.floor(new Date(value).getTime() / 1000) : Number(value);
    }
  }
  return args;
}

export default function CommandConsole({ onQueued }: { onQueued: () => void }) {
  const [catalog, setCatalog] = useState<CatalogCommand[] | null>(null);
  const [selected, setSelected] = useState("");
  const [values, setValues] = useState<Record<string, Value>>({});
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const selectId = useId();
  const confirmId = useId();

  useEffect(() => {
    apiFetch<CatalogCommand[]>("/team/commands/catalog")
      .then(setCatalog)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const command = useMemo(() => catalog?.find((c) => c.name === selected) ?? null, [catalog, selected]);

  const choose = (name: string) => {
    setSelected(name);
    setConfirm("");
    setMessage("");
    setError("");
    const next = catalog?.find((c) => c.name === name);
    setValues(next ? Object.fromEntries(next.fields.map((f) => [f.name, initialValue(f)])) : {});
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!command) return;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await postJson("/team/commands", {
        command: command.name,
        args: buildArgs(command.fields, values),
        confirm: command.risky ? confirm : undefined,
      });
      setMessage(`Queued “${command.label}”. It goes out in the next pass, before student images.`);
      setConfirm("");
      onQueued();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const available = catalog?.filter((c) => c.available) ?? [];
  const unavailable = catalog?.filter((c) => !c.available) ?? [];

  return (
    <Card title="Uplink commands">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1 text-sm">
          <label htmlFor={selectId}>Command</label>
          <select id={selectId} value={selected} onChange={(e) => choose(e.target.value)} className={inputClass}>
            <option value="">Choose a command…</option>
            {available.map((c) => (
              <option key={c.name} value={c.name}>
                {c.label}
              </option>
            ))}
            {unavailable.length > 0 && (
              <optgroup label="Not available yet">
                {unavailable.map((c) => (
                  <option key={c.name} value={c.name}>
                    {c.label}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        </div>

        {command && !command.available && (
          <p className="text-sm text-yellow-200 bg-yellow-900/30 rounded p-3">{command.unavailable_reason}</p>
        )}

        {command && command.available && (
          <>
            {command.handling && (
              <p className="text-xs text-gray-400">
                Handling on PVDX: <span className="text-gray-200">{command.handling}</span> · {command.data_bytes} data bytes
              </p>
            )}
            {command.note && <p className="text-sm text-gray-400">{command.note}</p>}
            {command.fields.length === 0 && <p className="text-sm text-gray-400">This command has no settings.</p>}
            {command.fields.map((field) => (
              <FieldInput
                key={field.name}
                field={field}
                value={values[field.name] ?? initialValue(field)}
                onChange={(v) => setValues((prev) => ({ ...prev, [field.name]: v }))}
              />
            ))}
            {command.risky && (
              <div className="flex flex-col gap-1 text-sm">
                <label htmlFor={confirmId}>
                  This command can disrupt PVDX. Type <code className="text-[#41afaa]">{command.name}</code> to confirm.
                </label>
                <input
                  id={confirmId}
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  className={inputClass}
                  autoComplete="off"
                />
              </div>
            )}
            <Button
              type="submit"
              tone={command.risky ? "danger" : "primary"}
              disabled={busy || (command.risky && confirm !== command.name)}
            >
              Queue command
            </Button>
          </>
        )}

        {message && <p className="text-sm text-green-300" aria-live="polite">{message}</p>}
        <ErrorText>{error}</ErrorText>
      </form>
    </Card>
  );
}

function FieldInput({ field, value, onChange }: { field: CommandField; value: Value; onChange: (v: Value) => void }) {
  const id = useId();
  if (field.kind === "bool") {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
        {field.label}
      </label>
    );
  }
  let input;
  if (field.kind === "choice") {
    input = (
      <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)} className={inputClass}>
        {field.choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </select>
    );
  } else if (field.kind === "unix_time") {
    input = (
      <input id={id} type="datetime-local" value={String(value)} onChange={(e) => onChange(e.target.value)} className={inputClass} />
    );
  } else {
    input = (
      <input
        id={id}
        type="number"
        value={String(value)}
        onChange={(e) => onChange(e.target.value)}
        min={field.minimum ?? undefined}
        max={field.maximum ?? undefined}
        step={field.kind === "int" ? 1 : "any"}
        className={inputClass}
      />
    );
  }
  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={id}>{field.label}</label>
      {input}
      {field.help && <span className="text-xs text-gray-400">{field.help}</span>}
    </div>
  );
}
