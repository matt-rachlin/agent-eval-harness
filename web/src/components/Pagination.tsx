interface PaginationProps {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}

export default function Pagination({
  offset,
  limit,
  total,
  onChange,
}: PaginationProps) {
  const page = Math.floor(offset / limit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + limit, total);

  const prev = () => onChange(Math.max(0, offset - limit));
  const next = () => onChange(Math.min((totalPages - 1) * limit, offset + limit));

  const btn =
    "rounded border border-zinc-300 px-2.5 py-1 text-xs font-medium text-zinc-700 hover:bg-zinc-100 disabled:cursor-not-allowed disabled:opacity-40 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-900";

  return (
    <nav
      aria-label="Pagination"
      className="flex items-center justify-between gap-3 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800"
    >
      <div className="text-xs text-zinc-500">
        {total === 0
          ? "0 results"
          : `${start}–${end} of ${total} — page ${page} / ${totalPages}`}
      </div>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          className={btn}
          onClick={prev}
          disabled={offset === 0}
          aria-label="Previous page"
        >
          Prev
        </button>
        <button
          type="button"
          className={btn}
          onClick={next}
          disabled={offset + limit >= total}
          aria-label="Next page"
        >
          Next
        </button>
      </div>
    </nav>
  );
}
