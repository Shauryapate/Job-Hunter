import { Icon } from "../components/icons";
import { PageHeader } from "../components/ui";

interface Props {
  name: string;
  summary: string;
  phase: number;
}

export default function PlaceholderPage({ name, summary, phase }: Props) {
  return (
    <section>
      <PageHeader
        title={name}
        tags={
          <p className="coming">
            <Icon name="clock" />
            {`Coming in Phase ${phase}`}
          </p>
        }
      />
      <p className="placeholder-summary">{summary}</p>
    </section>
  );
}
