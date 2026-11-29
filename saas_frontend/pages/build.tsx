import React, { useState, useEffect } from 'react';
import AppShell from '../components/AppShell';
import { apiGet, apiPost } from '../lib/api';
import { getTenantId } from '../lib/tenant';
import { LightningBoltIcon, CheckCircledIcon, ReloadIcon } from '@radix-ui/react-icons';

interface ScheduledClass {
  section_id: number;
  subject: string;
  day: number;
  period: number;
  room: number | null;
  teacher: string | null;
}

interface BuildArtifact {
  total_classes: number;
  solve_seconds: number;
  status_label: string;
  scheduled_classes: ScheduledClass[];
  conflicts: { code: string; message: string; severity: string; suggested_action: string | null }[];
  unassigned: dict[];
  metrics: Record<string, any>;
  allocation: {
    assigned_pairs?: number;
    teachers_used?: number;
    unallocated?: dict[];
    overloaded?: dict[];
    warnings?: string[];
  } | null;
  ai_interpretation: Record<string, any> | null;
}

interface BuildJob {
  job_id: string;
  status: string;
  progress: number;
  created_at: string;
  updated_at: string;
  error: string | null;
  artifact: BuildArtifact | null;
}

type dict = Record<string, any>;

interface Faculty {
  id: number;
  name: string;
  department: string;
  subject_specializations?: string[];
  binary_availability_mask?: boolean[];
  max_weekly_periods?: number;
}
interface Room { id: number; room_number: string; }
interface Subject { id: number; code: string; title: string; required_hours_per_week: number; }

const GRADE_LEVELS = ['Grade 7', 'Grade 8', 'Grade 9', 'Grade 10'];
const PROGRAMS = ['Regular', 'STE', 'TVE', 'SPA', 'SPS'];

export default function BuildPage() {
  const [faculty, setFaculty] = useState<Faculty[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [sectionsList, setSectionsList] = useState<string>('STE A, STE B, Aquarius, Virgo');
  const [gradeLevel, setGradeLevel] = useState('Grade 10');
  const [program, setProgram] = useState('Regular');
  const [nlRequest, setNlRequest] = useState('');
  const [job, setJob] = useState<BuildJob | null>(null);
  const [loading, setLoading] = useState(false);
  const [polling, setPolling] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    Promise.all([
      apiGet<Faculty[]>('/faculty').catch(() => []),
      apiGet<Room[]>('/rooms').catch(() => []),
      apiGet<Subject[]>('/subjects').catch(() => []),
      apiGet<any[]>('/schedule-entries').catch(() => []),
    ]).then(([f, r, s, entries]) => {
      setFaculty(f);
      setRooms(r);
      setSubjects(s);
      const existingSections = Array.from(new Set(entries.map((e: any) => e.section_name).filter(Boolean)));
      if (existingSections.length > 0) {
        setSectionsList(existingSections.join(', '));
      }
    });
  }, []);

  const handleGenerate = async () => {
    if (subjects.length === 0) {
      setError('Add at least one subject (or load the BSANHS dataset from Dashboard) before generating.');
      return;
    }
    const parsedSections = sectionsList
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
      .map((name, idx) => ({ id: idx + 1, name, grade_level: gradeLevel, program }));

    if (parsedSections.length === 0) {
      setError('Specify at least one section name.');
      return;
    }

    setLoading(true);
    setError('');
    setNotice('');
    setJob(null);

    try {
      const subjectTitles = subjects.map((s) => s.title);
      const payload = {
        tenant_id: getTenantId(),
        school_id: 'bsanhs-001',
        school_name: 'Benigno S. Aquino National High School',
        school_year: '2026-2027',
        terms_per_year: 2,
        program: 'JHS',
        grade_level: gradeLevel,
        days_per_week: 5,
        periods_per_day: 10,
        max_rooms: Math.max(rooms.length, 10),
        sections: parsedSections,
        subjects: subjects.map((s) => ({ name: s.title, freq: s.required_hours_per_week })),
        teachers: faculty.map((f) => ({
          name: f.name,
          subjects: f.subject_specializations && f.subject_specializations.length > 0
            ? f.subject_specializations
            : subjectTitles,
          availability: f.binary_availability_mask,
          max_weekly_periods: f.max_weekly_periods ?? 30,
        })),
        constraints: {
          no_consec_major: true,
          protect_lunch: true,
          lunch_period: 5,
          prevent_teacher_double_booking: true,
          unique_rooms: true,
        },
        ...(nlRequest.trim() ? { natural_language_request: nlRequest.trim() } : {}),
      };
      const result = await apiPost<BuildJob>('/build-jobs', payload);
      setJob(result);
      setPolling(true);
      pollJob(result.job_id);
    } catch (err: any) {
      setError(err.message);
    }
    setLoading(false);
  };

  const pollJob = async (jobId: string) => {
    let tries = 0;
    const interval = setInterval(async () => {
      tries++;
      try {
        const updated = await apiGet<BuildJob>(`/build-jobs/${jobId}`);
        setJob(updated);
        if (updated.status === 'succeeded' || updated.status === 'failed' || updated.status === 'published' || tries > 60) {
          clearInterval(interval);
          setPolling(false);
        }
      } catch {
        clearInterval(interval);
        setPolling(false);
      }
    }, 2000);
  };

  const handleFinalize = async () => {
    if (!job) return;
    setFinalizing(true);
    setError('');
    try {
      await apiPost('/schedule-entries/finalize', { job_id: job.job_id, action: 'finalize' });
      setNotice('Schedule finalized and published.');
    } catch (err: any) {
      setError(err.message || 'Failed to finalize schedule.');
    } finally {
      setFinalizing(false);
    }
  };

  const statusColor = (s: string) => {
    if (s === 'succeeded' || s === 'published') return '#059669';
    if (s === 'failed') return '#dc2626';
    if (s === 'running') return '#2563eb';
    return '#64748b';
  };

  const artifact = job?.artifact;

  return (
    <AppShell activePage="Build Schedule">
      <h1 style={h1}>Build Schedule</h1>
      <p style={{ color: '#64748b', fontSize: 14, marginBottom: 24 }}>
        Generate an optimized DepEd-compliant timetable using Google OR-Tools CP-SAT.
        MATATAG (DO 010/012 s.2024) core and specialized subjects, divisions/programs,
        teacher workload (DO 005 s.2024) and availability are enforced.
      </p>

      {error && <div style={errBox}>{error}</div>}
      {notice && <div style={okBox}>{notice}</div>}

      <div style={{ display: 'flex', gap: 16, marginBottom: 24, flexWrap: 'wrap' }}>
        {[
          { label: 'Faculty', count: faculty.length, color: '#0038A8' },
          { label: 'Rooms', count: rooms.length, color: '#059669' },
          { label: 'Subjects', count: subjects.length, color: '#d97706' },
        ].map((s) => (
          <div key={s.label} style={{ ...card, padding: 18, minWidth: 160, flex: 1 }}>
            <div style={{ fontSize: 12, color: '#64748b', fontWeight: 600, marginBottom: 4 }}>{s.label}</div>
            <div style={{ fontSize: 30, fontWeight: 700, color: s.color }}>{s.count}</div>
          </div>
        ))}
      </div>

      <div style={{ ...card, marginBottom: 24, display: 'flex', gap: 16, flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 180 }}>
          <label style={label}>Grade Level</label>
          <select value={gradeLevel} onChange={(e) => setGradeLevel(e.target.value)} style={input}>
            {GRADE_LEVELS.map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
        </div>
        <div style={{ flex: 1, minWidth: 180 }}>
          <label style={label}>Division / Program</label>
          <select value={program} onChange={(e) => setProgram(e.target.value)} style={input}>
            {PROGRAMS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div style={{ flex: 2, minWidth: 240 }}>
          <label style={label}>Target Sections (comma-separated)</label>
          <input
            type="text"
            value={sectionsList}
            onChange={(e) => setSectionsList(e.target.value)}
            style={input}
          />
        </div>
      </div>

      <div style={{ ...card, marginBottom: 24 }}>
        <label style={{ ...label, marginBottom: 6 }}>AI-Assisted Request (optional)</label>
        <p style={{ fontSize: 12, color: '#64748b', margin: '0 0 8px 0' }}>
          Describe constraints in plain language, e.g. “Grade 10, 30 sections, TVE and STE
          programs, no classes during lunch, flag ceremony Monday P1.”
        </p>
        <textarea
          value={nlRequest}
          onChange={(e) => setNlRequest(e.target.value)}
          rows={3}
          placeholder="Describe your scheduling request..."
          style={{ ...input, resize: 'vertical', fontFamily: 'inherit' }}
        />
      </div>

      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <button
          style={{ ...btnPrimary, opacity: loading || polling ? 0.7 : 1, display: 'inline-flex', alignItems: 'center', gap: 8 }}
          onClick={handleGenerate}
          disabled={loading || polling}
        >
          {loading || polling ? <ReloadIcon /> : <LightningBoltIcon />}
          <span>{loading ? 'Submitting...' : polling ? 'Solving...' : 'Generate Schedule'}</span>
        </button>

        {job && job.status === 'succeeded' && (
          <button
            style={{ ...btnSuccess, display: 'inline-flex', alignItems: 'center', gap: 8 }}
            onClick={handleFinalize}
            disabled={finalizing}
          >
            <CheckCircledIcon />
            <span>{finalizing ? 'Finalizing...' : 'Finalize Schedule'}</span>
          </button>
        )}
      </div>

      {job && (
        <div style={{ ...card, marginTop: 28 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <div>
              <div style={{ fontSize: 12, color: '#64748b' }}>Job ID: {job.job_id}</div>
              <div style={{ fontSize: 18, fontWeight: 700, color: statusColor(job.status), textTransform: 'uppercase', marginTop: 4 }}>
                {job.status}
              </div>
            </div>
            <div style={{ fontSize: 24, fontWeight: 700, color: '#0038A8' }}>{job.progress}%</div>
          </div>

          <div style={{ backgroundColor: '#e2e8f0', borderRadius: 99, height: 10, overflow: 'hidden', marginBottom: 20 }}>
            <div style={{ backgroundColor: statusColor(job.status), height: '100%', width: `${job.progress}%`, transition: 'width 0.4s' }} />
          </div>

          {job.error && <div style={errBox}>{job.error}</div>}

          {artifact && (
            <div style={{ display: 'flex', gap: 24, fontSize: 14, color: '#475569', flexWrap: 'wrap' }}>
              <div><strong>Classes Scheduled:</strong> {artifact.total_classes}</div>
              <div><strong>Status:</strong> {artifact.status_label}</div>
              <div><strong>Solve Time:</strong> {artifact.solve_seconds}s</div>
              <div><strong>Conflicts:</strong> {artifact.conflicts?.length ?? 0}</div>
              {artifact.metrics?.completion_pct !== undefined && (
                <div><strong>Completion:</strong> {artifact.metrics.completion_pct}%</div>
              )}
            </div>
          )}
        </div>
      )}

      {artifact?.allocation && (
        <div style={{ ...card, marginTop: 20 }}>
          <h3 style={{ margin: '0 0 12px 0', fontSize: 16, color: '#0f172a' }}>Teacher Allocation</h3>
          <div style={{ display: 'flex', gap: 24, fontSize: 14, color: '#475569', flexWrap: 'wrap' }}>
            <div><strong>Assigned pairs:</strong> {artifact.allocation.assigned_pairs ?? 0}</div>
            <div><strong>Teachers used:</strong> {artifact.allocation.teachers_used ?? 0}</div>
            <div><strong>Unallocated:</strong> {artifact.allocation.unallocated?.length ?? 0}</div>
            <div><strong>Overloaded:</strong> {artifact.allocation.overloaded?.length ?? 0}</div>
          </div>
          {!!artifact.allocation.warnings?.length && (
            <details style={{ marginTop: 12 }}>
              <summary style={{ cursor: 'pointer', fontSize: 13, color: '#64748b' }}>
                {artifact.allocation.warnings.length} advisory note(s)
              </summary>
              <ul style={{ margin: '8px 0 0 0', paddingLeft: 20, fontSize: 12, color: '#475569' }}>
                {artifact.allocation.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </details>
          )}
        </div>
      )}

      {artifact?.ai_interpretation && (
        <div style={{ ...card, marginTop: 20 }}>
          <h3 style={{ margin: '0 0 12px 0', fontSize: 16, color: '#0f172a' }}>AI Interpretation</h3>
          <pre style={{ ...preStyle }}>
            {JSON.stringify(artifact.ai_interpretation, null, 2)}
          </pre>
        </div>
      )}

      {artifact?.unassigned && artifact.unassigned.length > 0 && (
        <div style={{ ...card, marginTop: 20 }}>
          <h3 style={{ margin: '0 0 12px 0', fontSize: 16, color: '#dc2626' }}>
            Unassigned Classes ({artifact.unassigned.length})
          </h3>
          <table style={table}>
            <thead>
              <tr>
                <th style={th}>Section</th><th style={th}>Subject</th><th style={th}>Periods</th>
              </tr>
            </thead>
            <tbody>
              {artifact.unassigned.map((u: dict, i: number) => (
                <tr key={i}>
                  <td style={td}>{u.section_id ?? u.section ?? '-'}</td>
                  <td style={td}>{u.subject ?? '-'}</td>
                  <td style={td}>{u.missing ?? u.count ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </AppShell>
  );
}

const h1: React.CSSProperties = { fontWeight: 700, fontSize: 26, color: '#0f172a', margin: '0 0 6px 0' };
const card: React.CSSProperties = { backgroundColor: '#fff', borderRadius: 12, padding: 24, border: '1px solid #e2e8f0' };
const label: React.CSSProperties = { display: 'block', fontSize: 12, fontWeight: 600, color: '#334155', marginBottom: 6 };
const input: React.CSSProperties = { width: '100%', padding: '10px 12px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13, boxSizing: 'border-box' };
const btnPrimary: React.CSSProperties = { backgroundColor: '#0038A8', color: '#fff', padding: '12px 24px', borderRadius: 8, fontWeight: 600, fontSize: 14, border: 'none', cursor: 'pointer' };
const btnSuccess: React.CSSProperties = { backgroundColor: '#059669', color: '#fff', padding: '12px 24px', borderRadius: 8, fontWeight: 600, fontSize: 14, border: 'none', cursor: 'pointer' };
const errBox: React.CSSProperties = { backgroundColor: '#fee2e2', border: '1px solid #fca5a5', color: '#dc2626', padding: '12px 16px', borderRadius: 8, marginBottom: 16, fontSize: 13 };
const okBox: React.CSSProperties = { backgroundColor: '#ecfdf5', border: '1px solid #6ee7b7', color: '#047857', padding: '12px 16px', borderRadius: 8, marginBottom: 16, fontSize: 13 };
const preStyle: React.CSSProperties = { backgroundColor: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 8, padding: 12, fontSize: 12, overflow: 'auto', maxHeight: 320, margin: 0 };
const table: React.CSSProperties = { width: '100%', borderCollapse: 'collapse', fontSize: 13 };
const th: React.CSSProperties = { textAlign: 'left', padding: '6px 8px', borderBottom: '1px solid #e2e8f0', color: '#64748b', fontWeight: 600 };
const td: React.CSSProperties = { padding: '6px 8px', borderBottom: '1px solid #f1f5f9', color: '#334155' };