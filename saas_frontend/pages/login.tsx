import React, { useState } from 'react';
import Head from 'next/head';
import { useRouter } from 'next/router';
import { LockClosedIcon, PersonIcon } from '@radix-ui/react-icons';
import { getApiOrigin } from '../lib/api';
import { registrationEnabled } from '../lib/tenant';

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');

  const apiBase = `${getApiOrigin()}/api/v1`;
  const allowRegistration = registrationEnabled();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username || !password) return;
    setLoading(true);
    setError('');
    setInfo('');

    try {
      if (mode === 'register') {
        const regRes = await fetch(`${apiBase}/auth/register`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password }),
        });
        const regData = await regRes.json().catch(() => ({}));
        if (!regRes.ok) throw new Error(regData.detail || 'Registration failed');
        setInfo('Account created. Signing in...');
      }

      const form = new URLSearchParams();
      form.append('username', username);
      form.append('password', password);

      const res = await fetch(`${apiBase}/auth/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: form.toString(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Invalid username or password');

      localStorage.setItem('ascs_token', data.access_token);
      localStorage.setItem('ascs_user', JSON.stringify({
        username: data.username,
        role: data.role,
        tenant_id: data.tenant_id,
      }));
      router.push('/');
    } catch (err: any) {
      setError(err.message || 'Unable to reach Aquinian Schedule API');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={styles.page}>
      <Head>
        <title>Sign In — Aquinian Schedule</title>
      </Head>

      <div style={styles.card}>
        <div style={styles.brandRow}>
          <div style={styles.logoBadge}>AS</div>
          <div style={{ textAlign: 'left' }}>
            <div style={styles.brandTitle}>Aquinian Schedule</div>
            <div style={styles.brandSub}>Benigno S. Aquino National High School</div>
          </div>
        </div>

        {allowRegistration && (
          <div style={styles.tabRow}>
            <button
              type="button"
              onClick={() => { setMode('login'); setError(''); setInfo(''); }}
              style={mode === 'login' ? styles.tabActive : styles.tab}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => { setMode('register'); setError(''); setInfo(''); }}
              style={mode === 'register' ? styles.tabActive : styles.tab}
            >
              Create Account
            </button>
          </div>
        )}

        {error && <div style={styles.errorBox}>{error}</div>}
        {info && <div style={styles.infoBox}>{info}</div>}

        <form onSubmit={handleSubmit} style={styles.form}>
          <label style={styles.label}>
            <span style={styles.labelText}><PersonIcon /> Username or DepEd Email</span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="admin@deped.gov.ph"
              required
              style={styles.input}
            />
          </label>

          <label style={styles.label}>
            <span style={styles.labelText}><LockClosedIcon /> Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              required
              style={styles.input}
            />
          </label>

          <button type="submit" disabled={loading} style={styles.submitBtn}>
            {loading ? 'Please wait...' : mode === 'login' || !allowRegistration ? 'Sign In' : 'Create Account & Sign In'}
          </button>
        </form>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    minHeight: '100vh',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#f4f6f9',
    fontFamily: 'Inter, system-ui, sans-serif',
    padding: 16,
  },
  card: {
    width: '100%',
    maxWidth: 420,
    backgroundColor: '#ffffff',
    border: '1px solid #e2e8f0',
    borderRadius: 12,
    padding: 32,
    boxShadow: '0 8px 24px rgba(15, 23, 42, 0.06)',
  },
  brandRow: {
    display: 'flex',
    alignItems: 'center',
    gap: 12,
    marginBottom: 24,
  },
  logoBadge: {
    width: 42,
    height: 42,
    borderRadius: 8,
    backgroundColor: '#0038A8',
    color: '#ffffff',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontWeight: 800,
    fontSize: 16,
    flexShrink: 0,
  },
  brandTitle: {
    fontWeight: 700,
    fontSize: 18,
    color: '#0038A8',
    lineHeight: 1.2,
  },
  brandSub: {
    fontSize: 12,
    color: '#64748b',
  },
  tabRow: {
    display: 'grid',
    gridTemplateColumns: '1fr 1fr',
    gap: 8,
    marginBottom: 20,
    backgroundColor: '#f1f5f9',
    padding: 4,
    borderRadius: 8,
  },
  tab: {
    padding: '8px 12px',
    border: 'none',
    background: 'transparent',
    borderRadius: 6,
    fontSize: 13,
    fontWeight: 600,
    color: '#475569',
    cursor: 'pointer',
  },
  tabActive: {
    padding: '8px 12px',
    border: 'none',
    background: '#ffffff',
    borderRadius: 6,
    fontSize: 13,
    fontWeight: 600,
    color: '#0038A8',
    boxShadow: '0 1px 3px rgba(0,0,0,0.08)',
    cursor: 'pointer',
  },
  errorBox: {
    backgroundColor: '#fef2f2',
    border: '1px solid #fecaca',
    color: '#b91c1c',
    padding: '10px 12px',
    borderRadius: 8,
    fontSize: 13,
    marginBottom: 16,
  },
  infoBox: {
    backgroundColor: '#eff6ff',
    border: '1px solid #bfdbfe',
    color: '#1d4ed8',
    padding: '10px 12px',
    borderRadius: 8,
    fontSize: 13,
    marginBottom: 16,
  },
  form: {
    display: 'flex',
    flexDirection: 'column',
    gap: 16,
  },
  label: {
    display: 'flex',
    flexDirection: 'column',
    gap: 6,
  },
  labelText: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    fontSize: 13,
    fontWeight: 600,
    color: '#334155',
  },
  input: {
    padding: '10px 12px',
    borderRadius: 8,
    border: '1px solid #cbd5e1',
    fontSize: 14,
    outline: 'none',
  },
  submitBtn: {
    marginTop: 4,
    padding: '11px 16px',
    borderRadius: 8,
    border: 'none',
    backgroundColor: '#0038A8',
    color: '#ffffff',
    fontSize: 14,
    fontWeight: 600,
    cursor: 'pointer',
  },
};
