/** The line around a window in the accent colour, so windows that overlap do not run together. The window in
 *  use has the full colour. It is an outline: drawn outside the box, it moves nothing. None on a window that
 *  fills the screen. The native desktop has the same line (2 px, 55 %). */
export function windowEdge(focused: boolean, fillsScreen: boolean): string {
  if (fillsScreen) return "";
  return focused ? "outline-2 outline-accent" : "outline-2 outline-accent/55";
}
