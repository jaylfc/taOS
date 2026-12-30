export interface Contact {
  id: string;
  name: string;
  email: string;
  phone: string;
  notes: string;
}

export function newId() {
  return Math.random().toString(36).slice(2, 10);
}

export const emptyContact = (): Contact => ({
  id: newId(),
  name: "",
  email: "",
  phone: "",
  notes: "",
});
