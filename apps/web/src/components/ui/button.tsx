import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-500 disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-[#065f46] text-white hover:bg-[#064e3b] hover:shadow-md",
        outline: "border border-[#b9d5c7] bg-white text-[#065f46] hover:bg-[#f0faf5]",
        ghost: "text-[#065f46] hover:bg-[#f0faf5]",
        danger: "bg-[#dc2626] text-white hover:bg-[#b91c1c]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

function Button({ className, variant, ...props }: React.ComponentProps<"button"> & VariantProps<typeof buttonVariants>) {
  return <button data-slot="button" className={cn(buttonVariants({ variant, className }))} {...props} />;
}

export { Button, buttonVariants };
