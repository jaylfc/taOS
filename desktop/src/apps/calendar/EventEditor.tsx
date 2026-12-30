/** New event and edit. Only what was changed is sent. */
import { useId } from "react";
import { Dialog } from "@/components/look/Dialog";
import { PillButton } from "@/components/look/PillButton";
import { Toggle } from "@/components/look/Toggle";
import { cn } from "@/lib/utils";
import { BOX, Field, Input, Problem } from "./fields";
import { REPEATS } from "./form";
import type { CalendarWrites, Editing } from "./use-calendar-writes";
import type { Calendar, FormValues } from "./types";

export function EventEditor({ editing, calendars, writes }: { editing: Editing; calendars: Calendar[]; writes: CalendarWrites }) {
  const { values: v, original, problem } = editing;
  const formId = useId();
  const set = <K extends keyof FormValues>(field: K) => (value: FormValues[K]) => writes.change(field, value);
  const repeats = original.repeat && !REPEATS.some((r) => r.value === original.repeat)
    ? [...REPEATS, { value: original.repeat, text: "Custom" }]
    : REPEATS;
  const when = (label: string, dateField: "date" | "endDate", timeField: "start" | "end", word: string) => (
    <Field label={label}>
      <div className="flex gap-2 max-[379px]:flex-col">
        <Input label={`${word} date`} type="date" value={v[dateField]} onChange={(e) => set(dateField)(e.target.value)} />
        {!v.allDay && (
          <Input label={`${word} time`} type="time" value={v[timeField]} onChange={(e) => set(timeField)(e.target.value)} className="w-32 shrink-0 min-[380px]:max-md:w-40 max-[379px]:w-full" />
        )}
      </div>
    </Field>
  );
  return (
    <Dialog
      title={original.key ? "Edit Event" : "New Event"}
      onClose={writes.close}
      busy={writes.saving}
      className="w-[32rem]"
      actions={(
        <>
          <PillButton onClick={writes.close} disabled={writes.saving}>Cancel</PillButton>
          <PillButton variant="primary" type="submit" form={formId} disabled={writes.saving}>
            {writes.saving ? "Saving..." : "Save"}
          </PillButton>
        </>
      )}
    >
      <form id={formId} noValidate className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); writes.save(); }}>
        <Field label="Title">
          <Input label="Title" autoFocus value={v.title} maxLength={500} placeholder="What is it?" onChange={(e) => set("title")(e.target.value)} />
        </Field>
        <div className="flex min-h-9 items-center justify-between">
          <span aria-hidden="true" className="text-[14px]">All day</span>
          <Toggle label="All day" checked={v.allDay} onChange={set("allDay")} />
        </div>
        {when("Starts", "date", "start", "Start")}
        {when("Ends", "endDate", "end", "End")}
        <div className="flex flex-wrap gap-2">
          {calendars.length > 0 && (
            <Field label="Calendar" className="flex-1">
              <select aria-label="Calendar" className={BOX} value={v.calendarId} onChange={(e) => set("calendarId")(e.target.value)}>
                {calendars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </Field>
          )}
          <Field label="Repeats" className="flex-1">
            <select aria-label="Repeats" className={BOX} value={v.repeat} onChange={(e) => set("repeat")(e.target.value)}>
              {repeats.map((r) => <option key={r.value} value={r.value}>{r.text}</option>)}
            </select>
          </Field>
        </div>
        <Field label="Place">
          <Input label="Place" value={v.place} maxLength={500} onChange={(e) => set("place")(e.target.value)} />
        </Field>
        <Field label="People">
          <Input label="People" value={v.people} placeholder="Sam <sam@example.org>, Alex" onChange={(e) => set("people")(e.target.value)} />
        </Field>
        <Field label="Notes">
          <textarea aria-label="Notes" rows={3} maxLength={20000} value={v.notes} onChange={(e) => set("notes")(e.target.value)} className={cn(BOX, "h-auto py-2 max-md:h-auto")} />
        </Field>
        <Problem>{problem}</Problem>
      </form>
    </Dialog>
  );
}
