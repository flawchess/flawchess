import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { Slot } from "radix-ui"

import { cn } from "@/lib/utils"

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center rounded-lg border border-transparent bg-clip-padding text-sm font-medium whitespace-nowrap transition-all outline-none select-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 active:translate-y-px disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20 dark:aria-invalid:border-destructive/50 dark:aria-invalid:ring-destructive/40 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        // Primary CTA — solid brand fill (brown in the classic theme). The single high-emphasis
        // button style. Pairs with "brand-outline" as the secondary action.
        default:
          "bg-brand-brown text-brand-foreground hover:bg-brand-brown-hover aria-expanded:bg-brand-brown-hover",
        outline:
          "border-border bg-background hover:bg-muted hover:text-foreground aria-expanded:bg-muted aria-expanded:text-foreground dark:border-input dark:bg-input/30 dark:hover:bg-input/50",
        "brand-outline":
          "border-brand-brown-light/50 bg-background text-brand-brown-light hover:bg-brand-brown/10 hover:text-brand-brown-highlight hover:border-brand-brown-highlight aria-expanded:bg-brand-brown/10 dark:bg-input/30 dark:border-brand-brown-light/60 dark:hover:bg-brand-brown/15",
        // brand-outline in a caller-supplied accent: the caller sets `--btn-accent` (a
        // theme.ts color) through `style`. Text, icon and resting border take the accent,
        // hover fills with a tint of it and brings the border to full strength. Used by the
        // analysis Best (green) and Punish (blue) buttons, whose colors match board arrows.
        "accent-outline":
          "border-(--btn-accent)/50 bg-background text-(--btn-accent) hover:border-(--btn-accent) hover:bg-(--btn-accent)/15 aria-expanded:bg-(--btn-accent)/15 dark:bg-input/30 dark:hover:bg-(--btn-accent)/15",
        secondary:
          "bg-secondary text-secondary-foreground hover:brightness-(--hover-brightness) aria-expanded:bg-secondary aria-expanded:text-secondary-foreground",
        ghost:
          "hover:bg-muted hover:text-foreground aria-expanded:bg-muted aria-expanded:text-foreground dark:hover:bg-muted/50",
        destructive:
          "bg-destructive/10 text-destructive hover:bg-destructive/20 focus-visible:border-destructive/40 focus-visible:ring-destructive/20 dark:bg-destructive/20 dark:hover:bg-destructive/30 dark:focus-visible:ring-destructive/40",
        link: "text-primary underline-offset-4 hover:underline",
        // Board-controls tile (the /analysis desktop bar): a resting overlay fill (white on dark themes, ink on light ones) with a
        // hairline edge, so it reads as a button before any hover, and a BRIGHTER fill on
        // hover/open (ghost's dark:hover:bg-muted/50 darkened it). Same classes in both themes.
        "board-tile":
          "border-card-edge bg-tint/7 text-tile-ink hover:bg-tint/14 hover:text-foreground active:bg-tint/20 aria-expanded:bg-tint/14 aria-expanded:text-foreground",
      },
      size: {
        default:
          "h-8 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        xs: "h-6 gap-1 rounded-[min(var(--radius-md),10px)] px-2 text-xs in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3",
        sm: "h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.8rem] in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-9 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-3 has-data-[icon=inline-start]:pl-3",
        icon: "size-8",
        "icon-xs":
          "size-6 rounded-[min(var(--radius-md),10px)] in-data-[slot=button-group]:rounded-lg [&_svg:not([class*='size-'])]:size-3",
        "icon-sm":
          "size-7 rounded-[min(var(--radius-md),12px)] in-data-[slot=button-group]:rounded-lg",
        "icon-lg": "size-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
