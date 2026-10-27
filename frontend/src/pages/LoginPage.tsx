import React, { useState, useEffect } from 'react';
import { Lock, Mail, Building, User, Sparkles, Check } from 'lucide-react';
import { api } from '../services/api';
import { persistSession } from '../services/authContext';

interface LoginPageProps {
  onLoggedIn: (mustChangePassword: boolean) => void;
}

interface PlanMeta {
  name: string;
  price: string;
  subtitle: string;
}

const PLAN_MAP: Record<string, PlanMeta> = {
  starter: {
    name: 'Starter Plan',
    price: '₹3,999 / month',
    subtitle: '500 AI calling minutes • Up to 2 projects • Standard support',
  },
  growth: {
    name: 'Growth Plan',
    price: '₹11,999 / month',
    subtitle: '1,500 AI calling minutes • WhatsApp follow-ups • Up to 10 user accounts',
  },
  business: {
    name: 'Business Plan',
    price: '₹19,999 / month',
    subtitle: '2,500 AI calling minutes • Unlimited projects • Form API keys & website integration',
  },
  // Backward compatibility aliases
  basic: {
    name: 'Starter Plan',
    price: '₹3,999 / month',
    subtitle: '500 AI calling minutes • Up to 2 projects • Standard support',
  },
  pro: {
    name: 'Growth Plan',
    price: '₹11,999 / month',
    subtitle: '1,500 AI calling minutes • WhatsApp follow-ups • Up to 10 user accounts',
  },
  'pay-as-you-go': {
    name: 'Pay as You Go',
    price: '₹3 / minute',
    subtitle: 'Pay per minute • No monthly subscription fee',
  },
};

export const LoginPage: React.FC<LoginPageProps> = ({ onLoggedIn }) => {
  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [selectedPlan, setSelectedPlan] = useState<string | null>(null);

  // Form states
  const [name, setName] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const searchParams = new URLSearchParams(window.location.search);
      const urlPlan = searchParams.get('plan') || searchParams.get('plan_id');
      const urlMode = searchParams.get('mode');
      const isSignupPath = window.location.pathname.includes('/signup') || window.location.hash.includes('signup');

      if (urlPlan) {
        const cleanPlan = urlPlan.toLowerCase().trim();
        setSelectedPlan(cleanPlan);
        localStorage.setItem('selected_subscription_plan', cleanPlan);
      } else {
        const storedPlan = localStorage.getItem('selected_subscription_plan');
        if (storedPlan) setSelectedPlan(storedPlan);
      }

      if (urlMode === 'signup' || isSignupPath) {
        setMode('signup');
      }
    } catch {
      /* ignore */
    }
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(email.trim(), password);
      persistSession(res);
      onLoggedIn(Boolean(res.must_change_password));
    } catch (err: any) {
      setError(err?.message || 'Login failed. Check your email and password.');
    } finally {
      setLoading(false);
    }
  };

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.signup({
        name: name.trim(),
        email: email.trim(),
        password,
        business_name: businessName.trim() || undefined,
        plan: selectedPlan || 'basic',
      });
      persistSession(res);
      onLoggedIn(false);
    } catch (err: any) {
      setError(err?.message || 'Signup failed. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const planInfo = selectedPlan ? PLAN_MAP[selectedPlan] || PLAN_MAP['basic'] : null;

  return (
    <div className="min-h-screen bg-zinc-100 flex items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-md bg-white rounded-2xl border border-zinc-200 shadow-sm p-6 sm:p-8 space-y-6">
        
        {/* Selected Plan Banner (if arriving from pricing or subscribe CTA) */}
        {planInfo && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200/80 p-3.5 flex items-start gap-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-600 text-white flex items-center justify-center shrink-0 mt-0.5">
              <Sparkles className="w-4 h-4" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-extrabold uppercase tracking-wider text-emerald-800">
                  {planInfo.name} Selected
                </span>
                <span className="text-xs font-bold text-emerald-950">
                  {planInfo.price}
                </span>
              </div>
              <p className="text-[11px] text-emerald-700 mt-0.5 leading-snug">
                {planInfo.subtitle}
              </p>
            </div>
          </div>
        )}

        {/* Header Title */}
        <div className="space-y-1 text-center">
          <h1 className="text-xl font-bold text-zinc-900">
            {mode === 'login' ? 'Client Portal Sign In' : 'Create Your Account'}
          </h1>
          <p className="text-xs text-zinc-500">
            {mode === 'login'
              ? 'Enter your registered credentials to access your voice calling workspace.'
              : 'Get started in seconds with autonomous AI voice calling.'}
          </p>
        </div>

        {/* Error Notification */}
        {error && (
          <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-xl px-3 py-2.5 leading-relaxed">
            {error}
          </div>
        )}

        {/* FORM */}
        {mode === 'login' ? (
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Email</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="login@yourcompany.com"
                  className="w-full pl-10 pr-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Your account password"
                  className="w-full pl-10 pr-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-xl transition cursor-pointer shadow-xs"
            >
              {loading ? 'Signing in…' : planInfo ? `Sign In & Continue with ${planInfo.name}` : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleSignup} className="space-y-3.5">
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Your Full Name</label>
              <div className="relative">
                <User className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. John Doe"
                  className="w-full pl-10 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Business Name</label>
              <div className="relative">
                <Building className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={businessName}
                  onChange={(e) => setBusinessName(e.target.value)}
                  placeholder="e.g. Acme Properties"
                  className="w-full pl-10 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Work Email</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  className="w-full pl-10 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Password (min 8 characters)</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Create a strong password"
                  className="w-full pl-10 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 mt-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-sm font-semibold rounded-xl transition cursor-pointer shadow-xs"
            >
              {loading ? 'Creating account…' : planInfo ? `Activate ${planInfo.name} & Get Started` : 'Create Account & Get Started'}
            </button>
          </form>
        )}

        {/* Footer switcher */}
        <div className="pt-2 border-t border-zinc-100 text-center text-xs text-zinc-500">
          {mode === 'login' ? (
            <p>
              New to AI Calling?{' '}
              <button
                type="button"
                onClick={() => { setMode('signup'); setError(null); }}
                className="font-bold text-zinc-900 underline hover:text-black cursor-pointer"
              >
                Create an account
              </button>
            </p>
          ) : (
            <p>
              Already have an account?{' '}
              <button
                type="button"
                onClick={() => { setMode('login'); setError(null); }}
                className="font-bold text-zinc-900 underline hover:text-black cursor-pointer"
              >
                Sign in here
              </button>
            </p>
          )}
        </div>
      </div>
    </div>
  );
};
