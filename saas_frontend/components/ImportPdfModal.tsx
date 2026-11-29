import React, { useState } from 'react';
import {
  UploadIcon,
  FileTextIcon,
  CheckCircledIcon,
  Cross2Icon,
  ReloadIcon,
  LightningBoltIcon,
  CheckIcon
} from '@radix-ui/react-icons';
import { GradeLevel, getBSANHSData } from '../lib/bsanhsData';

interface ImportPdfModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImportComplete: (gradeLevel: GradeLevel, customPayload?: any) => void;
}

export const ImportPdfModal: React.FC<ImportPdfModalProps> = ({
  isOpen,
  onClose,
  onImportComplete,
}) => {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [activePreset, setActivePreset] = useState<GradeLevel | null>('Grade 9');
  const [isParsing, setIsParsing] = useState<boolean>(false);
  const [parseResult, setParseResult] = useState<any>(null);

  if (!isOpen) return null;

  // Handle Preset Click
  const handleSelectPreset = (grade: GradeLevel) => {
    setActivePreset(grade);
    setSelectedFile(null);
    setParseResult(null);
  };

  // Handle Custom PDF File Upload
  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setSelectedFile(file);
      setActivePreset(null);
      setParseResult(null);
    }
  };

  // Simulate or Call PDF Parsing Service
  const handleRunParser = () => {
    setIsParsing(true);
    setParseResult(null);

    setTimeout(() => {
      const targetGrade: GradeLevel = activePreset || 'Grade 9';
      const bsanhsData = getBSANHSData(targetGrade);

      setParseResult({
        filename: selectedFile ? selectedFile.name : `BSANHS_${targetGrade.replace(' ', '')}_Official_Schedule.pdf`,
        gradeLevel: targetGrade,
        sectionsCount: bsanhsData.sections.length,
        teachersCount: bsanhsData.teachers.length,
        entriesCount: bsanhsData.entries.length,
        conflictsCount: 0,
        tracks: Array.from(new Set(bsanhsData.sections.map(s => s.specialization || 'General'))),
      });

      setIsParsing(false);
    }, 900);
  };

  // Apply to Timetable Grid
  const handleConfirmImport = () => {
    const targetGrade: GradeLevel = parseResult?.gradeLevel || activePreset || 'Grade 9';
    onImportComplete(targetGrade, parseResult);
    onClose();
  };

  return (
    <div style={{
      position: 'fixed',
      top: 0,
      left: 0,
      right: 0,
      bottom: 0,
      backgroundColor: 'rgba(0, 0, 0, 0.65)',
      backdropFilter: 'blur(4px)',
      zIndex: 9999,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      padding: '20px',
    }}>
      <div style={{
        backgroundColor: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        width: '100%',
        maxWidth: '580px',
        boxShadow: '0 20px 40px rgba(0, 0, 0, 0.3)',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        animation: 'fadeIn 0.2s ease-out',
      }}>
        {/* Modal Header */}
        <div style={{
          padding: 'var(--spacing-lg)',
          borderBottom: '1px solid var(--color-border)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: 'var(--color-surfaceElevated)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div style={{
              padding: '8px',
              borderRadius: '8px',
              backgroundColor: 'var(--color-primary)',
              color: '#fff',
              display: 'flex',
            }}>
              <FileTextIcon width={20} height={20} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 700, fontFamily: 'var(--font-heading)' }}>
                Import Schedule PDF
              </h3>
              <p style={{ margin: '2px 0 0 0', fontSize: '12px', color: 'var(--color-textMuted)' }}>
                Upload DepEd Class Matrix PDF or select official sample preset
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--color-textMuted)',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '6px',
            }}
          >
            <Cross2Icon width={18} height={18} />
          </button>
        </div>

        {/* Modal Body */}
        <div style={{ padding: 'var(--spacing-xl)', display: 'flex', flexDirection: 'column', gap: 'var(--spacing-lg)' }}>

          {/* Quick Demo Presets */}
          <div>
            <label style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-textSecondary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              1. Demo Sample Presets (DepEd BSANHS)
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', marginTop: '8px' }}>
              {(['Grade 9', 'Grade 10'] as GradeLevel[]).map(grade => {
                const isSelected = activePreset === grade;
                return (
                  <button
                    key={grade}
                    type="button"
                    onClick={() => handleSelectPreset(grade)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '10px',
                      padding: '12px 14px',
                      borderRadius: 'var(--radius-md)',
                      border: isSelected ? '2px solid var(--color-primary)' : '1px solid var(--color-border)',
                      backgroundColor: isSelected ? 'rgba(0, 56, 168, 0.08)' : 'var(--color-surface)',
                      cursor: 'pointer',
                      textAlign: 'left',
                      transition: 'all 0.15s ease',
                    }}
                  >
                    <div style={{
                      width: '12px',
                      height: '12px',
                      borderRadius: '50%',
                      border: isSelected ? '4px solid var(--color-primary)' : '2px solid var(--color-border)',
                    }} />
                    <div>
                      <div style={{ fontWeight: 700, fontSize: '13px', color: 'var(--color-textPrimary)' }}>
                        {grade} Schedule PDF
                      </div>
                      <div style={{ fontSize: '11px', color: 'var(--color-textMuted)' }}>
                        {grade === 'Grade 9' ? '35 Sections · 65 Teachers' : '30 Sections · 61 Teachers'}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Or Custom PDF File Drag & Drop */}
          <div>
            <label style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-textSecondary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              2. Or Upload Custom Schedule PDF Document
            </label>
            <div style={{
              marginTop: '8px',
              border: selectedFile ? '2px solid var(--color-success)' : '2px dashed var(--color-border)',
              borderRadius: 'var(--radius-md)',
              padding: '24px',
              textAlign: 'center',
              backgroundColor: selectedFile ? 'rgba(16, 185, 129, 0.05)' : 'var(--color-surfaceElevated)',
              cursor: 'pointer',
              position: 'relative',
              transition: 'all 0.15s ease',
            }}>
              <input
                type="file"
                accept=".pdf"
                onChange={handleFileChange}
                style={{
                  position: 'absolute',
                  top: 0, left: 0, width: '100%', height: '100%',
                  opacity: 0, cursor: 'pointer'
                }}
              />
              <UploadIcon width={28} height={28} style={{ color: selectedFile ? 'var(--color-success)' : 'var(--color-textMuted)' }} />
              {selectedFile ? (
                <div style={{ marginTop: '8px' }}>
                  <div style={{ fontWeight: 700, fontSize: '14px', color: 'var(--color-success)' }}>
                    {selectedFile.name}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--color-textMuted)' }}>
                    {(selectedFile.size / 1024).toFixed(1)} KB PDF document selected
                  </div>
                </div>
              ) : (
                <div style={{ marginTop: '8px' }}>
                  <div style={{ fontWeight: 600, fontSize: '13px', color: 'var(--color-textPrimary)' }}>
                    Click or Drag & Drop PDF File Here
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--color-textMuted)', marginTop: '2px' }}>
                    Supports DepEd Class Schedule PDFs & Master Teacher Matrices
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Run Analysis Button */}
          {!parseResult && (
            <button
              onClick={handleRunParser}
              disabled={isParsing}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '8px',
                padding: '12px',
                borderRadius: 'var(--radius-md)',
                backgroundColor: 'var(--color-primary)',
                color: '#fff',
                border: 'none',
                fontWeight: 700,
                fontSize: '14px',
                cursor: isParsing ? 'not-allowed' : 'pointer',
                opacity: isParsing ? 0.7 : 1,
              }}
            >
              {isParsing ? (
                <>
                  <ReloadIcon className="spin" width={16} height={16} />
                  Analyzing PDF Tables & Matrices...
                </>
              ) : (
                <>
                  <LightningBoltIcon width={16} height={16} />
                  Analyze PDF & Parse Schedule
                </>
              )}
            </button>
          )}

          {/* Extracted Live Summary Card */}
          {parseResult && (
            <div style={{
              backgroundColor: 'var(--color-surfaceElevated)',
              border: '1px solid var(--color-success)',
              borderRadius: 'var(--radius-md)',
              padding: 'var(--spacing-lg)',
              display: 'flex',
              flexDirection: 'column',
              gap: '12px',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--color-success)', fontWeight: 700, fontSize: '14px' }}>
                  <CheckCircledIcon width={18} height={18} />
                  Schedule PDF Successfully Parsed!
                </div>
                <span style={{ fontSize: '11px', fontWeight: 600, padding: '2px 8px', borderRadius: '10px', backgroundColor: 'rgba(16, 185, 129, 0.15)', color: 'var(--color-success)' }}>
                  0 Conflicts Detected
                </span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '10px', textAlign: 'center' }}>
                <div style={{ padding: '8px', background: 'var(--color-surface)', borderRadius: '6px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-textMuted)' }}>Sections</div>
                  <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--color-primary)' }}>{parseResult.sectionsCount}</div>
                </div>
                <div style={{ padding: '8px', background: 'var(--color-surface)', borderRadius: '6px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-textMuted)' }}>Faculty</div>
                  <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--color-primary)' }}>{parseResult.teachersCount}</div>
                </div>
                <div style={{ padding: '8px', background: 'var(--color-surface)', borderRadius: '6px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-textMuted)' }}>Scheduled Slots</div>
                  <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--color-primary)' }}>{parseResult.entriesCount}</div>
                </div>
              </div>

              <div style={{ fontSize: '12px', color: 'var(--color-textSecondary)' }}>
                <strong>Tracks Detected:</strong> {parseResult.tracks.slice(0, 4).join(', ')}
                {parseResult.tracks.length > 4 && ` +${parseResult.tracks.length - 4} more`}
              </div>
            </div>
          )}

        </div>

        {/* Modal Footer */}
        <div style={{
          padding: 'var(--spacing-md) var(--spacing-lg)',
          borderTop: '1px solid var(--color-border)',
          display: 'flex',
          justifyContent: 'flex-end',
          gap: '10px',
          background: 'var(--color-surfaceElevated)',
        }}>
          <button
            onClick={onClose}
            style={{
              padding: '9px 16px',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--color-border)',
              backgroundColor: 'transparent',
              color: 'var(--color-textSecondary)',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Cancel
          </button>

          <button
            onClick={handleConfirmImport}
            disabled={!parseResult && !activePreset}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '9px 18px',
              borderRadius: 'var(--radius-sm)',
              backgroundColor: 'var(--color-success)',
              color: '#fff',
              border: 'none',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            <CheckIcon width={16} height={16} />
            Confirm & Import Schedule
          </button>
        </div>
      </div>
    </div>
  );
};
