import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
}

/** Pill-style single choice (Overall / By side, side filters, speeds). Built on shadcn ToggleGroup. */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
  size = "md",
  className,
}: {
  label: string;
  value: T;
  options: SegmentOption<T>[];
  onChange: (value: T) => void;
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <ToggleGroup
      type="single"
      aria-label={label}
      value={value}
      onValueChange={(v) => v && onChange(v as T)}
      spacing={0}
      className={cn("gap-[3px] rounded-[10px] border border-line-strong bg-surface p-[3px]", className)}
    >
      {options.map((o) => (
        <ToggleGroupItem
          key={o.value}
          value={o.value}
          className={cn(
            "rounded-[7px] px-3.5 font-semibold text-subtle hover:bg-raised hover:text-foreground data-[state=on]:bg-line-strong data-[state=on]:text-foreground",
            size === "md" ? "h-[38px] text-[13px]" : "h-[34px] px-2.5 text-xs",
          )}
        >
          {o.label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}
