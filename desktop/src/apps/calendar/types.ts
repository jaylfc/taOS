export type View = "day" | "week" | "month";

export interface Person {
  name: string;
  email: string;
  status?: string;
}

export interface Calendar {
  id: string;
  name: string;
  color: string;
  is_default: boolean;
}

/** One event as a range answer gives it: a repeating one comes once per occurrence. */
export interface CalEvent {
  id: string;
  ical_uid?: string;
  calendar_id: string;
  title: string;
  /** ISO with offset, or a date for an all-day event (the end is the day after). */
  start: string;
  end: string;
  all_day: boolean;
  tzid?: string;
  location?: string;
  notes?: string;
  attendees?: Person[];
  rrule?: string;
  recurrence_id?: string;
  parent_id?: string;
  version: number;
}

/** What the editor holds. Dates are `YYYY-MM-DD`, times `HH:MM`, `endDate` is the last day. */
export interface FormValues {
  key: string;
  title: string;
  allDay: boolean;
  date: string;
  endDate: string;
  start: string;
  end: string;
  place: string;
  notes: string;
  people: string;
  calendarId: string;
  repeat: string;
  version: number;
}
