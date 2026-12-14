import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Home from "./page";

describe("landing page", () => {
  it("explains risk assessment and provides the analysis action", () => {
    render(React.createElement(Home));
    expect(screen.getByRole("heading", { name: /make a safer call/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /hybrid testing/i }).getAttribute("href")).toBe("/analyze");
    expect(screen.getByRole("tab", { name: /url analysis/i })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /community feedback/i })).toBeTruthy();
  });
});
