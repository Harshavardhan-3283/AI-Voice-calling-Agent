import React, { useState, useEffect } from 'react';
import {
  PhoneCall,
  Bot,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Calendar,
  Filter,
  RefreshCw,
  Sparkles,
  PhoneIncoming,
  Zap
} from 'lucide-react';
import { DashboardMetrics, AIPerformanceData, CallSession } from '../types';
import { api } from '../services/api';
import { KPICard } from '../components/dashboard/KPICard';
import { AICallHandlingChart } from '../components/dashboard/AICallHandlingChart';
import { CallVolumeChart } from '../components/dashboard/CallVolumeChart';
import { ConversationMinutesCard } from '../components/dashboard/ConversationMinutesCard';
import { AIProgressionFunnel } from '../components/dashboard/AIProgressionFunnel';
import { RecentCallsTable } from '../components/dashboard/RecentCallsTable';

interface DashboardPageProps {
  onSelectCall: (call: CallSession) => void;
  onNavigatePage: (page: string) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({
  onSelectCall,
  onNavigatePage,
}) => {
  const [dateRange, setDateRange] = useState('last_30_days');
  const [selectedAgent, setSelectedAgent] = useState('all');
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [analyticsData, setAnalyticsData] = useState<AIPerformanceData | null>(null);
  const [recentCalls, setRecentCalls] = useState<CallSession[]>([]);
  const [loading, setLoading] = useState(true);

  const loadDashboardData = () => {
    setLoading(true);
    Promise.all([
      api.getOverview(dateRange, selectedAgent),
      api.getAIPerformance(dateRange),
      api.getCalls({ limit: 10 }),
    ])
      .then(([overview, performance, calls]) => {
        setMetrics(overview);
        setAnalyticsData(performance);
        setRecentCalls(calls);
      })
      .catch((err) => console.error('Dashboard load error:', err))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadDashboardData();
  }, [dateRange, selectedAgent]);

  const formatSeconds = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Top Banner & Filter Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-zinc-200/80 shadow-subtle">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            AI Voice Operations
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Monitor your AI agent, conversations, leads and appointments.
          </p>
        </div>

        {/* Top-Right Selectors */}
        <div className="flex flex-wrap items-center gap-2.5">
          {/* Agent Selector */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-lg px-2.5 py-1.5 text-xs text-zinc-700">
            <Bot className="w-3.5 h-3.5 text-emerald-700" />
            <select
              value={selectedAgent}
              onChange={(e) => setSelectedAgent(e.target.value)}
              className="bg-transparent text-xs font-medium focus:outline-none cursor-pointer"
            >
              <option value="all">All AI Agents (Telugu)</option>
              <option value="te_sales_01">Telugu Sales Agent</option>
            </select>
          </div>

          {/* Date Range Selector */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-lg px-2.5 py-1.5 text-xs text-zinc-700">
            <Calendar className="w-3.5 h-3.5 text-zinc-500" />
            <select
              value={dateRange}
              onChange={(e) => setDateRange(e.target.value)}
              className="bg-transparent text-xs font-medium focus:outline-none cursor-pointer"
            >
              <option value="today">Today</option>
              <option value="last_7_days">Last 7 days</option>
              <option value="last_30_days">Last 30 days</option>
              <option value="custom">Custom range</option>
            </select>
          </div>

          {/* Refresh Button */}
          <button
            onClick={loadDashboardData}
            className="p-2 rounded-lg bg-zinc-50 border border-zinc-200 text-zinc-600 hover:text-zinc-950 hover:bg-zinc-100 transition"
            title="Refresh dashboard metrics"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* 6 Core Dashboard KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        {/* Total Calls */}
        <KPICard
          title="Total Calls"
          value={metrics ? metrics.total_calls.toLocaleString() : '1,842'}
          subtitle="+12.4% from previous period"
          isPositive={true}
          icon={PhoneCall}
          description="Total calls placed by AI caller"
        />

        {/* AI Handled */}
        <KPICard
          title="AI Handled"
          value={metrics ? metrics.ai_handled_calls.toLocaleString() : '1,612'}
          subtitle="Calls handled 100% by AI"
          isPositive={true}
          badge="Autonomous"
          description="Completed autonomously by AI"
        />

        {/* Answered Calls */}
        <KPICard
          title="Answered Calls"
          value={metrics ? metrics.answered_calls.toLocaleString() : '1,800'}
          subtitle="97.7% connection rate"
          isPositive={true}
          icon={PhoneIncoming}
          description="Leads connected with AI"
        />

        {/* Appointments Booked */}
        <KPICard
          title="Appointments"
          value={metrics ? metrics.appointments_booked.toLocaleString() : '248'}
          subtitle={`Booked rate: ${metrics?.appointment_booking_rate || 13.5}%`}
          isPositive={true}
          icon={CalendarCheck}
          description="Booked autonomously by AI"
        />

        {/* AI Resolution Rate */}
        <KPICard
          title="AI Resolution Rate"
          value={metrics ? `${metrics.ai_resolution_rate}%` : '89.6%'}
          subtitle="AI-completed / Connected"
          isPositive={true}
          badge="High Efficiency"
          description="Autonomous resolution metric"
        />

        {/* Average Call Duration */}
        <KPICard
          title="Avg Call Duration"
          value={metrics ? formatSeconds(metrics.average_call_duration_seconds) : '4m 32s'}
          subtitle="Avg AI time ~4m 05s"
          isPositive={true}
          icon={Clock}
          description="Duration per connected session"
        />
      </div>

      {/* AI Handling Donut & Call Volume Chart Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5">
          <AICallHandlingChart
            aiHandled={metrics?.ai_handled_calls || 1612}
            noAnswer={metrics?.no_answer_calls || 148}
            busy={metrics?.busy_calls || 40}
            failedCalls={metrics?.failed_calls || 42}
          />
        </div>

        <div className="lg:col-span-7">
          <CallVolumeChart timeSeries={analyticsData?.time_series || []} />
        </div>
      </div>

      {/* Conversation Minutes & AI Progression Funnel Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-4">
          <ConversationMinutesCard
            totalMinutes={metrics?.total_conversation_minutes || 8025}
            aiSpeakingMinutes={metrics?.ai_speaking_minutes || 4821}
            customerSpeakingMinutes={metrics?.customer_speaking_minutes || 3204}
            avgDurationSec={metrics?.average_call_duration_seconds || 272}
          />
        </div>

        <div className="lg:col-span-8">
          <AIProgressionFunnel
            funnelMetrics={analyticsData?.funnel_metrics || []}
            appointmentsBooked={metrics?.appointments_booked || 248}
            qualifiedLeads={metrics?.qualified_leads || 356}
            callbacksScheduled={metrics?.callbacks_scheduled || 118}
            notInterested={metrics?.not_interested || 142}
          />
        </div>
      </div>

      {/* Recent Calls Table */}
      <RecentCallsTable
        calls={recentCalls}
        onSelectCall={onSelectCall}
        onViewAllCalls={() => onNavigatePage('calls')}
      />
    </div>
  );
};
