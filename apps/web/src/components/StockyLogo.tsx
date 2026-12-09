import React from "react";

export function StockyLogo({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="Stocky Logo"
    >
      <rect width="40" height="40" rx="10" className="fill-emerald-600" />
      <path
        d="M11 26L11 16L20 11L29 16V26L20 31L11 26Z"
        stroke="white"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path d="M11 16L20 21L29 16" stroke="white" strokeWidth="2" strokeLinejoin="round" />
      <path d="M20 21V31" stroke="white" strokeWidth="2" />
      <circle cx="29" cy="12" r="3.5" className="fill-emerald-300" />
      <path d="M14.5 23.5L18 20L21.5 22.5L26 17.5" stroke="#A7F3D0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
