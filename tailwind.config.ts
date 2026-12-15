import type { Config } from "tailwindcss";
export default { content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"], theme: { extend: { colors: { ink: "#10223d", blue: "#315df5", muted: "#63738a", line: "#e5eaf1", canvas: "#f6f8fb" }, fontFamily: { sans: ["Arial", "sans-serif"], mono: ["ui-monospace", "monospace"] } } }, plugins: [] } satisfies Config;
