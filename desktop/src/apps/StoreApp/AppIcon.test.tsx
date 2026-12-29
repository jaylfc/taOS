import { describe, it, expect } from "vitest";
import { render, fireEvent } from "@testing-library/react";
import { AppIcon } from "./AppIcon";
import type { CatalogApp } from "./types";

const app = { id: "fooocus", name: "Fooocus", type: "image-gen", version: "1", description: "", installed: false, compat: "green" } as CatalogApp;

describe("AppIcon", () => {
  it("shows initials until a picture has really arrived, never an empty plate", () => {
    const { container } = render(<AppIcon app={app} size={44} />);
    expect(container).toHaveTextContent("FO");
    fireEvent.load(container.querySelector("img")!);
    expect(container).not.toHaveTextContent("FO");
    expect(container.querySelector("img")).not.toHaveClass("opacity-0");
  });

  it("keeps the initials when every picture fails", () => {
    const { container } = render(<AppIcon app={app} size={44} />);
    for (let img = container.querySelector("img"); img; img = container.querySelector("img")) fireEvent.error(img);
    expect(container).toHaveTextContent("FO");
  });
});
