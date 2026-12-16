interface Props {
  name: string;
  summary: string;
  phase: number;
}

export default function PlaceholderPage({ name, summary, phase }: Props) {
  return (
    <section className="card">
      <h1 className="text-2xl font-semibold">{name}</h1>
      <p className="mt-2 text-slate-600 dark:text-slate-400">{summary}</p>
      <p className="mt-4 inline-block rounded-full bg-slate-100 px-3 py-1 text-sm font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
        Coming in Phase {phase}
      </p>
    </section>
  );
}
