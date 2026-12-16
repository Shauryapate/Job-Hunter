interface Props {
  label: string;
  value: string;
  editing: boolean;
  onChange: (value: string) => void;
  multiline?: boolean;
  className?: string;
}

/** Shows plain text, or an input / textarea while editing. */
export default function EditText({ label, value, editing, onChange, multiline, className }: Props) {
  if (!editing) {
    return <span className={className}>{value === "" ? <span className="text-slate-400">-</span> : value}</span>;
  }
  if (multiline) {
    return (
      <textarea
        aria-label={label}
        className="input block min-h-[88px]"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  return (
    <input
      aria-label={label}
      className="input"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
