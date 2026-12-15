import React from 'react';
import { FileText, User, Phone, Mail, MapPin, Globe, Target, Link2, Bot, Zap } from 'lucide-react';
import { FormSubmissionDetails } from '../../types';

interface SubmittedFormDetailsCardProps {
  form?: FormSubmissionDetails | null;
  callSource?: string;
}

/**
 * Replaces AI Summary / Conversation Intelligence for Instant Auto & Manual calls.
 * Shows the enquiry / dialer form fields that triggered the call.
 */
export const SubmittedFormDetailsCard: React.FC<SubmittedFormDetailsCardProps> = ({
  form,
  callSource,
}) => {
  const src = (form?.platform_source || '').toLowerCase();
  const isManualDial =
    src.includes('manual') || src === 'crm lead form' || src.includes('bulk') || src.includes('excel');
  const isAuto = (callSource || form?.call_source || '').toUpperCase() === 'INSTANT_AUTO' && !isManualDial;

  return (
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-5 shadow-xs space-y-4">
      <div className="flex items-center justify-between border-b border-[#ede0d5] pb-3">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-md bg-sky-50 text-sky-700 flex items-center justify-center">
            <FileText className="w-3.5 h-3.5" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-[#111113] tracking-tight">Submitted Form Details</h3>
            <p className="text-[11px] text-[#716a65]">
              {isAuto
                ? 'Enquiry / contact form that triggered this Enquiry Call'
                : isManualDial && !src.includes('bulk') && !src.includes('excel')
                  ? 'Contact entered for this Quick Call'
                  : 'Manual dialer form used to place Instant Manual call'}
            </p>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1 text-[10px] px-2.5 py-0.5 rounded-full font-semibold border ${
            isAuto
              ? 'bg-violet-50 text-violet-800 border-violet-200'
              : 'bg-sky-50 text-sky-800 border-sky-200'
          }`}
        >
          {isAuto ? <Bot className="w-3 h-3" /> : <Zap className="w-3 h-3" />}
          {isAuto
            ? 'Enquiry Call'
            : isManualDial && !src.includes('bulk') && !src.includes('excel')
              ? 'Quick Call'
              : 'Instant Manual'}
        </span>
      </div>

      {!form ? (
        <div className="text-xs text-zinc-500 py-2">No form submission details available for this call.</div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <User className="w-3 h-3" />
                Name
              </div>
              <div className="font-semibold text-[#111113]">{form.customer_name || '—'}</div>
            </div>
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <Phone className="w-3 h-3" />
                Phone
              </div>
              <div className="font-semibold text-[#111113] font-mono">{form.phone || '—'}</div>
            </div>
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <Mail className="w-3 h-3" />
                Email
              </div>
              <div className="font-semibold text-[#111113] truncate" title={form.email || ''}>
                {form.email || '—'}
              </div>
            </div>
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <MapPin className="w-3 h-3" />
                City
              </div>
              <div className="font-semibold text-[#111113]">{form.city || '—'}</div>
            </div>
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <Globe className="w-3 h-3" />
                Form / Platform
              </div>
              <div className="font-semibold text-[#111113] truncate" title={form.form_name || form.platform_source || ''}>
                {form.form_name || form.platform_source || '—'}
              </div>
            </div>
            <div className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
              <div className="text-[11px] text-[#716a65] flex items-center gap-1 mb-1">
                <Target className="w-3 h-3" />
                Target goal
              </div>
              <div className="font-semibold text-[#111113]">{form.target_goal || '—'}</div>
            </div>
          </div>

          <div className="p-3 bg-zinc-50 rounded-lg border border-zinc-200/60 space-y-1">
            <div className="text-[11px] text-[#716a65] font-medium">Enquiry / requirement</div>
            <div className="text-xs text-zinc-800 leading-relaxed">
              {form.requirement || '—'}
            </div>
          </div>

          {(() => {
            const hidden = new Set([
              'lead_name',
              'customer_name',
              'phone',
              'email',
              'city',
              'requirement',
              'inquiry',
              'notes',
              'target_goal',
              'messaging_consent',
              'consent_text',
              'intake_channel',
              'api_key_id',
              'api_key_name',
            ]);
            const extras = Object.entries(form.form_data || {}).filter(
              ([key, value]) => !hidden.has(key) && value !== null && value !== undefined && String(value).trim() !== ''
            );
            if (!extras.length) return null;
            return (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                {extras.map(([key, value]) => (
                  <div key={key} className="p-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50">
                    <div className="text-[11px] text-[#716a65] mb-1 capitalize">{key.replace(/_/g, ' ')}</div>
                    <div className="font-semibold text-[#111113] break-words">{String(value)}</div>
                  </div>
                ))}
              </div>
            );
          })()}

          {form.source_url && (
            <div className="flex items-start gap-2 text-xs text-zinc-600">
              <Link2 className="w-3.5 h-3.5 mt-0.5 shrink-0" />
              <a
                href={form.source_url}
                target="_blank"
                rel="noreferrer"
                className="text-sky-700 hover:underline break-all"
              >
                {form.source_url}
              </a>
            </div>
          )}

          {form.submitted_at && (
            <div className="text-[10px] text-zinc-400 font-mono pt-1 border-t border-zinc-100">
              Submitted:{' '}
              {new Date(form.submitted_at).toLocaleString('en-IN', {
                day: '2-digit',
                month: 'short',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default SubmittedFormDetailsCard;
