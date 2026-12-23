import type { ReactNode } from "react";
import type { Bullet, Fact, FactsBank } from "../api/types";
import EditText from "./EditText";

interface Props {
  facts: FactsBank;
  editing: boolean;
  /** Called with a function that mutates a copy of the facts. */
  onEdit: (mutate: (draft: FactsBank) => void) => void;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="f-section">
      <h2 className="f-heading">{title}</h2>
      {children}
    </section>
  );
}

function None() {
  return <p className="f-none">Nothing found.</p>;
}

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="btn-ghost btn-sm f-act" aria-label={label} onClick={onClick}>
      Remove
    </button>
  );
}

function Chips({ items, title }: { items: string[]; title: string }) {
  if (items.length === 0) return null;
  return (
    <>
      {items.map((x) => (
        <span key={`${title}-${x}`} className={title === "number" ? "chip chip-num" : "chip"} title={title}>
          {x}
        </span>
      ))}
    </>
  );
}

function BulletRow(props: {
  bullet: Bullet;
  editing: boolean;
  onText: (text: string) => void;
  onRemove: () => void;
}) {
  const { bullet, editing, onText, onRemove } = props;
  return (
    <li className="frow frow-text">
      <span className="fact-id f-id">{bullet.id}</span>
      <div className="f-val">
        <EditText
          label={`Bullet ${bullet.id}`}
          value={bullet.text}
          editing={editing}
          multiline
          onChange={onText}
        />
        <div className="f-tags">
          <Chips items={bullet.numbers} title="number" />
          <Chips items={bullet.terms} title="term" />
        </div>
      </div>
      {editing && <RemoveButton label={`Remove bullet ${bullet.id}`} onClick={onRemove} />}
    </li>
  );
}

function FactRow(props: {
  fact: Fact;
  editing: boolean;
  label: string;
  /** Show the kind ("Link", "Tool") in its own column. Skill items span it. */
  kind?: boolean;
  onText: (text: string) => void;
  onRemove?: () => void;
}) {
  const { fact, editing, label, kind = true, onText, onRemove } = props;
  return (
    <li className={kind ? "frow" : "frow frow-text"}>
      <span className="fact-id f-id">{fact.id}</span>
      {kind && <span className="f-kind">{label}</span>}
      <div className="f-val">
        <EditText label={`${label} ${fact.id}`} value={fact.text} editing={editing} onChange={onText} />
      </div>
      {editing && onRemove && <RemoveButton label={`Remove ${label.toLowerCase()} ${fact.id}`} onClick={onRemove} />}
    </li>
  );
}

function LabeledField(props: {
  label: string;
  /** What the owner sees. The aria-label on the input stays the full label. */
  shown: string;
  value: string;
  editing: boolean;
  onChange: (v: string) => void;
}) {
  return (
    <div className="fld">
      <dt className="f-kind">{props.shown}</dt>
      <dd className="f-val">
        <EditText label={props.label} value={props.value} editing={props.editing} onChange={props.onChange} />
      </dd>
    </div>
  );
}

function Entry({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <div className="entry">
      {id && <span className="fact-id f-id">{id}</span>}
      <dl className="fields">{children}</dl>
    </div>
  );
}

const cap = (k: string) => k.charAt(0).toUpperCase() + k.slice(1);

const shownName = (k: string) => (k === "cgpa" ? "CGPA" : cap(k));

export default function FactsView({ facts, editing, onEdit }: Props) {
  const c = facts.contact;
  return (
    <div className="facts">
      <Section title="Contact">
        <Entry>
          {(["name", "email", "phone", "location"] as const).map((k) => (
            <LabeledField
              key={k}
              label={`Contact ${k}`}
              shown={shownName(k)}
              value={c[k]}
              editing={editing}
              onChange={(v) => onEdit((d) => void (d.contact[k] = v))}
            />
          ))}
        </Entry>
        {c.links.length > 0 && (
          <ul className="frows">
            {c.links.map((f, i) => (
              <FactRow
                key={f.id}
                fact={f}
                label="Link"
                editing={editing}
                onText={(t) => onEdit((d) => void (d.contact.links[i].text = t))}
              />
            ))}
          </ul>
        )}
        {c.languages.length > 0 && (
          <ul className="frows">
            {c.languages.map((f, i) => (
              <FactRow
                key={f.id}
                fact={f}
                label="Language"
                editing={editing}
                onText={(t) => onEdit((d) => void (d.contact.languages[i].text = t))}
              />
            ))}
          </ul>
        )}
      </Section>

      <Section title="Education">
        {facts.education.length === 0 && <None />}
        {facts.education.map((e, i) => (
          <Entry key={e.id} id={e.id}>
            {(["institution", "degree", "field", "start", "end", "cgpa", "location"] as const).map((k) => (
              <LabeledField
                key={k}
                label={`Education ${i + 1} ${k}`}
                shown={shownName(k)}
                value={e[k]}
                editing={editing}
                onChange={(v) => onEdit((d) => void (d.education[i][k] = v))}
              />
            ))}
          </Entry>
        ))}
      </Section>

      <Section title="Experience">
        {facts.experience.length === 0 && <None />}
        {facts.experience.map((x, i) => (
          <div key={x.id} className="entry-block">
            <Entry id={x.id}>
              {(["company", "title", "start", "end"] as const).map((k) => (
                <LabeledField
                  key={k}
                  label={`Experience ${i + 1} ${k}`}
                  shown={shownName(k)}
                  value={x[k]}
                  editing={editing}
                  onChange={(v) => onEdit((d) => void (d.experience[i][k] = v))}
                />
              ))}
            </Entry>
            <ul className="frows">
              {x.bullets.map((b, j) => (
                <BulletRow
                  key={b.id}
                  bullet={b}
                  editing={editing}
                  onText={(t) => onEdit((d) => void (d.experience[i].bullets[j].text = t))}
                  onRemove={() => onEdit((d) => void d.experience[i].bullets.splice(j, 1))}
                />
              ))}
            </ul>
          </div>
        ))}
      </Section>

      <Section title="Projects">
        {facts.projects.length === 0 && <None />}
        {facts.projects.map((p, i) => (
          <div key={p.id} className="entry-block">
            <Entry id={p.id}>
              {(["name", "subtitle", "date"] as const).map((k) => (
                <LabeledField
                  key={k}
                  label={`Project ${i + 1} ${k}`}
                  shown={shownName(k)}
                  value={p[k]}
                  editing={editing}
                  onChange={(v) => onEdit((d) => void (d.projects[i][k] = v))}
                />
              ))}
            </Entry>
            {p.tools.length > 0 && (
              <ul className="frows">
                {p.tools.map((t, j) => (
                  <FactRow
                    key={t.id}
                    fact={t}
                    label="Tool"
                    editing={editing}
                    onText={(v) => onEdit((d) => void (d.projects[i].tools[j].text = v))}
                    onRemove={() => onEdit((d) => void d.projects[i].tools.splice(j, 1))}
                  />
                ))}
              </ul>
            )}
            <ul className="frows">
              {p.bullets.map((b, j) => (
                <BulletRow
                  key={b.id}
                  bullet={b}
                  editing={editing}
                  onText={(t) => onEdit((d) => void (d.projects[i].bullets[j].text = t))}
                  onRemove={() => onEdit((d) => void d.projects[i].bullets.splice(j, 1))}
                />
              ))}
            </ul>
          </div>
        ))}
      </Section>

      <Section title="Skills">
        {facts.skills.length === 0 && <None />}
        {facts.skills.map((g, i) => (
          <div key={g.id} className="entry-block">
            <div className="frow frow-text frow-group">
              <span className="fact-id f-id">{g.id}</span>
              <div className="f-val">
                <EditText
                  label={`Skill group ${i + 1} name`}
                  value={g.name}
                  editing={editing}
                  className="f-strong"
                  onChange={(v) => onEdit((d) => void (d.skills[i].name = v))}
                />
              </div>
            </div>
            <ul className="frows frows-cols">
              {g.items.map((s, j) => (
                <FactRow
                  key={s.id}
                  fact={s}
                  label="Skill"
                  kind={false}
                  editing={editing}
                  onText={(v) => onEdit((d) => void (d.skills[i].items[j].text = v))}
                  onRemove={() => onEdit((d) => void d.skills[i].items.splice(j, 1))}
                />
              ))}
            </ul>
          </div>
        ))}
      </Section>
    </div>
  );
}
