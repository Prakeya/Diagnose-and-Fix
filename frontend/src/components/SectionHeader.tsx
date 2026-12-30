import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { RollText } from "./RollText";

interface SectionHeaderProps {
  id?: string;
  eyebrow: string;
  title: string;
  description?: string;
  linkTo?: string;
  linkLabel?: string;
}

export function SectionHeader({
  id,
  eyebrow,
  title,
  description,
  linkTo,
  linkLabel,
}: SectionHeaderProps) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        <p className="label-mono text-muted">{eyebrow}</p>
        <h2 id={id} className="mt-1 text-2xl font-bold tracking-tight text-ink sm:text-[1.75rem]">
          {title}
        </h2>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {linkTo && linkLabel && (
        <Link
          to={linkTo}
          className="no-print inline-flex shrink-0 items-center gap-1.5 text-sm font-semibold text-brand"
        >
          <RollText text={linkLabel} />
          <ArrowRight size={15} />
        </Link>
      )}
    </div>
  );
}
