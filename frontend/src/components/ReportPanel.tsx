import { FileText } from 'lucide-react';
import { saveFile, useData } from '../api';
import type { Report } from '../types';
import { ErrorNote, Panel } from './ui';

export const reportText = (report: Report) =>
  [`Situation report, ${new Date(report.made_at).toLocaleString()}. Student prototype with invented people and places.`, ...report.sections.map((s) => [s.title, ...s.lines.map((l) => `- ${l}`)].join('\n'))].join('\n\n') + '\n';

/** A one-page picture of the situation, to print or send to someone who does not use this app. */
export default function ReportPanel() {
  const { data, error } = useData<Report>('/report');
  return (
    <Panel title="Situation report" icon={<FileText size={18} color="var(--accent-cyan)" />} extra={data && (
      <div className="row no-print">
        <button className="btn-secondary" onClick={() => saveFile(new Blob([reportText(data)], { type: 'text/plain' }), 'situation-report.txt')}>Save as text</button>
        <button className="btn-primary" onClick={() => window.print()}>Print</button>
      </div>)}>
      <ErrorNote text={error} />
      {data && <p className="dim">{new Date(data.made_at).toLocaleString()}. Student prototype with invented people and places. <span className="no-print">It updates by itself.</span></p>}
      <div className="report">
        {data?.sections.map((s) => <section key={s.title}><h3>{s.title}</h3><ul className="steps">{s.lines.map((l) => <li key={l}>{l}</li>)}</ul></section>)}
      </div>
    </Panel>
  );
}
