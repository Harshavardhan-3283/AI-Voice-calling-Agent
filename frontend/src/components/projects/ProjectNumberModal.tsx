import React from 'react';
import { Phone, X, AlertCircle, CheckCircle2, Trash2 } from 'lucide-react';
import { ProjectItem } from '../../types';
import { VobizNumberPicker } from './VobizNumberPicker';

interface ProjectNumberModalProps {
  project: ProjectItem | null;
  mandatory?: boolean;
  onClose: () => void;
  onCancelCreate?: (project: ProjectItem) => Promise<void> | void;
  cancelingCreate?: boolean;
  onUpdated: () => Promise<void> | void;
}

export const ProjectNumberModal: React.FC<ProjectNumberModalProps> = ({
  project,
  mandatory = false,
  onClose,
  onCancelCreate,
  cancelingCreate = false,
  onUpdated,
}) => {
  if (!project) return null;

  const hasNumber = Boolean(project.receiving_phone_number?.trim());
  const isLocked = mandatory && !hasNumber;

  return (
    <div className="fixed inset-0 z-50 bg-zinc-950/50 backdrop-blur-[2px] flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-zinc-200 max-w-2xl w-full p-5 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 border border-emerald-200/70 flex items-center justify-center shrink-0">
              <Phone className="w-5 h-5" />
            </div>
            <div>
              {mandatory && (
                <span className="inline-flex items-center text-[10px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 mb-1">
                  Mandatory Step · New Project Number
                </span>
              )}
              <h3 className="text-base font-bold text-[#111113]">
                Project Phone Number — {project.name}
              </h3>
              <p className="text-xs text-[#716a65] mt-0.5">
                Outbound AI calls for this project will display this dedicated Caller ID.
              </p>
            </div>
          </div>
          {!isLocked && (
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 cursor-pointer"
              title="Close"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {isLocked && (
          <div className="rounded-xl bg-amber-50 border border-amber-200 px-3.5 py-2.5 text-xs text-amber-950 flex items-start gap-2">
            <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <span>
              A phone number is required for every new project. Buy a new Vobiz number below or
              switch to <strong>Assign Owned / Manual</strong> to assign an existing number.
            </span>
          </div>
        )}

        {mandatory && hasNumber && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-xs text-emerald-900 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>
              <strong>{project.receiving_phone_number}</strong> is assigned to{' '}
              <strong>{project.name}</strong>. Your new project is ready.
            </span>
          </div>
        )}

        <VobizNumberPicker
          project={project}
          allowUnassign={!mandatory}
          onUpdated={onUpdated}
        />

        {mandatory && (
          <div className="pt-2 border-t border-zinc-200 flex flex-wrap items-center justify-between gap-2">
            {isLocked ? (
              <>
                {onCancelCreate && !project.is_default ? (
                  <button
                    type="button"
                    onClick={() => onCancelCreate(project)}
                    disabled={cancelingCreate}
                    className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 cursor-pointer disabled:opacity-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    {cancelingCreate ? 'Deleting project…' : 'Cancel & Delete Project'}
                  </button>
                ) : (
                  <span />
                )}
                <span className="text-[11px] text-[#716a65]">
                  Buy or assign a number above to finish project setup.
                </span>
              </>
            ) : (
              <>
                <span className="text-[11px] text-emerald-700 font-medium">
                  Phone number configured
                </span>
                <button
                  type="button"
                  onClick={onClose}
                  className="text-xs font-semibold px-4 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-500 cursor-pointer"
                >
                  Done & Open Project
                </button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
