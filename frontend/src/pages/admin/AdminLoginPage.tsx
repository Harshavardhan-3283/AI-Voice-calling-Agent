import React, { useState } from 'react';
import { ShieldCheck, AlertCircle, Bot, Eye, EyeOff } from 'lucide-react';
import { api } from '../../services/api';
import { clearAdminSession, persistAdminSession } from '../../services/adminAuth';

interface AdminLoginPageProps {
  onLoggedIn: () => void;
}

export const AdminLoginPage: React.FC<AdminLoginPageProps> = ({ onLoggedIn }) => {
  const [email, setEmail] = useState('kondasaniharshavardhan@gmail.com');
  const [password, setPassword] = useState('Harsha@3283');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.adminLogin(email.trim(), password);
      if (!res?.access_token) {
        throw new Error('Login succeeded but no access token was returned');
      }
      persistAdminSession(res.access_token, res.admin);
      // Confirm token is accepted before entering the app
      await api.adminMe();
      onLoggedIn();
    } catch (err: any) {
      clearAdminSession();
      setError(err?.message || 'Admin login failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-zinc-950 flex items-center justify-center p-6">
      <div className="w-full max-w-md bg-zinc-900 border border-zinc-800 rounded-2xl p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-zinc-800 flex items-center justify-center">
            <Bot className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white tracking-tight">Company Admin</h1>
            <p className="text-[11px] text-zinc-500">Agent Voice CRM</p>
          </div>
        </div>

        <div className="flex items-center gap-2 mb-4 text-[11px] text-emerald-400/90">
          <ShieldCheck className="w-3.5 h-3.5" />
          Admin authentication required · use http://localhost:3001
        </div>

        {error && (
          <div className="mb-4 px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center gap-2">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          <label className="block text-xs text-zinc-400">
            Admin email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="mt-1 w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
          </label>
          <div className="block text-xs text-zinc-400">
            <span className="block mb-1">Password</span>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full pl-3 pr-10 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-200 transition rounded-md cursor-pointer"
                title={showPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full mt-2 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold disabled:opacity-50"
          >
            {loading ? 'Signing in…' : 'Sign in to Admin Portal'}
          </button>
        </form>

        <p className="mt-4 text-[10px] text-zinc-600 leading-relaxed">
          Sign in with your company admin email. Credentials are managed server-side via admin bootstrap.
        </p>
      </div>
    </div>
  );
};
