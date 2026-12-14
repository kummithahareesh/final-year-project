import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthCard } from "./auth-card";

afterEach(() => vi.unstubAllGlobals());

describe("sign-in card", () => {
  it("offers email login and password visibility controls", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ json: async () => ({ user: null, google_auth_enabled: true, mock_auth_enabled: false }) }));
    render(React.createElement(AuthCard));
    expect(await screen.findByRole("button", { name: /sign in with email/i })).toBeTruthy();
    const password = screen.getByPlaceholderText("Enter your password") as HTMLInputElement;
    expect(password.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    await waitFor(() => expect(password.type).toBe("text"));
    expect(screen.getByRole("button", { name: /log in/i })).toBeTruthy();
  });

  it("submits full registration details and returns to sign-in after success", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ json: async () => ({ user: null, google_auth_enabled: false }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ message: "Account created successfully. Sign in to continue." }) });
    vi.stubGlobal("fetch", fetchMock);
    render(React.createElement(AuthCard));
    fireEvent.click(await screen.findByRole("button", { name: /sign up/i }));
    fireEvent.change(screen.getByPlaceholderText("Your name"), { target: { value: "Test User" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your email"), { target: { value: "test@example.test" } });
    fireEvent.change(screen.getByPlaceholderText("At least 7 characters"), { target: { value: "testpass" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your password again"), { target: { value: "testpass" } });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));
    expect((await screen.findByRole("status")).textContent).toMatch(/account created successfully/i);
    expect(fetchMock).toHaveBeenLastCalledWith("http://localhost:8000/api/v1/auth/register", expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ email: "test@example.test", name: "Test User", password: "testpass", confirm_password: "testpass" }),
    }));
    expect(screen.getByPlaceholderText("Enter your password")).toBeTruthy();
  });

  it("keeps mismatched signup passwords on the registration form", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ json: async () => ({ user: null, google_auth_enabled: false }) });
    vi.stubGlobal("fetch", fetchMock);
    render(React.createElement(AuthCard));
    fireEvent.click(await screen.findByRole("button", { name: /sign up/i }));
    fireEvent.change(screen.getByPlaceholderText("Your name"), { target: { value: "Test User" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your email"), { target: { value: "test@example.test" } });
    fireEvent.change(screen.getByPlaceholderText("At least 7 characters"), { target: { value: "testpass" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your password again"), { target: { value: "different" } });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/must match/i);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shows invalid credentials and stays on the sign-in form", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ json: async () => ({ user: null, google_auth_enabled: false }) })
      .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: { message: "Email or password is incorrect." } }) });
    vi.stubGlobal("fetch", fetchMock);
    render(React.createElement(AuthCard));
    fireEvent.change(await screen.findByPlaceholderText("Enter your email"), { target: { value: "user@example.test" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), { target: { value: "wrongpass" } });
    fireEvent.click(screen.getByRole("button", { name: /log in/i }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/email or password is incorrect/i);
    expect(screen.getByPlaceholderText("Enter your password")).toBeTruthy();
  });
});
