import React, { useState, useEffect, useCallback } from 'react';
import Head from 'next/head';
import { useRouter } from 'next/router';
import {
  MoonIcon,
  SunIcon,
  DashboardIcon,
  CalendarIcon,
  GearIcon,
  ExitIcon,
  LightningBoltIcon,
  ExclamationTriangleIcon,
  PersonIcon,
  HomeIcon,
  ReaderIcon,
  ReloadIcon,
  DownloadIcon,
} from '@radix-ui/react-icons';
import { useTheme } from '../components/ThemeProvider';
import { TimetableGrid } from '../components/TimetableGrid';
import { apiGet, apiPost, getApiOrigin, getToken } from '../lib/api';

interface DashboardMetrics {
  sectionsCount: number;
  facultyCount: number;
  roomsCount: number;
  subjectsCount: number;
  entriesCount: number;
  unresolvedConflicts: number;
}

export default function Home() {
  const router = useRouter();
  const { resolvedTheme, toggleTheme } = useTheme();
  const [activeSidebar, setActiveSidebar] = useState<'Dashboard' | 'Manage' | 'View Schedule'>('Dashboard');
  const [metrics, setMetrics] = useState<DashboardMetrics>({
    sectionsCount: 0,
    facultyCount: 0,
    roomsCount: 0,
    subjectsCount: 0,
    entriesCount: 0,
    unresolvedConflicts: 0,
  });
  const [seeding, setSeeding] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    const viewParam = router.query.view;
    if (viewParam === 'timetable') {
      setActiveSidebar('View Schedule');
    }
  }, [router.query.view]);

  const loadMetrics = useCallback(async () => {
    try {
      const [faculty, rooms, subjects, entries, conflictSummary] = await Promise.all([
        apiGet<any[]>('/faculty').catch(() => []),
        apiGet<any[]>('/rooms').catch(() => []),
        apiGet<any[]>('/subjects').catch(() => []),
        apiGet<any[]>('/schedule-entries').catch(() => []),
        apiGet<{ unresolved?: number }>('/conflict-logs/summary').catch(() => ({ unresolved: 0 })),
      ]);
      const uniqueSections = new Set(entries.map((e: any) => e.section_name).filter(Boolean));
      setMetrics({
        sectionsCount: uniqueSections.size,
        facultyCount: faculty.length,
        roomsCount: rooms.length,
        subjectsCount: subjects.length,
        entriesCount: entries.length,
        unresolvedConflicts: conflictSummary?.unresolved ?? 0,
      });
    } catch {
      // Keep zeroed defaults if offline
    }
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      router.push('/login');
      return;
    }
    loadMetrics();
  }, [router, loadMetrics]);

  const handleSeedBsanhs = async (gradeLevel: 'Grade 9' | 'Grade 10') => {
    setSeeding(true);
    setStatusMsg(null);
    try {
      const res = await apiPost<{ message: string }>(`/demo/seed-bsanhs?grade_level=${encodeURIComponent(gradeLevel)}`, {});
      setStatusMsg(res.message);
      await loadMetrics();
    } catch (err: any) {
      setStatusMsg(err.message || 'Failed to seed dataset.');
    } finally {
      setSeeding(false);
    }
  };

  const handleDownloadSf7 = () => {
    const token = getToken();
    const url = `${getApiOrigin()}/api/v1/reports/sf7?school_year=2026-2027`;
    fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((res) => {
        if (!res.ok) throw new Error('SF-7 export failed');
        return res.blob();
      })
      .then((blob) => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'Aquinian_Schedule_SF7.xlsx';
        a.click();
      })
      .catch((err) => setStatusMsg(err.message));
  };

  const handleLogout = () => {
    localStorage.removeItem('ascs_token');
    localStorage.removeItem('ascs_user');
    router.push('/login');
  };

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100vh',
      minHeight: '100dvh',
      backgroundColor: 'var(--color-background)',
      color: 'var(--color-textPrimary)',
      fontFamily: 'var(--font-body)',
    }}>
      <Head>
        <title>Aquinian Schedule — BSANHS Automated Scheduling</title>
      </Head>

      <header style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        padding: 'var(--spacing-md) var(--spacing-xl)',
        backgroundColor: 'var(--color-surface)',
        borderBottom: '1px solid var(--color-border)',
        position: 'sticky',
        top: 0,
        zIndex: 50,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-md)' }}>
          <div style={{
            width: 40,
            height: 40,
            borderRadius: 'var(--radius-sm)',
            backgroundColor: 'var(--color-primary)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: '#fff',
            fontWeight: 800,
            fontSize: 16,
          }}>
            AS
          </div>
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span style={{ fontWeight: 700, color: 'var(--color-primary)', fontSize: 18, lineHeight: 1.2 }}>
              Aquinian Schedule
            </span>
            <span style={{ fontSize: 12, color: 'var(--color-textMuted)' }}>
              Benigno S. Aquino National High School · Concepcion, Tarlac
            </span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-md)' }}>
          <button
            onClick={toggleTheme}
            style={{
              background: 'none',
              border: '1px solid var(--color-border)',
              cursor: 'pointer',
              color: 'var(--color-textSecondary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              padding: 8,
              borderRadius: 'var(--radius-sm)',
            }}
            title="Toggle Theme"
          >
            {resolvedTheme === 'dark' ? <SunIcon width={18} height={18} /> : <MoonIcon width={18} height={18} />}
          </button>

          <button
            onClick={handleLogout}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              backgroundColor: 'transparent',
              color: 'var(--color-danger)',
              border: '1px solid var(--color-border)',
              padding: '8px 14px',
              borderRadius: 'var(--radius-sm)',
              fontWeight: 600,
              fontSize: 13,
              cursor: 'pointer',
            }}
          >
            <ExitIcon />
            Logout
          </button>
        </div>
      </header>

      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        <nav style={{
          width: 240,
          backgroundColor: 'var(--color-surface)',
          borderRight: '1px solid var(--color-border)',
          display: 'flex',
          flexDirection: 'column',
          padding: 'var(--spacing-md)',
          gap: 'var(--spacing-sm)',
        }}>
          {[
            { id: 'Dashboard' as const, icon: <DashboardIcon /> },
            { id: 'View Schedule' as const, icon: <CalendarIcon /> },
            { id: 'Manage' as const, icon: <GearIcon /> },
          ].map(item => (
            <div
              key={item.id}
              onClick={() => setActiveSidebar(item.id)}
              style={{
                padding: '10px 14px',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                fontSize: 14,
                fontWeight: activeSidebar === item.id ? 600 : 500,
                color: activeSidebar === item.id ? 'var(--color-primary)' : 'var(--color-textSecondary)',
                backgroundColor: activeSidebar === item.id ? 'var(--color-surfaceElevated)' : 'transparent',
                borderLeft: activeSidebar === item.id ? '4px solid var(--color-primary)' : '4px solid transparent',
              }}
            >
              {item.icon}
              {item.id}
            </div>
          ))}

          <div style={{ marginTop: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
            <button
              onClick={() => router.push('/build')}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 8,
                padding: '10px 14px',
                background: 'var(--color-primary)',
                color: '#fff',
                border: 'none',
                borderRadius: 'var(--radius-sm)',
                fontWeight: 600,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              <LightningBoltIcon />
              Run Generation
            </button>
          </div>
        </nav>

        <main style={{ flex: 1, padding: 'var(--spacing-xl)', overflowY: 'auto', backgroundColor: 'var(--color-background)' }}>
          {activeSidebar === 'View Schedule' && (
            <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--spacing-md)', flexWrap: 'wrap', gap: 12 }}>
                <div>
                  <h1 style={{ margin: 0, fontSize: 24, fontWeight: 700, color: 'var(--color-textPrimary)' }}>
                    Active Timetable
                  </h1>
                  <p style={{ margin: '4px 0 0 0', color: 'var(--color-textSecondary)', fontSize: 13 }}>
                    School Year 2026-2027 · DepEd MATATAG & K-12 Compliant
                  </p>
                </div>
                <button
                  onClick={handleDownloadSf7}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    padding: '8px 14px',
                    backgroundColor: 'var(--color-surface)',
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-sm)',
                    fontWeight: 600,
                    fontSize: 13,
                    cursor: 'pointer',
                  }}
                >
                  <DownloadIcon />
                  Export SF-7 Excel
                </button>
              </div>
              <TimetableGrid />
            </div>
          )}

          {activeSidebar === 'Dashboard' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-xl)' }}>
              <div style={{
                background: 'linear-gradient(135deg, #0038A8 0%, #1e40af 100%)',
                color: '#fff',
                padding: 'var(--spacing-xl)',
                borderRadius: 'var(--radius-md)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 16,
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                    <div style={{
                      display: 'inline-block',
                      background: 'rgba(255,255,255,0.18)',
                      color: '#FFD700',
                      fontSize: 11,
                      fontWeight: 700,
                      padding: '3px 10px',
                      borderRadius: 12,
                      letterSpacing: '0.08em',
                      textTransform: 'uppercase',
                    }}>
                      Aquinian Schedule · Live Workspace
                    </div>
                    <div style={{
                      display: 'inline-block',
                      background: 'rgba(255,255,255,0.14)',
                      color: '#fff',
                      fontSize: 10,
                      fontWeight: 600,
                      padding: '2px 8px',
                      borderRadius: 8,
                      letterSpacing: '0.05em',
                      textTransform: 'uppercase',
                      border: '1px solid rgba(255,255,255,0.25)',
                    }}>
                      v1.2 — Paper-Compliant (DO 005/010/012 s.2024)
                    </div>
                  </div>
                  <h1 style={{ margin: 0, fontSize: 24, fontWeight: 800 }}>
                    Benigno S. Aquino National High School
                  </h1>
                  <p style={{ margin: '6px 0 0 0', opacity: 0.9, fontSize: 13 }}>
                    Concepcion, Tarlac · Schools Division of Tarlac Province · SY 2026-2027
                  </p>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    disabled={seeding}
                    onClick={() => handleSeedBsanhs('Grade 10')}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '8px 14px',
                      borderRadius: 8,
                      border: '1px solid rgba(255,255,255,0.35)',
                      background: 'rgba(255,255,255,0.14)',
                      color: '#fff',
                      fontSize: 13,
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <ReloadIcon />
                    {seeding ? 'Loading...' : 'Load BSANHS Grade 10'}
                  </button>
                  <button
                    disabled={seeding}
                    onClick={() => handleSeedBsanhs('Grade 9')}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '8px 14px',
                      borderRadius: 8,
                      border: '1px solid rgba(255,255,255,0.35)',
                      background: 'rgba(255,255,255,0.14)',
                      color: '#fff',
                      fontSize: 13,
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <ReloadIcon />
                    Load BSANHS Grade 9
                  </button>
                </div>
              </div>

              {statusMsg && (
                <div style={{
                  padding: '10px 14px',
                  borderRadius: 8,
                  backgroundColor: '#eff6ff',
                  border: '1px solid #bfdbfe',
                  color: '#1e40af',
                  fontSize: 13,
                  fontWeight: 500,
                }}>
                  {statusMsg}
                </div>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 'var(--spacing-md)' }}>
                {[
                  { label: 'Active Sections', val: metrics.sectionsCount, desc: 'Sections with scheduled slots' },
                  { label: 'Faculty Members', val: metrics.facultyCount, desc: 'Registered teachers' },
                  { label: 'Classrooms & Labs', val: metrics.roomsCount, desc: 'Available rooms' },
                  { label: 'Subjects', val: metrics.subjectsCount, desc: 'Curriculum offerings' },
                  { label: 'Scheduled Slots', val: metrics.entriesCount, desc: 'Persisted timetable entries' },
                  { label: 'Unresolved Conflicts', val: metrics.unresolvedConflicts, desc: 'Flagged by verifier' },
                ].map((kpi) => (
                  <div key={kpi.label} style={{
                    backgroundColor: 'var(--color-surface)',
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-md)',
                    padding: 'var(--spacing-lg)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 4,
                  }}>
                    <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--color-textMuted)', textTransform: 'uppercase' }}>
                      {kpi.label}
                    </span>
                    <span style={{ fontSize: 28, fontWeight: 800, color: 'var(--color-primary)' }}>
                      {kpi.val}
                    </span>
                    <span style={{ fontSize: 11, color: 'var(--color-textSecondary)' }}>
                      {kpi.desc}
                    </span>
                  </div>
                ))}
              </div>

              <div>
                <h2 style={{ fontSize: 17, fontWeight: 700, margin: '0 0 var(--spacing-md) 0' }}>
                  Quick Actions
                </h2>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: 'var(--spacing-md)' }}>
                  <div onClick={() => setActiveSidebar('View Schedule')} style={actionCardStyle}>
                    <h3 style={actionTitleStyle}><CalendarIcon /> Open Class Timetable</h3>
                    <p style={actionDescStyle}>Browse section, teacher, and room grids with conflict inspection.</p>
                  </div>
                  <div onClick={() => router.push('/build')} style={actionCardStyle}>
                    <h3 style={actionTitleStyle}><LightningBoltIcon /> Schedule Solver & Builder</h3>
                    <p style={actionDescStyle}>Run OR-Tools CP-SAT optimization and finalize generated timetables.</p>
                  </div>
                  <div onClick={() => router.push('/conflicts')} style={actionCardStyle}>
                    <h3 style={actionTitleStyle}><ExclamationTriangleIcon /> Conflict Detection Center</h3>
                    <p style={actionDescStyle}>Scan for room overlaps, teacher double-booking, and DepEd compliance.</p>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeSidebar === 'Manage' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-lg)' }}>
              <div>
                <h1 style={{ margin: 0, fontSize: 22, fontWeight: 800 }}>School Catalogs & Resources</h1>
                <p style={{ margin: '4px 0 0 0', color: 'var(--color-textSecondary)', fontSize: 13 }}>
                  Manage faculty availability masks, room inventories, and DepEd subject offerings.
                </p>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 'var(--spacing-lg)' }}>
                <div onClick={() => router.push('/manage/faculty')} style={actionCardStyle}>
                  <h3 style={actionTitleStyle}><PersonIcon /> Faculty Directory ({metrics.facultyCount})</h3>
                  <p style={actionDescStyle}>Manage teachers, departments, specializations, and 5x8 availability masks.</p>
                </div>
                <div onClick={() => router.push('/manage/rooms')} style={actionCardStyle}>
                  <h3 style={actionTitleStyle}><HomeIcon /> Room Inventory ({metrics.roomsCount})</h3>
                  <p style={actionDescStyle}>Manage academic rooms, science laboratories, and computer labs.</p>
                </div>
                <div onClick={() => router.push('/manage/subjects')} style={actionCardStyle}>
                  <h3 style={actionTitleStyle}><ReaderIcon /> Subject Offerings ({metrics.subjectsCount})</h3>
                  <p style={actionDescStyle}>Configure DepEd JHS/SHS curriculum, weekly hours, and lab flags.</p>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

const actionCardStyle: React.CSSProperties = {
  backgroundColor: 'var(--color-surface)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  padding: 'var(--spacing-lg)',
  cursor: 'pointer',
};

const actionTitleStyle: React.CSSProperties = {
  margin: '0 0 6px 0',
  fontSize: 15,
  color: 'var(--color-primary)',
  display: 'flex',
  alignItems: 'center',
  gap: 8,
};

const actionDescStyle: React.CSSProperties = {
  margin: 0,
  fontSize: 13,
  color: 'var(--color-textSecondary)',
};
