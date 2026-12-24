import { Fragment, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getJob } from "../api/client";
import type { JobDetailOut } from "../api/types";
import { DecisionControl } from "../components/decisions";
import { Icon } from "../components/icons";
import { JOB_STATUS_LABEL, WORKPLACE_LABEL, labelOf, sourceLabel } from "../components/labels";
import {
  Badge,
  ErrorBox,
  ExternalLink,
  Loading,
  PageHeader,
  Skeleton,
  TierTag,
  errorText,
  formatIst,
  safeHttpUrl,
} from "../components/ui";
import "./JobDetailPage.css";

function BackLink() {
  return (
    <Link to="/jobs" className="link job-back">
      <Icon name="chevron-left" />
      Back to jobs
    </Link>
  );
}

function DetailSkeleton() {
  return (
    <Skeleton className="job-skeleton">
      <span className="skel job-skel-title" />
      <span className="skel job-skel-company" />
      <div className="job-skel-strip">
        <span className="skel" />
        <span className="skel" />
        <span className="skel" />
        <span className="skel" />
      </div>
      <div className="job-skel-body">
        <div className="job-skel-lines">
          {Array.from({ length: 8 }, (_, i) => (
            <span key={i} className="skel" />
          ))}
        </div>
        <div className="job-skel-rail">
          <span className="skel" />
          <span className="skel" />
          <span className="skel" />
        </div>
      </div>
    </Skeleton>
  );
}

function ApplyBlock({ job }: { job: JobDetailOut }) {
  const url = job.apply_url ?? job.url;
  if (!safeHttpUrl(url)) return <span className="job-no-apply">No apply link</span>;
  return (
    <div className="job-apply phone-dock">
      <ExternalLink
        url={url}
        variant={job.status === "open" ? "primary" : "secondary"}
        describedBy="job-apply-note"
        className="job-apply-link"
      >
        Apply link
      </ExternalLink>
      <p id="job-apply-note" className="job-apply-note">
        Opens the posting in a new tab. You apply there yourself.
      </p>
    </div>
  );
}

function FactStrip({ job }: { job: JobDetailOut }) {
  const closed = job.status !== "open";
  return (
    <dl className="strip job-strip">
      <div>
        <dt>Status</dt>
        <dd>
          <Badge tone={closed ? "slate" : "green"} icon={closed ? "minus-circle" : "check-circle"}>
            {labelOf(JOB_STATUS_LABEL, job.status)}
          </Badge>
        </dd>
      </div>
      <div className="job-strip-cities">
        <dt>Cities</dt>
        <dd>
          {job.cities.length > 0 ? job.cities.join(", ") : job.location_raw || "Not stated"}
          <TierTag tier={job.location_tier} />
        </dd>
      </div>
      {job.workplace !== "unknown" && (
        <div>
          <dt>Workplace</dt>
          <dd>{labelOf(WORKPLACE_LABEL, job.workplace)}</dd>
        </div>
      )}
      <div>
        <dt>Posted</dt>
        <dd className="num">{job.posted_at ? formatIst(job.posted_at) : "Not stated"}</dd>
      </div>
    </dl>
  );
}

function Record({ job }: { job: JobDetailOut }) {
  return (
    <dl className="job-record">
      <div>
        <dt>First seen</dt>
        <dd className="num">{formatIst(job.first_seen_at)}</dd>
      </div>
      <div>
        <dt>Last seen</dt>
        <dd className="num">{formatIst(job.last_seen_at)}</dd>
      </div>
      {job.closed_at && (
        <div>
          <dt>Closed</dt>
          <dd className="num">{formatIst(job.closed_at)}</dd>
        </div>
      )}
    </dl>
  );
}

function Sources({ job }: { job: JobDetailOut }) {
  return (
    <section className="job-rail-group">
      <h2>Sources</h2>
      <ul className="job-sources">
        {job.sources.map((s) => (
          <li key={`${s.kind}-${s.source_key}`}>
            <div className="job-source-line">
              <span className="chip">{sourceLabel(s.kind)}</span>
              {safeHttpUrl(s.url) ? (
                <ExternalLink url={s.url}>Open posting</ExternalLink>
              ) : (
                <span className="job-muted">No link</span>
              )}
            </div>
            <span className="job-source-seen num">last seen {formatIst(s.last_seen_at)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* Plain text only. Each line keeps its words; a small gap goes between lines,
   and a short line that ends in a colon reads as a subheading. */
function Description({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <div className="job-description" style={{ whiteSpace: "pre-wrap" }}>
      {lines.map((line, i) => (
        <Fragment key={i}>
          {i > 0 && <span className="job-desc-gap">{"\n"}</span>}
          {isSubhead(line) ? <span className="job-desc-head">{line}</span> : line}
        </Fragment>
      ))}
    </div>
  );
}

function isSubhead(line: string): boolean {
  const t = line.trim();
  return t.length > 1 && t.length <= 60 && t.endsWith(":");
}

function Detail({ job }: { job: JobDetailOut }) {
  const hasDock = safeHttpUrl(job.apply_url ?? job.url) !== null;
  return (
    <div className={hasDock ? "has-phone-dock" : undefined}>
      <PageHeader
        title={job.title}
        meta={job.company_name}
        rule={false}
        actions={<ApplyBlock job={job} />}
        actionsClassName="job-actions"
      />
      <FactStrip job={job} />
      <div className="job-body">
        <section className="job-main">
          <h2>Description</h2>
          <Description text={job.description_text} />
        </section>
        <aside className="job-rail">
          <DecisionControl job={job} />
          <div className="job-rail-group">
            <Record job={job} />
          </div>
          <Sources job={job} />
          <div className="job-rail-group job-reserved">
            <p>Score (Phase 2)</p>
            <p>Tailored resume (Phase 3)</p>
          </div>
        </aside>
      </div>
    </div>
  );
}

export default function JobDetailPage() {
  const { id } = useParams();
  const [job, setJob] = useState<JobDetailOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    const num = Number(id);
    setLoading(true);
    setError(null);
    if (!Number.isInteger(num)) {
      setError("This job link is not valid.");
      setLoading(false);
      return;
    }
    getJob(num)
      .then((j) => live && setJob(j))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [id]);

  return (
    <div className="job-page">
      <div className="job-back-row">
        <BackLink />
      </div>
      {loading && <Loading what="the job" />}
      {loading && <DetailSkeleton />}
      {error && <ErrorBox text={error} />}
      {job && <Detail job={job} />}
    </div>
  );
}
