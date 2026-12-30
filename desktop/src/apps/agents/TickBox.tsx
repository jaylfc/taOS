import { useThemeStore } from "@/stores/theme-store";

/** A tick box in the scheme on screen: the page's own is dark, which made an
 *  empty box read as filled on a light theme. */
export function TickBox(props: Omit<React.InputHTMLAttributes<HTMLInputElement>, "type">) {
  const scheme = useThemeStore((s) => s.scheme);
  return <input {...props} type="checkbox" style={{ colorScheme: scheme }} />;
}
