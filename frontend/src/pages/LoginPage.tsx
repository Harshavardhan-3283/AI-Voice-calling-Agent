import React, { useState, useEffect } from 'react';
import { Lock, Mail, Building, User, Sparkles, Check, Eye, EyeOff } from 'lucide-react';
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
    price: '₹1,999 / month',
    subtitle: '250 AI calling minutes • No per-minute billing • Standard support',
  },
  growth: {
    name: 'Growth Plan',
    price: '₹7,999 / month',
    subtitle: '1,000 AI calling minutes • No per-minute billing • WhatsApp follow-ups',
  },
  business: {
    name: 'Business Plan',
    price: '₹19,999 / month',
    subtitle: '2,500 AI calling minutes • No per-minute billing • Unlimited projects',
  },
  // Backward compatibility aliases
  basic: {
    name: 'Starter Plan',
    price: '₹1,999 / month',
    subtitle: '250 AI calling minutes • No per-minute billing • Standard support',
  },
  pro: {
    name: 'Growth Plan',
    price: '₹7,999 / month',
    subtitle: '1,000 AI calling minutes • No per-minute billing • WhatsApp follow-ups',
  },
  'pay-as-you-go': {
    name: 'Pay as You Go',
    price: 'Per minute',
    subtitle: 'Admin-created accounts only • Billed per minute • Paid / Pending / Overdue',
  },
};

export const LoginPage: React.FC<LoginPageProps> = ({ onLoggedIn }) => {
  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [selectedPlan, setSelectedPlan] = useState<string | null>(null);
  const [customPrice, setCustomPrice] = useState<string | null>(null);

  // Form states
  const [name, setName] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showSignupPassword, setShowSignupPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const searchParams = new URLSearchParams(window.location.search);
      const urlPlan = searchParams.get('plan') || searchParams.get('plan_id');
      const urlPrice = searchParams.get('price');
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

      // Price always comes from PLAN_MAP — never trust URL/localStorage amounts
      const planKey = (urlPlan || localStorage.getItem('selected_subscription_plan') || '').toLowerCase().trim();
      const catalog = PLAN_MAP[planKey] || PLAN_MAP.growth;
      if (planKey) {
        setCustomPrice(catalog.price);
        localStorage.setItem('selected_subscription_price', catalog.price);
      }
      // Ignore spoofed urlPrice — catalog is authoritative
      void urlPrice;

      // Plans / explicit signup → create account. Landing "Sign in" → login only (no create-account path).
      if (urlMode === 'login') {
        setMode('login');
      } else if (urlMode === 'signup' || isSignupPath || Boolean(urlPlan)) {
        setMode('signup');
      } else {
        setMode('login');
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
      const planKey = (selectedPlan || 'growth').toLowerCase();
      const catalogPrice = PLAN_MAP[planKey]?.price || PLAN_MAP.growth.price;
      const res = await api.signup({
        name: name.trim(),
        email: email.trim(),
        password,
        business_name: businessName.trim() || undefined,
        plan: planKey,
        price: catalogPrice,
      });
      persistSession(res);
      onLoggedIn(false);
    } catch (err: any) {
      setError(err?.message || 'Signup failed. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const basePlan = selectedPlan ? PLAN_MAP[selectedPlan] || PLAN_MAP.growth : null;
  const planInfo = basePlan
    ? {
        ...basePlan,
        price: basePlan.price,
      }
    : null;

  return (
    <div className="min-h-screen bg-zinc-100 flex items-center justify-center p-4">
      <div className="w-full max-w-sm bg-white rounded-xl border border-zinc-200 shadow-sm p-5 sm:p-6 space-y-4">
        
        {/* Top bar back to landing website */}
        <div className="flex items-center justify-between">
          <a
            href={(import.meta.env.VITE_LANDING_URL as string | undefined) || 'http://localhost:5000'}
            className="text-[11px] text-zinc-500 hover:text-zinc-900 transition font-medium"
          >
            ← Back to website
          </a>
        </div>

        {/* Selected Plan Banner — signup / pricing CTA only */}
        {mode === 'signup' && planInfo && (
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
          <h1 className="text-lg font-bold text-zinc-900 tracking-tight">
            {mode === 'login' ? 'Client Portal Sign In' : 'Create Your Account'}
          </h1>
          <p className="text-[11px] text-zinc-500 leading-relaxed">
            {mode === 'login'
              ? 'Sign in with your registered email and password.'
              : 'Create your account to continue with the selected plan.'}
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
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Your account password"
                  className="w-full pl-10 pr-10 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition rounded-md cursor-pointer"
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
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition cursor-pointer"
            >
              {loading ? 'Signing in…' : 'Sign In'}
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
                  type={showSignupPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Create a strong password"
                  className="w-full pl-10 pr-10 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                />
                <button
                  type="button"
                  onClick={() => setShowSignupPassword(!showSignupPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition rounded-md cursor-pointer"
                  title={showSignupPassword ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  {showSignupPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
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

        {/* Signup-only footer — login from landing has no "Create an account" */}
        {mode === 'signup' && (
          <div className="pt-2 border-t border-zinc-100 text-center text-xs text-zinc-500">
            <p>
              Already have an account?{' '}
              <button
                type="button"
                onClick={() => { setMode('login'); setError(null); }}
                className="font-semibold text-zinc-900 underline hover:text-black cursor-pointer"
              >
                Sign in here
              </button>
            </p>
          </div>
        )}
      </div>
    </div>
  );
};
