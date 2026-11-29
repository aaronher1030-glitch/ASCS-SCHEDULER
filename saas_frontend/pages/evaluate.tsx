import React, { useState, useEffect, useRef } from 'react';
import AppShell from '../components/AppShell';
import { apiGet, apiPost } from '../lib/api';
import { getTenantId } from '../lib/tenant';
import { ReloadIcon, DownloadIcon } from '@radix-ui/react-icons';

interface TrialRow {
  trial: number;
  seed: number;
  grade_level: string;
  status_label: string;
  generation_seconds: number;
  completion_pct: number;
  sections_accuracy: number;
  divisions_accuracy: number;
  core_subjects_accuracy: number;
  specialized_subjects_accuracy: number;
  teacher_workload_accuracy: number;
  time_availability_accuracy: number;
  lesson_frequency_accuracy: number;
  room_conflict_free: number;
  deped_violation_count: number;
  unassigned_pairs: number;
}

interface MetricSummary {
  n: number;
  mean: number;
  sd: number;
  min: number;
  max: number;
  ci95: [number, number];
}

interface EvaluationReport {
  config: Record<string, any>;
  dataset: Record<string, any>;
  per_grade: Record<string, any>;
  trials: TrialRow[];
  summary: Record<string, MetricSummary | any>;
  verdict: { effective: boolean; efficient: boolean; criteria: Record<string, any> };
}

interface EvaluationRun {
  run_id: string;
  tenant_id: string;
  status: string;
  config: Record<string, any>;
  report: EvaluationReport | null;
  error: string | null;
  created_at: string | null;
  updated_at: string | null;
}

const GRADE_LEVELS = ['Grade 7', 'Grade 8', 'Grade 9', 'Grade 10'];

const HARD_METRICS = [
  'sections_accuracy',
  'divisions_accuracy',
  'core_subjects_accuracy',
  'specialized_subjects_accuracy',
  'teacher_workload_accuracy',
  'time_availability_accuracy',
  'lesson_frequency_accuracy',
];

const METRIC_LABELS: Record<string, string> = {
  sections_accuracy: 'Sections',
  divisions_accuracy: 'Divisions/Programs',
  core_subjects_accuracy: 'Core Subjects',
  specialized_subjects_accuracy: 'Specialized Subjects',
  teacher_workload_accuracy: 'Teacher Workload',
  time_availability_accuracy: 'Time Availability',
  lesson_frequency_accuracy: 'Lesson Frequency',
  completion_pct: 'Completion %',
  generation_seconds: 'Generation (s)',
};

export default function EvaluatePage() {
  const [trials, setTrials] = useState(10);
  const [grades, setGrades] = useState<string[]>(['Grade 10']);
  const [periodsPerDay, setPeriodsPerDay] = useState(10);
  const [maxTime, setMaxTime] = useState(60);
  const [run, setRun] = useState<EvaluationRun | null>(null);
  const [loading, setLoading] = useState(false);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState('');
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current); }, []);

  const toggleGrade = (g: string) => {
    setGrades((prev) => prev.includes(g) ? prev.filter((x) => x !== g) : [...prev, g]);
  };

  const handleRun = async () => {
    if (grades.length === 0) { setError('Select at least one grade level.'); return; }
    setLoading(true); setError(''); setRun(null);
    try {
      const created = await apiPost<EvaluationRun>('/evaluation/run', {
        tenant_id: getTenantId(),
        grade_levels: grades,
        trials,
        periods_per_day: periodsPerDay,
        max_time_in_seconds: maxTime,
      });
      setRun(created);
      setPolling(true);
      pollRef.current = setInterval(() => pollRun(created.run_id), 3000);
    } catch (err: any) {
      setError(err.message);
    }
    setLoading(false);
  };

  const pollRun = async (runId: string) => {
    try {
      const updated = await apiGet<EvaluationRun>(`/evaluation/${runId}`);
      setRun(updated);
      if (updated.status === 'succeeded' || updated.status === 'failed' || !updated.report) {
        if (updated.status !== 'running' && updated.status !== 'pending') {
          if (pollRef.current) clearInterval(pollRef.current);
          setPolling(false);
        }
      }
    } catch { /* keep polling */ }
  };

  const report = run?.report;
  const summary = report?.summary ?? {};

  const gradeColors = (v: number) => v >= 95 ? '#059669' : v >= 80 ? '#d97706' : '#dc2626';

  return (
    <AppShell activePage="Evaluation">
      <h1 style={h1}>10-Trial Evaluation</h1>
      <p style={{ color: '#64748b', fontSize: 14, marginBottom: 24 }}>
        Reproduces the paper's S.O.P.: accuracy of hard constraints (sections, divisions,
        core/specialized subjects, teacher workload, time availability, lesson frequency,
        room conflict prevention), generation time in seconds, across 10 independent trials
        with mean and sample standard deviation.
      </p>

      {error && <div style={errBox}>{error}</div>}

      <div style={{ ...card, marginBottom: 24 }}>
        <label style={label}>Grade Levels</label>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 18 }}>
          {GRADE_LEVELS.map((g) => (
            <button
              key={g}
              onClick={() => toggleGrade(g)}
              style={{
                ...chip,
                backgroundColor: grades.includes(g) ? '#0038A8' : '#f1f5f9',
                color: grades.includes(g) ? '#fff' : '#475569',
                borderColor: grades.includes(g) ? '#0038A8' : '#cbd5e1',
              }}
            >
              {g}
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 150 }}>
            <label style={label}>Trials</label>
            <input type="number" min={1} max={30} value={trials}
              onChange={(e) => setTrials(Math.max(1, Math.min(30, Number(e.target.value) || 1)))}
              style={input} />
          </div>
          <div style={{ flex: 1, minWidth: 150 }}>
            <label style={label}>Periods / Day</label>
            <input type="number" min={1} max={12} value={periodsPerDay}
              onChange={(e) => setPeriodsPerDay(Math.max(1, Math.min(12, Number(e.target.value) || 1)))}
              style={input} />
          </div>
          <div style={{ flex: 1, minWidth: 150 }}>
            <label style={label}>Max Time / Solve (s)</label>
            <input type="number" min={5} max={300} value={maxTime}
              onChange={(e) => setMaxTime(Math.max(5, Math.min(300, Number(e.target.value) || 5)))}
              style={input} />
          </div>
        </div>
      </div>

      <button
        style={{ ...btnPrimary, opacity: loading || polling ? 0.7 : 1, display: 'inline-flex', alignItems: 'center', gap: 8 }}
        onClick={handleRun}
        disabled={loading || polling}
      >
        {loading || polling ? <ReloadIcon /> : null}
        <span>{loading ? 'Starting...' : polling ? 'Running trials...' : 'Run Evaluation'}</span>
      </button>

      {run && (
        <div style={{ ...card, marginTop: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
            <div>
              <div style={{ fontSize: 12, color: '#64748b' }}>Run ID: {run.run_id}</div>
              <div style={{ fontSize: 16, fontWeight: 700, color: run.status === 'succeeded' ? '#059669' : run.status === 'failed' ? '#dc2626' : '#2563eb' }}>
                {run.status.toUpperCase()}
              </div>
            </div>
            {report && (
              <div style={{ display: 'flex', gap: 10 }}>
                <span style={{ ...badge, backgroundColor: report.verdict.effective ? '#ecfdf5' : '#fef2f2', color: report.verdict.effective ? '#047857' : '#dc2626' }}>
                  {report.verdict.effective ? 'Effective' : 'Not effective'}
                </span>
                <span style={{ ...badge, backgroundColor: report.verdict.efficient ? '#eff6ff' : '#fef2f2', color: report.verdict.efficient ? '#1d4ed8' : '#dc2626' }}>
                  {report.verdict.efficient ? 'Efficient' : 'Not efficient'}
                </span>
              </div>
            )}
          </div>

          {run.error && <div style={errBox}>{run.error}</div>}

          {report && (
            <>
              <div style={{ fontSize: 13, color: '#64748b', marginBottom: 16 }}>
                Dataset: {report.dataset.sections} sections · {report.dataset.subjects} subjects ·{' '}
                {report.dataset.teachers} teachers · {report.dataset.rooms} rooms ·
                grades {report.dataset.grade_levels?.join(', ')}
              </div>

              <table style={table}>
                <thead>
                  <tr>
                    <th style={th}>Metric</th>
                    <th style={th}>Mean</th>
                    <th style={th}>SD</th>
                    <th style={th}>95% CI</th>
                    <th style={th}>Trials</th>
                  </tr>
                </thead>
                <tbody>
                  {HARD_METRICS.map((key) => {
                    const m = summary[key] as MetricSummary | undefined;
                    if (!m) return null;
                    return (
                      <tr key={key}>
                        <td style={td}>{METRIC_LABELS[key] ?? key}</td>
                        <td style={{ ...td, fontWeight: 700, color: gradeColors(m.mean) }}>{m.mean.toFixed(2)}%</td>
                        <td style={td}>{m.sd.toFixed(2)}</td>
                        <td style={td}>[{m.ci95[0].toFixed(2)}, {m.ci95[1].toFixed(2)}]</td>
                        <td style={td}>{m.n}</td>
                      </tr>
                    );
                  })}
                  <tr>
                    <td style={td}>Room conflict prevention</td>
                    <td style={{ ...td, fontWeight: 700, color: gradeColors((summary as any).room_conflict_prevention?.percentage ?? 0) }}>
                      {(summary as any).room_conflict_prevention?.percentage?.toFixed(2) ?? '0'}%
                    </td>
                    <td style={td}>—</td>
                    <td style={td}>—</td>
                    <td style={td}>{(summary as any).room_conflict_prevention?.total_trials ?? 0}</td>
                  </tr>
                  <tr>
                    <td style={td}>Generation time (s)</td>
                    <td style={{ ...td, fontWeight: 700, color: '#0038A8' }}>
                      {(summary as any).generation_seconds?.mean?.toFixed(2) ?? '—'}
                    </td>
                    <td style={td}>{(summary as any).generation_seconds?.sd?.toFixed(2) ?? '—'}</td>
                    <td style={td}>
                      {(summary as any).generation_seconds
                        ? `[${(summary as any).generation_seconds.ci95[0].toFixed(2)}, ${(summary as any).generation_seconds.ci95[1].toFixed(2)}]`
                        : '—'}
                    </td>
                    <td style={td}>{(summary as any).generation_seconds?.n ?? 0}</td>
                  </tr>
                </tbody>
              </table>

              <div style={{ marginTop: 20, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <a
                  href={`/api/v1/evaluation/${run.run_id}/csv`}
                  style={{ ...btnSecondary, textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 6 }}
                >
                  <DownloadIcon />
                  <span>Export CSV</span>
                </a>
              </div>

              {Object.keys(report.per_grade ?? {}).length > 0 && (
                <div style={{ marginTop: 24 }}>
                  <h3 style={{ margin: '0 0 10px 0', fontSize: 15, color: '#0f172a' }}>Per-Grade Breakdown</h3>
                  {Object.entries(report.per_grade).map(([grade, data]: [string, any]) => (
                    <div key={grade} style={{ ...subCard, marginBottom: 12 }}>
                      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: '#0038A8' }}>
                        {grade} — {data.dataset.sections} sections, {data.dataset.teachers} teachers
                      </div>
                      <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 12, color: '#475569' }}>
                        <span>Core: <strong style={{ color: gradeColors(data.summary.core_subjects_accuracy.mean) }}>{data.summary.core_subjects_accuracy.mean.toFixed(1)}%</strong></span>
                        <span>Specialized: <strong style={{ color: gradeColors(data.summary.specialized_subjects_accuracy.mean) }}>{data.summary.specialized_subjects_accuracy.mean.toFixed(1)}%</strong></span>
                        <span>Frequency: <strong style={{ color: gradeColors(data.summary.lesson_frequency_accuracy.mean) }}>{data.summary.lesson_frequency_accuracy.mean.toFixed(1)}%</strong></span>
                        <span>Time: <strong style={{ color: '#0038A8' }}>{data.summary.generation_seconds.mean.toFixed(1)}s</strong></span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}

const h1: React.CSSProperties = { fontWeight: 700, fontSize: 26, color: '#0f172a', margin: '0 0 6px 0' };
const card: React.CSSProperties = { backgroundColor: '#fff', borderRadius: 12, padding: 24, border: '1px solid #e2e8f0' };
const subCard: React.CSSProperties = { backgroundColor: '#f8fafc', borderRadius: 10, padding: 14, border: '1px solid #e2e8f0' };
const label: React.CSSProperties = { display: 'block', fontSize: 12, fontWeight: 600, color: '#334155', marginBottom: 6 };
const input: React.CSSProperties = { width: '100%', padding: '10px 12px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13, boxSizing: 'border-box' };
const btnPrimary: React.CSSProperties = { backgroundColor: '#0038A8', color: '#fff', padding: '12px 24px', borderRadius: 8, fontWeight: 600, fontSize: 14, border: 'none', cursor: 'pointer' };
const btnSecondary: React.CSSProperties = { backgroundColor: '#fff', color: '#0038A8', padding: '10px 18px', borderRadius: 8, fontWeight: 600, fontSize: 13, border: '1px solid #cbd5e1', cursor: 'pointer' };
const chip: React.CSSProperties = { padding: '6px 14px', borderRadius: 99, fontSize: 13, fontWeight: 600, border: '1px solid', cursor: 'pointer' };
const badge: React.CSSProperties = { padding: '4px 10px', borderRadius: 99, fontSize: 12, fontWeight: 600 };
const errBox: React.CSSProperties = { backgroundColor: '#fee2e2', border: '1px solid #fca5a5', color: '#dc2626', padding: '12px 16px', borderRadius: 8, marginBottom: 16, fontSize: 13 };
const table: React.CSSProperties = { width: '100%', borderCollapse: 'collapse', fontSize: 13 };
const th: React.CSSProperties = { textAlign: 'left', padding: '6px 8px', borderBottom: '1px solid #e2e8f0', color: '#64748b', fontWeight: 600 };
const td: React.CSSProperties = { padding: '6px 8px', borderBottom: '1px solid #f1f5f9', color: '#334155' };