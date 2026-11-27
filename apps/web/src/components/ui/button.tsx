import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#88adff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#0a1020] disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-[#4978e2] text-white hover:bg-[#3d68ca]",
        secondary: "border border-[#394967] bg-[#15223a] text-[#edf2fc] hover:bg-[#1d2d49]",
        outline: "border border-[#394967] bg-transparent text-[#edf2fc] hover:bg-[#15223a]",
        ghost: "bg-transparent text-[#c4d0e5] hover:bg-[#15223a] hover:text-white",
        link: "h-auto rounded-sm bg-transparent p-0 text-[#88adff] underline-offset-4 hover:underline",
      },
      size: {
        default: "min-h-10 px-4 py-2",
        sm: "min-h-9 px-3",
        lg: "min-h-11 px-6",
        icon: "size-10 p-0",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

type ButtonProps = React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean };

function Button({ className, variant, size, asChild = false, ...props }: ButtonProps) {
  const Component = asChild ? Slot : "button";
  return <Component data-slot="button" className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

export { Button, buttonVariants };
