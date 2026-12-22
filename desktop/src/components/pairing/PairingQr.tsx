import qrcode from "qrcode-generator";

/** Light border around the code, in modules. */
const QUIET = 4;

/** A QR code drawn in the page, always dark on light in every theme so that a
 *  camera can read it. Its text is deliberately not in the accessibility tree. */
export function PairingQr({ text }: { text: string }) {
  const qr = qrcode(0, "M");
  qr.addData(text, "Byte");
  qr.make();
  const count = qr.getModuleCount();
  let path = "";
  for (let row = 0; row < count; row++) {
    for (let col = 0; col < count; col++) {
      if (qr.isDark(row, col)) path += `M${col + QUIET} ${row + QUIET}h1v1h-1z`;
    }
  }
  const size = count + QUIET * 2;
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label="QR code for pairing. Scan it with the device."
      data-testid="pairing-qr"
      shapeRendering="crispEdges"
      className="h-60 w-60 max-w-full rounded-xl border border-shell-border-strong"
    >
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}
