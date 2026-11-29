import React, { useState, useMemo } from 'react';
import {
  MagnifyingGlassIcon,
  DownloadIcon,
  ReloadIcon,
  CheckCircledIcon,
  PersonIcon,
  HomeIcon,
  BookmarkIcon,
  FileTextIcon
} from '@radix-ui/react-icons';
import {
  getBSANHSData,
  DAYS,
  getSubjectColor,
  getGradeBadgeStyle,
  GRADE_LEVELS,
  GradeLevel,
  BSANHSSection
} from '../lib/bsanhsData';
import { apiPost } from '../lib/api';
import { ImportPdfModal } from './ImportPdfModal';

type ViewMode = 'section' | 'instructor';

export const TimetableGrid: React.FC = () => {
  const [activeGrade, setActiveGrade]     = useState<GradeLevel>('Grade 9');
  const [viewMode, setViewMode]           = useState<ViewMode>('section');
  const [selectedSecId, setSelectedSecId] = useState<number>(() => getBSANHSData('Grade 9').sections[0]?.id ?? 1);
  const [selectedTeacher, setSelectedTeacher] = useState<string>(() => getBSANHSData('Grade 9').teachers[0] || '');
  const [searchQuery, setSearchQuery]     = useState('');
  const [isSyncing, setIsSyncing]         = useState(false);
  const [syncStatus, setSyncStatus]       = useState<string | null>(null);
  const [isPdfModalOpen, setIsPdfModalOpen] = useState(false);

  // Active grade data (reactive to tab switch)
  const gradeData = useMemo(() => getBSANHSData(activeGrade), [activeGrade]);

  // Reset selectors when grade changes
  const handleGradeSwitch = (grade: GradeLevel) => {
    if (grade === activeGrade) return;
    setActiveGrade(grade);
    const data = getBSANHSData(grade);
    setSelectedSecId(data.sections[0]?.id ?? 1);
    setSelectedTeacher(data.teachers[0] || '');
    setSearchQuery('');
    setSyncStatus(null);
  };

  // Current section metadata
  const currentSection = useMemo(() => {
    return gradeData.sections.find(s => s.id === selectedSecId) || gradeData.sections[0];
  }, [selectedSecId, gradeData]);

  // Lookup map for section view: (day, period) -> entry
  const sectionLookup = useMemo(() => {
    const map = new Map<string, (typeof gradeData.entries)[0]>();
    for (const e of gradeData.entries) {
      if (e.secId === selectedSecId) {
        map.set(`${e.day}-${e.period}`, e);
      }
    }
    return map;
  }, [selectedSecId, gradeData]);

  // Lookup map for instructor view: (day, period) -> entry & section
  const instructorLookup = useMemo(() => {
    const map = new Map<string, { subject: string; sectionName: string; room?: string }>();
    const secNameMap = new Map(gradeData.sections.map(s => [s.id, s.name]));
    for (const e of gradeData.entries) {
      if (e.teacher && e.teacher.toLowerCase() === selectedTeacher.toLowerCase()) {
        map.set(`${e.day}-${e.period}`, {
          subject: e.subject,
          sectionName: secNameMap.get(e.secId) || `Sec ${e.secId}`,
          room: e.room,
        });
      }
    }
    return map;
  }, [selectedTeacher, gradeData]);

  // Trigger backend seed if desired
  const handleSeedBackend = async () => {
    setIsSyncing(true);
    setSyncStatus(null);
    try {
      const res = await apiPost('/demo/seed-bsanhs', { clear_existing: true, grade_level: activeGrade });
      setSyncStatus(`Successfully seeded ${res.schedule_entries_count || gradeData.entries.length} ${activeGrade} slots to backend database!`);
    } catch (err: any) {
      setSyncStatus(`Sync notice: Running in self-contained demo mode (${err.message || 'local'}).`);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleExportCSV = () => {
    const rows = [['Period', 'Time', ...DAYS]];
    for (const p of gradeData.periods) {
      if (p.isBreak) {
        rows.push(['BREAK', p.time, p.breakName || 'RECESS', p.breakName || 'RECESS', p.breakName || 'RECESS', p.breakName || 'RECESS', p.breakName || 'RECESS']);
      } else {
        const row = [`P${p.period}`, p.time];
        for (let d = 0; d < 5; d++) {
          if (viewMode === 'section') {
            const entry = sectionLookup.get(`${d}-${p.period}`);
            row.push(entry ? `${entry.subject} (${entry.teacher || 'TBA'})` : '');
          } else {
            const entry = instructorLookup.get(`${d}-${p.period}`);
            row.push(entry ? `${entry.subject} (${entry.sectionName})` : '');
          }
        }
        rows.push(row);
      }
    }
    const csvContent = 'data:text/csv;charset=utf-8,' + rows.map(e => e.map(cell => `"${cell}"`).join(',')).join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `BSANHS_${activeGrade.replace(' ', '')}_Schedule_${viewMode}_${selectedSecId}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const gradeBadge = getGradeBadgeStyle(activeGrade);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--spacing-md)', height: '100%' }}>

      {/* ── Grade Level Tab Switcher ── */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        background: 'var(--color-surface)',
        padding: 'var(--spacing-sm) var(--spacing-lg)',
        borderRadius: 'var(--radius-md)',
        border: '1px solid var(--color-border)',
        flexWrap: 'wrap',
      }}>
        <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-textMuted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginRight: '4px' }}>
          Grade Level:
        </span>
        <div style={{
          display: 'inline-flex',
          backgroundColor: 'var(--color-surfaceElevated)',
          padding: '3px',
          borderRadius: 'var(--radius-sm)',
          border: '1px solid var(--color-border)',
          gap: '2px',
        }}>
          {GRADE_LEVELS.map((grade) => {
            const isActive = activeGrade === grade;
            const badge = getGradeBadgeStyle(grade);
            return (
              <button
                key={grade}
                id={`grade-tab-${grade.replace(' ', '-').toLowerCase()}`}
                onClick={() => handleGradeSwitch(grade)}
                style={{
                  padding: '7px 18px',
                  border: 'none',
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  fontWeight: 700,
                  fontSize: '13px',
                  backgroundColor: isActive ? badge.bg : 'transparent',
                  color: isActive ? badge.color : 'var(--color-textSecondary)',
                  transition: 'all 0.18s ease',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  whiteSpace: 'nowrap',
                  boxShadow: isActive ? `0 0 0 1.5px ${badge.color}44` : 'none',
                }}
              >
                🎓 {grade}
                <span style={{
                  fontSize: '10px',
                  fontWeight: 700,
                  background: isActive ? badge.color : 'var(--color-border)',
                  color: isActive ? '#fff' : 'var(--color-textMuted)',
                  borderRadius: '10px',
                  padding: '1px 7px',
                  transition: 'all 0.18s ease',
                }}>
                  {grade === 'Grade 9' ? '35 sec' : '30 sec'}
                </span>
              </button>
            );
          })}
        </div>
        <span style={{
          marginLeft: 'auto',
          fontSize: '11px',
          fontWeight: 500,
          padding: '3px 10px',
          borderRadius: '12px',
          background: gradeBadge.bg,
          color: gradeBadge.color,
          border: `1px solid ${gradeBadge.color}33`,
        }}>
          {gradeData.sections.length} Sections · {gradeData.entries.length} Scheduled Slots
        </span>
      </div>

      {/* ── Top Action Bar ── */}
      <div style={{
        display: 'flex',
        flexWrap: 'wrap',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: 'var(--spacing-md)',
        background: 'var(--color-surface)',
        padding: 'var(--spacing-md) var(--spacing-lg)',
        borderRadius: 'var(--radius-md)',
        border: '1px solid var(--color-border)',
      }}>
        {/* Left: Mode toggle & Selectors */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-md)', flexWrap: 'wrap' }}>
          <div style={{
            display: 'inline-flex',
            backgroundColor: 'var(--color-surfaceElevated)',
            padding: '3px',
            borderRadius: 'var(--radius-sm)',
            border: '1px solid var(--color-border)',
          }}>
            <button
              id="view-mode-section"
              onClick={() => setViewMode('section')}
              style={{
                padding: '6px 14px',
                border: 'none',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '13px',
                backgroundColor: viewMode === 'section' ? 'var(--color-primary)' : 'transparent',
                color: viewMode === 'section' ? '#fff' : 'var(--color-textSecondary)',
                transition: 'var(--transition-default)',
              }}
            >
              Section Timetable
            </button>
            <button
              id="view-mode-instructor"
              onClick={() => setViewMode('instructor')}
              style={{
                padding: '6px 14px',
                border: 'none',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '13px',
                backgroundColor: viewMode === 'instructor' ? 'var(--color-primary)' : 'transparent',
                color: viewMode === 'instructor' ? '#fff' : 'var(--color-textSecondary)',
                transition: 'var(--transition-default)',
              }}
            >
              Instructor Program
            </button>
          </div>

          {viewMode === 'section' ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <label style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-textMuted)' }}>Section:</label>
              <select
                id="section-selector"
                value={selectedSecId}
                onChange={(e) => setSelectedSecId(Number(e.target.value))}
                style={{
                  padding: '7px 12px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-surfaceElevated)',
                  color: 'var(--color-textPrimary)',
                  fontWeight: 600,
                  fontSize: '13px',
                  cursor: 'pointer',
                  outline: 'none',
                }}
              >
                {gradeData.sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.specialization})
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <label style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-textMuted)' }}>Faculty Member:</label>
              <select
                id="teacher-selector"
                value={selectedTeacher}
                onChange={(e) => setSelectedTeacher(e.target.value)}
                style={{
                  padding: '7px 12px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-surfaceElevated)',
                  color: 'var(--color-textPrimary)',
                  fontWeight: 600,
                  fontSize: '13px',
                  cursor: 'pointer',
                  outline: 'none',
                }}
              >
                {gradeData.teachers.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {/* Right: Search, Export, and Backend Seed */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)', flexWrap: 'wrap' }}>
          <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
            <MagnifyingGlassIcon style={{ position: 'absolute', left: '10px', color: 'var(--color-textMuted)' }} />
            <input
              id="subject-search"
              type="text"
              placeholder="Filter subjects..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{
                padding: '6px 10px 6px 32px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--color-border)',
                background: 'var(--color-surfaceElevated)',
                color: 'var(--color-textPrimary)',
                fontSize: '13px',
                outline: 'none',
                width: '160px',
              }}
            />
          </div>

          <button
            id="import-pdf-btn"
            onClick={() => setIsPdfModalOpen(true)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '6px 14px',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--color-primary)',
              background: 'rgba(0, 56, 168, 0.08)',
              color: 'var(--color-primary)',
              fontSize: '13px',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.15s ease',
            }}
          >
            <FileTextIcon /> Import Schedule PDF
          </button>

          <button
            id="export-csv-btn"
            onClick={handleExportCSV}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '6px 12px',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--color-border)',
              background: 'var(--color-surfaceElevated)',
              color: 'var(--color-textPrimary)',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            <DownloadIcon /> Export CSV
          </button>

          <button
            id="seed-backend-btn"
            onClick={handleSeedBackend}
            disabled={isSyncing}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '6px 14px',
              borderRadius: 'var(--radius-sm)',
              border: 'none',
              background: 'var(--color-primary)',
              color: '#fff',
              fontSize: '13px',
              fontWeight: 600,
              cursor: isSyncing ? 'not-allowed' : 'pointer',
              opacity: isSyncing ? 0.7 : 1,
            }}
          >
            <ReloadIcon className={isSyncing ? 'spin' : ''} />
            {isSyncing ? 'Seeding...' : `Seed ${activeGrade}`}
          </button>
        </div>
      </div>

      {syncStatus && (
        <div style={{
          padding: '8px 14px',
          borderRadius: 'var(--radius-sm)',
          backgroundColor: '#eff6ff',
          color: '#1e40af',
          border: '1px solid #bfdbfe',
          fontSize: '13px',
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
        }}>
          <CheckCircledIcon /> {syncStatus}
        </div>
      )}

      {/* Section / Teacher Meta Card */}
      {viewMode === 'section' && currentSection && (
        <div style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 'var(--spacing-lg)',
          alignItems: 'center',
          background: 'var(--color-surfaceElevated)',
          padding: '10px 18px',
          borderRadius: 'var(--radius-sm)',
          borderLeft: `4px solid ${gradeBadge.color}`,
          border: '1px solid var(--color-border)',
          fontSize: '13px',
        }}>
          {/* Grade badge */}
          <span style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '4px',
            background: gradeBadge.bg,
            color: gradeBadge.color,
            borderRadius: '12px',
            padding: '2px 10px',
            fontWeight: 700,
            fontSize: '11px',
            border: `1px solid ${gradeBadge.color}44`,
          }}>
            🎓 {activeGrade}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <BookmarkIcon style={{ color: 'var(--color-primary)' }} />
            <b>Section:</b> {currentSection.name}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <PersonIcon style={{ color: 'var(--color-primary)' }} />
            <b>Adviser:</b> {currentSection.adviser}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <HomeIcon style={{ color: 'var(--color-primary)' }} />
            <b>Base Room:</b> {currentSection.room}
          </span>
          <span>
            <b>Specialization:</b> {currentSection.specialization}
          </span>
        </div>
      )}

      {/* Weekly Timetable Table */}
      <div style={{
        overflowX: 'auto',
        borderRadius: 'var(--radius-md)',
        border: '1px solid var(--color-border)',
        background: 'var(--color-surface)',
        boxShadow: 'var(--color-glassShadow)',
      }}>
        <table style={{
          width: '100%',
          borderCollapse: 'collapse',
          textAlign: 'left',
          fontSize: '12px',
        }}>
          <thead>
            <tr style={{ background: 'var(--color-primary)', color: '#ffffff' }}>
              <th style={{ padding: '10px 14px', width: '130px', borderRight: '1px solid rgba(255,255,255,0.1)' }}>
                Time Slot
              </th>
              {DAYS.map((day) => (
                <th key={day} style={{ padding: '10px 14px', borderRight: '1px solid rgba(255,255,255,0.1)' }}>
                  {day}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {gradeData.periods.map((periodRow, pIdx) => {
              if (periodRow.isBreak) {
                return (
                  <tr key={`break-${pIdx}`} style={{ background: '#fef9c3', borderTop: '1px solid #fde047', borderBottom: '1px solid #fde047' }}>
                    <td style={{
                      padding: '8px 14px',
                      fontWeight: 700,
                      color: '#854d0e',
                      fontSize: '11px',
                      borderRight: '1px solid #fde047',
                    }}>
                      {periodRow.time}
                    </td>
                    <td colSpan={5} style={{
                      padding: '8px 14px',
                      textAlign: 'center',
                      fontWeight: 700,
                      letterSpacing: '0.08em',
                      color: '#854d0e',
                      fontSize: '11px',
                    }}>
                      ── {periodRow.breakName || 'RECESS / HEALTH BREAK'} ──
                    </td>
                  </tr>
                );
              }

              const pNum = periodRow.period!;

              return (
                <tr key={`period-${pNum}`} style={{ borderBottom: '1px solid var(--color-border)' }}>
                  <td style={{
                    padding: '8px 12px',
                    background: 'var(--color-surfaceElevated)',
                    fontWeight: 700,
                    color: 'var(--color-textSecondary)',
                    fontSize: '11px',
                    borderRight: '1px solid var(--color-border)',
                    whiteSpace: 'nowrap',
                  }}>
                    <div>Period {pNum}</div>
                    <div style={{ fontSize: '10px', color: 'var(--color-textMuted)', fontWeight: 400 }}>{periodRow.time}</div>
                  </td>

                  {DAYS.map((_, dayIdx) => {
                    let cellContent: { subject: string; teacherOrSection: string; room?: string } | null = null;

                    if (viewMode === 'section') {
                      const entry = sectionLookup.get(`${dayIdx}-${pNum}`);
                      if (entry) {
                        cellContent = {
                          subject: entry.subject,
                          teacherOrSection: entry.teacher || '',
                          room: entry.room,
                        };
                      }
                    } else {
                      const entry = instructorLookup.get(`${dayIdx}-${pNum}`);
                      if (entry) {
                        cellContent = {
                          subject: entry.subject,
                          teacherOrSection: entry.sectionName,
                          room: entry.room,
                        };
                      }
                    }

                    const matchesSearch = !searchQuery || (cellContent && (
                      cellContent.subject.toLowerCase().includes(searchQuery.toLowerCase()) ||
                      cellContent.teacherOrSection.toLowerCase().includes(searchQuery.toLowerCase()) ||
                      (cellContent.room && cellContent.room.toLowerCase().includes(searchQuery.toLowerCase()))
                    ));

                    if (!cellContent) {
                      return (
                        <td key={dayIdx} style={{
                          padding: '6px',
                          borderRight: '1px solid var(--color-border)',
                          background: 'transparent',
                        }} />
                      );
                    }

                    const palette = getSubjectColor(cellContent.subject);

                    return (
                      <td key={dayIdx} style={{
                        padding: '5px',
                        borderRight: '1px solid var(--color-border)',
                        verticalAlign: 'top',
                        opacity: matchesSearch ? 1 : 0.25,
                      }}>
                        <div style={{
                          backgroundColor: palette.bg,
                          color: palette.text,
                          borderLeft: `3px solid ${palette.border}`,
                          border: `1px solid ${palette.border}33`,
                          borderRadius: 'var(--radius-sm)',
                          padding: '6px 8px',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: '2px',
                          boxShadow: '0 1px 2px rgba(0,0,0,0.03)',
                        }}>
                          <span style={{ fontWeight: 700, fontSize: '11px', lineHeight: 1.2 }}>
                            {cellContent.subject}
                          </span>
                          <span style={{
                            fontSize: '10px',
                            fontWeight: 500,
                            color: palette.text,
                            opacity: 0.85,
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }} title={cellContent.teacherOrSection}>
                            {cellContent.teacherOrSection}
                          </span>
                          {cellContent.room && (
                            <span style={{
                              display: 'inline-block',
                              fontSize: '9px',
                              fontWeight: 600,
                              background: 'rgba(255,255,255,0.7)',
                              border: `1px solid ${palette.border}55`,
                              borderRadius: '3px',
                              padding: '1px 4px',
                              marginTop: '2px',
                              width: 'fit-content',
                            }}>
                              Rm {cellContent.room}
                            </span>
                          )}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* PDF Schedule Ingestion Modal */}
      <ImportPdfModal
        isOpen={isPdfModalOpen}
        onClose={() => setIsPdfModalOpen(false)}
        onImportComplete={(grade, result) => {
          handleGradeSwitch(grade);
          setSyncStatus(`Successfully imported ${result?.filename || 'DepEd Schedule PDF'}! Loaded ${result?.entriesCount || 'schedule'} slots for ${grade}.`);
        }}
      />
    </div>
  );
};
