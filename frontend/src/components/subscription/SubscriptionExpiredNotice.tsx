import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { AuthUser, getAuthUser, isSubscriptionClient } from '../../services/authContext';

/** Clear calling-only notice when the 30-day subscription window has ended. */
export const SubscriptionExpiredNotice: React.FC<{
  user?: AuthUser | null;
  className?: string;
}> = ({ user, className = '' }) => {
  const authUser = user === undefined ? getAuthUser() : user;
  if (!isSubscriptionClient(authUser) || !authUser?.subscription_expired) {
    return null;
  }

  const expiresAt = authUser.subscription_expires_at
    ? new Date(authUser.subscription_expires_at).toLocaleString()
    : null;

  return (
    <div
      role="alert"
      className={`flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900 ${className}`.trim()}
    >
      <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
      <div className="space-y-1 min-w-0">
        <p className="font-semibold text-sm text-rose-950">Subscription expired — AI calling paused</p>
        <p className="text-rose-800 leading-relaxed">
          Your 30-day calling period has ended
          {expiresAt ? ` (expired ${expiresAt})` : ''}. Inbound and outbound AI calls are blocked until
          the subscription is renewed. CRM access, call history, recordings, appointments, reports, and
          billing records remain available.
        </p>
      </div>
    </div>
  );
};

export default SubscriptionExpiredNotice;
