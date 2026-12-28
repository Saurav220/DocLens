import "@fontsource-variable/manrope";
import "@fontsource-variable/source-serif-4";
import "./styles.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "DocLens · Document workspace",
  description: "Ask your documents. Verify every answer.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
