import { fireEvent, screen } from "@testing-library/react";

/** Opens the scope request of @taOS-dev from the list and returns its card. */
export async function openScopeRequest() {
  fireEvent.click(await screen.findByRole("button", { name: /taos-dev/i }));
  return screen.findByRole("region", { name: /scope request/i });
}
