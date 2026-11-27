import * as React from "react";

import { cn } from "@/lib/utils";

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      data-slot="input"
      type={type}
      className={cn(
        "h-10 min-w-0 flex-1 rounded-lg border border-[#394967] bg-[#0b1425] px-3 py-2 text-sm text-[#edf2fc] placeholder:text-[#9caac3] transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#88adff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#0a1020] disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-[#d86e7f] aria-invalid:ring-[#d86e7f]",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
