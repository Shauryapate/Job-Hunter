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
    return <span className={className}>{value === "" ? <span className="f-empty">-</span> : value}</span>;
  }
  if (multiline) {
    return (
      <textarea
        aria-label={label}
        className="input input-sm block"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  return (
    <input
      type="text"
      autoComplete="off"
      aria-label={label}
      className="input input-sm"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
