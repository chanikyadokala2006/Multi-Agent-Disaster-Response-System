import { Activity, CloudLightning, FileText, FileUp, FlaskConical, Home, ListChecks, MessageSquare, Newspaper, ScrollText, Users, type LucideIcon } from 'lucide-react';

const ICONS: Record<string, LucideIcon> = {
  Decisions: ListChecks, Messages: MessageSquare, Requests: Activity, 'Disasters and roads': CloudLightning, 'Shelters and supplies': Home,
  'News and alerts': Newspaper, 'Import data': FileUp, Report: FileText, 'Audit trail': ScrollText, Officials: Users, Testing: FlaskConical,
};
// A heading goes above the section it is named for, so a new section joins the group it is listed in
const HEADINGS: Record<string, string> = { Decisions: 'Respond', 'Disasters and roads': 'Situation', 'Import data': 'Records and tools' };

/** The menu: down the side on a computer, a row that scrolls sideways on a phone. */
export default function Sections<T extends string>({ names, current, counts, onChoose }: { names: readonly T[]; current: T; counts?: Partial<Record<T, number>>; onChoose: (name: T) => void }) {
  return (
    <nav className="sections" aria-label="Government sections">
      {names.flatMap((name) => {
        const Icon = ICONS[name] ?? FileText;
        return [
          HEADINGS[name] && <span key={HEADINGS[name]} className="section-head">{HEADINGS[name]}</span>,
          <button key={name} className="section" aria-current={name === current ? 'page' : undefined} onClick={() => onChoose(name)}>
            <Icon size={18} aria-hidden="true" />{name}{!!counts?.[name] && <span className="tally">{counts[name]}</span>}
          </button>,
        ];
      })}
    </nav>
  );
}
