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
    <section className="card">
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="btn-danger shrink-0" aria-label={label} onClick={onClick}>
      Remove
    </button>
  );
}

function Chips({ items, title }: { items: string[]; title: string }) {
  if (items.length === 0) return null;
  return (
    <>
      {items.map((x) => (
        <span key={`${title}-${x}`} className="chip" title={title}>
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
    <li className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <EditText
            label={`Bullet ${bullet.id}`}
            value={bullet.text}
            editing={editing}
            multiline
            onChange={onText}
          />
        </div>
        {editing && <RemoveButton label={`Remove bullet ${bullet.id}`} onClick={onRemove} />}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span className="fact-id">{bullet.id}</span>
        <Chips items={bullet.numbers} title="number" />
        <Chips items={bullet.terms} title="term" />
      </div>
    </li>
  );
}

function FactRow(props: {
  fact: Fact;
  editing: boolean;
  label: string;
  onText: (text: string) => void;
  onRemove?: () => void;
}) {
  const { fact, editing, label, onText, onRemove } = props;
  return (
    <li className="flex items-center gap-2">
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2">
        <EditText label={`${label} ${fact.id}`} value={fact.text} editing={editing} onChange={onText} />
        <span className="fact-id">{fact.id}</span>
      </div>
      {editing && onRemove && <RemoveButton label={`Remove ${label.toLowerCase()} ${fact.id}`} onClick={onRemove} />}
    </li>
  );
}

function LabeledField(props: {
  label: string;
  value: string;
  editing: boolean;
  onChange: (v: string) => void;
}) {
  return (
    <div className="grid gap-1 sm:grid-cols-[8rem_1fr] sm:items-center">
      <div className="text-sm text-slate-500 dark:text-slate-400">{props.label}</div>
      <EditText
        label={props.label}
        value={props.value}
        editing={props.editing}
        onChange={props.onChange}
      />
    </div>
  );
}

export default function FactsView({ facts, editing, onEdit }: Props) {
  const c = facts.contact;
  return (
    <div className="space-y-4">
      <Section title="Contact">
        <div className="space-y-2">
          {(["name", "email", "phone", "location"] as const).map((k) => (
            <LabeledField
              key={k}
              label={`Contact ${k}`}
              value={c[k]}
              editing={editing}
              onChange={(v) => onEdit((d) => void (d.contact[k] = v))}
            />
          ))}
          {c.links.length > 0 && (
            <ul className="space-y-2 pt-2">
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
            <ul className="space-y-2 pt-2">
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
        </div>
      </Section>

      <Section title="Education">
        {facts.education.length === 0 && <p className="text-sm text-slate-500">Nothing found.</p>}
        <div className="space-y-4">
          {facts.education.map((e, i) => (
            <div key={e.id} className="space-y-2">
              <div className="fact-id">{e.id}</div>
              {(["institution", "degree", "field", "start", "end", "cgpa", "location"] as const).map((k) => (
                <LabeledField
                  key={k}
                  label={`Education ${i + 1} ${k}`}
                  value={e[k]}
                  editing={editing}
                  onChange={(v) => onEdit((d) => void (d.education[i][k] = v))}
                />
              ))}
            </div>
          ))}
        </div>
      </Section>

      <Section title="Experience">
        {facts.experience.length === 0 && <p className="text-sm text-slate-500">Nothing found.</p>}
        <div className="space-y-6">
          {facts.experience.map((x, i) => (
            <div key={x.id} className="space-y-2">
              <div className="fact-id">{x.id}</div>
              {(["company", "title", "start", "end"] as const).map((k) => (
                <LabeledField
                  key={k}
                  label={`Experience ${i + 1} ${k}`}
                  value={x[k]}
                  editing={editing}
                  onChange={(v) => onEdit((d) => void (d.experience[i][k] = v))}
                />
              ))}
              <ul className="space-y-2 pt-1">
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
        </div>
      </Section>

      <Section title="Projects">
        {facts.projects.length === 0 && <p className="text-sm text-slate-500">Nothing found.</p>}
        <div className="space-y-6">
          {facts.projects.map((p, i) => (
            <div key={p.id} className="space-y-2">
              <div className="fact-id">{p.id}</div>
              {(["name", "subtitle", "date"] as const).map((k) => (
                <LabeledField
                  key={k}
                  label={`Project ${i + 1} ${k}`}
                  value={p[k]}
                  editing={editing}
                  onChange={(v) => onEdit((d) => void (d.projects[i][k] = v))}
                />
              ))}
              {p.tools.length > 0 && (
                <div>
                  <div className="text-sm text-slate-500 dark:text-slate-400">Tools</div>
                  <ul className="mt-1 space-y-2">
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
                </div>
              )}
              <ul className="space-y-2 pt-1">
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
        </div>
      </Section>

      <Section title="Skills">
        {facts.skills.length === 0 && <p className="text-sm text-slate-500">Nothing found.</p>}
        <div className="space-y-5">
          {facts.skills.map((g, i) => (
            <div key={g.id}>
              <div className="flex items-baseline gap-2">
                <EditText
                  label={`Skill group ${i + 1} name`}
                  value={g.name}
                  editing={editing}
                  className="font-medium"
                  onChange={(v) => onEdit((d) => void (d.skills[i].name = v))}
                />
                <span className="fact-id">{g.id}</span>
              </div>
              <ul className="mt-2 space-y-2">
                {g.items.map((s, j) => (
                  <FactRow
                    key={s.id}
                    fact={s}
                    label="Skill"
                    editing={editing}
                    onText={(v) => onEdit((d) => void (d.skills[i].items[j].text = v))}
                    onRemove={() => onEdit((d) => void d.skills[i].items.splice(j, 1))}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
