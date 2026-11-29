import React, { useEffect } from 'react';
import Head from 'next/head';
import { useRouter } from 'next/router';
import {
  DashboardIcon,
  PersonIcon,
  HomeIcon,
  ReaderIcon,
  LightningBoltIcon,
  ExclamationTriangleIcon,
  ExitIcon,
  CalendarIcon,
  TableIcon,
} from '@radix-ui/react-icons';

interface AppShellProps {
  children: React.ReactNode;
  activePage: string;
}

export default function AppShell({ children, activePage }: AppShellProps) {
  const router = useRouter();

  useEffect(() => {
    const token = localStorage.getItem('ascs_token');
    if (!token) router.push('/login');
  }, [router]);

  const handleLogout = () => {
    localStorage.removeItem('ascs_token');
    localStorage.removeItem('ascs_user');
    router.push('/login');
  };

  const navItems = [
    { label: 'Dashboard', path: '/', icon: <DashboardIcon /> },
    { label: 'Timetable', path: '/?view=timetable', icon: <CalendarIcon /> },
    { label: 'Faculty', path: '/manage/faculty', icon: <PersonIcon /> },
    { label: 'Rooms', path: '/manage/rooms', icon: <HomeIcon /> },
    { label: 'Subjects', path: '/manage/subjects', icon: <ReaderIcon /> },
    { label: 'Build Schedule', path: '/build', icon: <LightningBoltIcon /> },
    { label: 'Evaluation', path: '/evaluate', icon: <TableIcon /> },
    { label: 'Conflicts', path: '/conflicts', icon: <ExclamationTriangleIcon /> },
  ];

  return (
    <div style={s.container}>
      <Head>
        <title>{activePage} — Aquinian Schedule</title>
      </Head>

      <header style={s.masthead}>
        <div style={s.mastheadLeft}>
          <div style={s.logoMark}>AS</div>
          <div>
            <div style={s.agencyName}>Aquinian Schedule <span style={{ fontSize: 10, fontWeight: 600, opacity: 0.8, marginLeft: 8, padding: '2px 6px', background: 'rgba(0,56,168,0.15)', borderRadius: 6 }}>v1.2</span></div>
            <div style={s.systemName}>Benigno S. Aquino National High School · Automated Class Scheduler</div>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <button style={s.logoutBtn} onClick={handleLogout}>
            <ExitIcon />
            <span>Logout</span>
          </button>
        </div>
      </header>

      <div style={s.body}>
        <nav style={s.sidebar}>
          {navItems.map(item => {
            const active = activePage === item.label;
            return (
              <div
                key={item.label}
                style={active ? { ...s.navItem, ...s.navItemActive } : s.navItem}
                onClick={() => router.push(item.path)}
              >
                {item.icon}
                <span>{item.label}</span>
              </div>
            );
          })}
        </nav>

        <main style={s.content}>{children}</main>
      </div>
    </div>
  );
}

const s: Record<string, React.CSSProperties> = {
  container: { display: 'flex', flexDirection: 'column', height: '100vh', fontFamily: 'Inter, system-ui, sans-serif', backgroundColor: '#f4f6f9', color: '#0f172a' },
  masthead: { backgroundColor: '#fff', padding: '12px 28px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid #e2e8f0', position: 'sticky', top: 0, zIndex: 50 },
  mastheadLeft: { display: 'flex', alignItems: 'center', gap: 14 },
  logoMark: { width: 38, height: 38, borderRadius: 8, backgroundColor: '#0038A8', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: 15 },
  agencyName: { fontWeight: 700, fontSize: 17, color: '#0038A8', lineHeight: 1.2 },
  systemName: { fontWeight: 500, fontSize: 12, color: '#64748b' },
  logoutBtn: { display: 'flex', alignItems: 'center', gap: 6, backgroundColor: '#0038A8', color: '#fff', padding: '8px 16px', borderRadius: 8, fontWeight: 600, fontSize: 13, border: 'none', cursor: 'pointer' },
  body: { display: 'flex', flex: 1, overflow: 'hidden' },
  sidebar: { width: 230, backgroundColor: '#fff', padding: '20px 12px', display: 'flex', flexDirection: 'column', gap: 4, borderRight: '1px solid #e2e8f0' },
  navItem: { padding: '10px 14px', borderRadius: 8, cursor: 'pointer', color: '#475569', fontSize: 14, fontWeight: 500, display: 'flex', alignItems: 'center', gap: 10 },
  navItemActive: { backgroundColor: '#eff6ff', color: '#0038A8', borderLeft: '4px solid #0038A8', fontWeight: 600, paddingLeft: 10 },
  content: { flex: 1, padding: 28, overflowY: 'auto', backgroundColor: '#f4f6f9' },
};
