"use client";
import * as Dialog from "@radix-ui/react-dialog";
import * as Tooltip from "@radix-ui/react-tooltip";
import { X, LoaderCircle } from "lucide-react";
import { useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cva } from "class-variance-authority";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

const button = cva("btn", {
  variants: {
    variant: {
      primary: "primary",
      bare: "bare",
      outline: "outline-btn",
      danger: "danger",
    },
  },
  defaultVariants: { variant: "primary" },
});
export function Button({
  variant,
  className,
  busy,
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "bare" | "outline" | "danger";
  busy?: boolean;
}) {
  return (
    <button
      disabled={busy || disabled}
      className={twMerge(clsx(button({ variant }), className))}
      {...props}
    >
      {busy && <LoaderCircle className="spin" size={17} />}
      {children}
    </button>
  );
}
export function IconButton({
  label,
  children,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button
          type="button"
          className={clsx("icon-btn", className)}
          aria-label={label}
          {...props}
        >
          {children}
        </button>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content className="tip" sideOffset={6}>
          {label}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}
export function Modal({
  title,
  close,
  children,
  wide = false,
  drawer,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  wide?: boolean;
  drawer?: "left" | "right";
}) {
  const origin = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="scrim" />
        <Dialog.Content
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            const current = document.activeElement;
            origin.current = current instanceof HTMLElement ? current : null;
          }}
          onCloseAutoFocus={(event) => {
            // Controlled dialogs have no mounted Radix Trigger to restore.
            if (
              origin.current?.isConnected &&
              !document.querySelector('[role="dialog"][data-state="open"]')
            ) {
              event.preventDefault();
              origin.current.focus({ preventScroll: true });
            }
          }}
          className={clsx("modal", wide && "wide", drawer && "drawer", drawer)}
        >
          <div className="modal-title">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close asChild>
              <button type="button" className="icon-btn" aria-label="Close">
                <X />
              </button>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Logo({ mark = false }: { mark?: boolean }) {
  return (
    <span className="brand">
      <svg width="34" height="34" viewBox="0 0 36 36" fill="none" aria-hidden>
        <rect width="36" height="36" rx="10" fill="currentColor" />
        <path
          d="M9 8.5h12.5l5 5v6M9 8.5v18h9M14 14h5M14 18h2"
          stroke="white"
          strokeWidth="2.15"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="22" cy="22" r="4.8" stroke="white" strokeWidth="2.15" />
        <path
          d="m25.7 25.6 3.2 3.1"
          stroke="white"
          strokeWidth="2.15"
          strokeLinecap="round"
        />
      </svg>
      {!mark && "DocLens"}
    </span>
  );
}
export function Peaks() {
  return (
    <svg
      className="peaks"
      viewBox="0 0 680 300"
      fill="none"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden
    >
      <rect width="680" height="300" fill="#dce6f9" />
      <circle cx="494" cy="82" r="41" fill="#edaa67" />
      <path
        d="M0 153 88 96l35 25 36-4 48-41 22 18 24-12 64 58 39 7 75-35 53 20 70-33 54 16 72-45v230H0"
        fill="#a5bbe6"
      />
      <path
        d="M0 196 118 151l41-25 29-4 65-61 43 36 30-10 32-47 24 19 23 37 15 4 48 55 26-12 58 12 128 61v84H0Z"
        fill="#627fc4"
      />
      <path
        d="m149 140 39-18 65-61 43 36-39-19-9 26-10-11-11 28-4-14-33 31 13-17Z M290 117l36-30 32-47 24 19 23 37 15 4 25 32-49-30-18-28-3 16-17-30-10 48-4-22-16 22-10-2Z"
        fill="#f6f8ff"
      />
      <path
        d="M0 109 58 133l68 53 81 22 61 1 103-47 33 8 95-24 15-10 47 2 119-41v203H0"
        fill="#3457a8"
      />
      <path
        d="M0 193 143 227l140 14 81-11 62-24 104-15 150-37v146H0"
        fill="#153878"
      />
      <path d="M99 249q217-11 438-4l-82 10 176 26H41Z" fill="#bdcfec" />
      <path
        d="M0 225q55 2 257 51l136 24H0Zm680-21-84 17-92 47-125 32h301Z"
        fill="#10285c"
      />
      <g fill="#10285c">
        {Array.from({ length: 77 }, (_, i) => {
          const x = (i * 83) % 684;
          const h = 17 + ((i * 43) % 45);
          const y = x < 370 ? 235 + x * 0.22 : 292 - (x - 370) * 0.28;
          return (
            <path
              key={i}
              transform={`translate(${x} ${y}) scale(${h / 52})`}
              d="M0-54-9-31-5-33-14-15-9-17-18 0h36L9-17l5 2-9-18 4 2Z"
            />
          );
        })}
      </g>
      <g stroke="#254276" strokeWidth="2.5" strokeLinecap="round">
        <path d="M78 51q8-2 13 4 4-8 11-8M124 66q6-1 10 3 2-6 8-6M110 31q4 0 8 3 4-5 8-5" />
      </g>
    </svg>
  );
}
