/**
 * saas_frontend/lib/bsanhsData.ts
 * Multi-grade BSANHS Schedule dataset helper and typing.
 * Supports Grade 9 (35 sections) and Grade 10 (30 sections).
 */

import grade10Raw from './bsanhs_data.json';
import grade9Raw  from './bsanhs_grade9_data.json';

export interface BSANHSSection {
  id:             number;
  name:           string;
  adviser:        string;
  specialization: string;
  room:           string;
}

export interface BSANHSPeriod {
  period:    number | null;
  time:      string;
  isBreak:   boolean;
  breakName: string | null;
}

export interface BSANHSScheduleEntry {
  secId:    number;
  subject:  string;
  day:      number; // 0=Mon ... 4=Fri
  period:   number; // 1-10
  teacher?: string;
  room?:    string;
}

export interface BSANHSData {
  sections: BSANHSSection[];
  periods:  BSANHSPeriod[];
  teachers: string[];
  entries:  BSANHSScheduleEntry[];
}

export type GradeLevel = 'Grade 9' | 'Grade 10';

export const BSANHS_GRADE9_DATA:  BSANHSData = grade9Raw  as BSANHSData;
export const BSANHS_GRADE10_DATA: BSANHSData = grade10Raw as BSANHSData;

/** Legacy alias – defaults to Grade 10 for backward compatibility */
export const BSANHS_DATA: BSANHSData = BSANHS_GRADE10_DATA;

/** Returns the correct dataset for a given grade level */
export function getBSANHSData(grade: GradeLevel): BSANHSData {
  return grade === 'Grade 9' ? BSANHS_GRADE9_DATA : BSANHS_GRADE10_DATA;
}

export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'];

export const GRADE_LEVELS: GradeLevel[] = ['Grade 9', 'Grade 10'];

// DepEd / ASCS color palette for subjects
const SUBJECT_PALETTES: Record<string, { bg: string; text: string; border: string }> = {
  Mathematics:      { bg: '#dbeafe', text: '#1e3a8a', border: '#3b82f6' },
  Science:          { bg: '#dcfce7', text: '#14532d', border: '#22c55e' },
  English:          { bg: '#fef9c3', text: '#713f12', border: '#eab308' },
  Filipino:         { bg: '#ffedd5', text: '#7c2d12', border: '#f97316' },
  AP:               { bg: '#ede9fe', text: '#3b0764', border: '#8b5cf6' },
  'Values Ed.':     { bg: '#fce7f3', text: '#831843', border: '#ec4899' },
  'VALUES ED.':     { bg: '#fce7f3', text: '#831843', border: '#ec4899' },
  MAPEH:            { bg: '#ccfbf1', text: '#134e4a', border: '#14b8a6' },
  TVE:              { bg: '#fee2e2', text: '#7f1d1d', border: '#ef4444' },
  Electronics:      { bg: '#e0f2fe', text: '#0c4a6e', border: '#0284c7' },
  Entrepreneurship: { bg: '#f0fdf4', text: '#14532d', border: '#16a34a' },
  'Research II':    { bg: '#fdf4ff', text: '#581c87', border: '#c026d3' },
  'Research I':     { bg: '#fdf4ff', text: '#581c87', border: '#c026d3' },
  RHGP:             { bg: '#f1f5f9', text: '#334155', border: '#64748b' },
};

export function getSubjectColor(subject: string) {
  if (SUBJECT_PALETTES[subject]) {
    return SUBJECT_PALETTES[subject];
  }
  return { bg: '#f8fafc', text: '#1e293b', border: '#cbd5e1' };
}

/** Returns a short badge label for a grade level */
export function getGradeBadgeStyle(grade: GradeLevel): { bg: string; color: string; label: string } {
  if (grade === 'Grade 9') {
    return { bg: '#fef3c7', color: '#92400e', label: 'Grade 9' };
  }
  return { bg: '#dbeafe', color: '#1e40af', label: 'Grade 10' };
}
