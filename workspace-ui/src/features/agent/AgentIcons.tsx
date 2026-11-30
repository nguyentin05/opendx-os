// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import type { ButtonHTMLAttributes } from "react";

const paths = {
  history: "M3 12a9 9 0 1 0 2.6-6.4L3 8m0-5v5h5m4-1v5l3 2",
  new: "M12 5v14M5 12h14",
  expand: "M8 5H4v14h4m8-14h4v14h-4m-6-7h6m-3-3 3 3-3 3",
  restore: "M8 5H4v14h4m8-14h4v14h-4m0-7h-6m3-3-3 3 3 3",
  fullscreen: "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
  exit: "M4 9h5V4m11 5h-5V4M4 15h5v5m11-5h-5v5",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  close: "m6 6 12 12M18 6 6 18",
  chat: "M20 5H4v12h4l4 3v-3h8z",
  send: "M12 19V5m-6 6 6-6 6 6",
  file: "M6 3h8l4 4v14H6zM14 3v5h4m-9 5h6m-6 4h6",
  chevron: "m9 6 6 6-6 6",
  copy: "M8 8h12v12H8zM16 4H4v12",
};

export function AgentIcon({ name }: { name: keyof typeof paths }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth={name === "more" ? 3 : 1.75} strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>;
}

export function AgentIconButton({ icon, label, className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: keyof typeof paths;
  label: string;
}) {
  return <button {...props} type="button" aria-label={label} title={label}
    className={`agent-icon-button${className ? " " + className : ""}`}>
    <AgentIcon name={icon} />
  </button>;
}
