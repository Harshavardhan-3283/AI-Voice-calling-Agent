import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Bot,
  Building2,
  Check,
  CheckCircle2,
  Clock,
  GraduationCap,
  HelpCircle,
  Loader2,
  MessageSquare,
  Package,
  PhoneCall,
  Plus,
  Save,
  Send,
  Sparkles,
  Target,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { api } from '../services/api';
import {
  PROJECTS_LIST_CHANGED_EVENT,
  getSelectedProjectId,
  setSelectedProjectId,
} from '../services/clientContext';
import { getAuthUser } from '../services/authContext';
import {
  allowedTrainingSteps,
  firstAllowedTrainingTab,
} from '../services/platformAccess';
import type {
  ProjectItem,
  TrainingRoomCompany,
} from '../types';

interface OfferingItem {
  id: string;
  name: string;
  description: string;
  price: string;
  features: string[];
}

interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

interface Step1State {
  business_name: string;
  industry: string;
  description: string;
  address_locations: string;
  working_hours: {
    days: string;
    start_time: string;
    end_time: string;
    timezone: string;
  };
  offerings_type: 'Products' | 'Services' | 'Both';
  offerings: OfferingItem[];
  benefits: string;
  terms_conditions: string;
  faqs: FaqItem[];
  links: {
    website: string;
    brochure: string;
    service_links: string;
  };
}

interface Step2State {
  agent_name: string;
  agent_role: string;
  welcome_message: string;
  primary_objective: string;
  questions_to_ask: string[];
  collected_fields: string[];
  rules: string;
  never_say_or_do: string;
  unknown_response: string;
  objection_handling: string;
}

interface ConversationStage {
  id: string;
  name: string;
  instruction: string;
}

interface Step3State {
  opening_instructions: string;
  stages: ConversationStage[];
  appointment_booking_enabled: boolean;
  callback_scheduling_enabled: boolean;
  closing_instructions: string;
  selected_scenario: string;
}

const DEFAULT_COLLECT_FIELDS = [
  'Full Name',
  'Phone Number',
  'Email Address',
  'Budget Range',
  'Preferred Location',
  'Timeline to Purchase',
  'Specific Requirement / Unit Type',
];

const INDUSTRIES = [
  'Real Estate & Property Development',
  'Construction & Architecture',
  'Financial Services & Loans',
  'Healthcare & Clinics',
  'Automotive Sales & Service',
  'Education & Training',
  'Hospitality & Travel',
  'Legal & Consulting',
  'E-commerce & Retail',
  'Other Services',
];

const PRIMARY_OBJECTIVES = [
  'Qualify lead and book on-site site visit / appointment',
  'Collect customer requirements and schedule consultation callback',
  'Answer product / service queries and share brochure via WhatsApp',
  'Follow up with existing lead on proposal or pricing',
  'Event / webinar invitation and confirmation',
  'General customer inquiry screening & routing',
];

const TEST_SCENARIOS = [
  {
    id: 'first_time_buyer',
    title: 'First-time Home Buyer / Inquirer',
    desc: 'Customer asking basic pricing, location, amenities, and hesitating on budget.',
    initialUserMsg: 'Hi, I saw your advertisement and wanted to know more details and prices.',
  },
  {
    id: 'schedule_visit',
    title: 'Serious Customer Ready to Visit',
    desc: 'Customer specifically asking when they can visit the site or book a demo.',
    initialUserMsg: 'Hello, I would like to visit your office / project location this coming Saturday. Are slots available?',
  },
  {
    id: 'price_negotiation',
    title: 'Price Objection / Discount Query',
    desc: 'Customer feels the starting price is high and asks for discounts or offers.',
    initialUserMsg: 'Your starting price looks a bit on the higher side. Do you have any festive offers or discounts available right now?',
  },
  {
    id: 'unclear_question',
    title: 'Out of Scope / Unknown Question',
    desc: 'Customer asking about something not in business knowledge to test unknown-handling.',
    initialUserMsg: 'Do you provide direct bank financing with 0% interest from private lenders?',
  },
];

export const TrainingRoomPage: React.FC = () => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selectedProjectId, setSelectedProjectIdState] = useState<string | null>(null);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const authUser = getAuthUser();
  const allowedSteps = useMemo(() => allowedTrainingSteps(authUser), [authUser]);
  const defaultTab = useMemo(() => firstAllowedTrainingTab(authUser), [authUser]);
  const [activeStep, setActiveStep] = useState<1 | 2 | 3>(() => {
    if (defaultTab === 'leads') return 2;
    if (defaultTab === 'concept') return 3;
    return 1;
  });

  // Step 1 State
  const [step1, setStep1] = useState<Step1State>({
    business_name: '',
    industry: INDUSTRIES[0],
    description: '',
    address_locations: '',
    working_hours: {
      days: 'Monday - Saturday',
      start_time: '09:30 AM',
      end_time: '07:00 PM',
      timezone: 'IST (UTC+5:30)',
    },
    offerings_type: 'Both',
    offerings: [
      {
        id: '1',
        name: '',
        description: '',
        price: '',
        features: [''],
      },
    ],
    benefits: '',
    terms_conditions: '',
    faqs: [
      {
        id: '1',
        question: '',
        answer: '',
      },
    ],
    links: {
      website: '',
      brochure: '',
      service_links: '',
    },
  });

  // Step 2 State
  const [step2, setStep2] = useState<Step2State>({
    agent_name: 'Tara',
    agent_role: 'Senior Sales & Customer Engagement Specialist',
    welcome_message: 'Hello! This is Tara from [Business Name]. I am calling regarding your recent inquiry. How can I help you today?',
    primary_objective: PRIMARY_OBJECTIVES[0],
    questions_to_ask: [
      'What specific configuration or service are you currently looking for?',
      'What is your expected timeline to make a decision or schedule a visit?',
      'Do you have a specific budget range in mind?',
    ],
    collected_fields: ['Full Name', 'Phone Number', 'Budget Range', 'Timeline to Purchase'],
    rules: 'Always be polite, confident, concise, and helpful.\nNever speak over the customer.\nIf the customer sounds busy, offer to call back at a convenient time.',
    never_say_or_do: 'Never fabricate unconfirmed prices or discounts.\nNever make false legal promises or guarantees.\nNever argue or be pushy with the caller.',
    unknown_response: 'I will make a quick note of this specific detail and ensure our senior specialist shares the exact verified information during our follow-up.',
    objection_handling: 'Acknowledge the customer concerns politely. Reiterate key benefits and value proposition, then smoothly propose a zero-obligation consultation or site visit.',
  });

  // Step 3 State
  const [step3, setStep3] = useState<Step3State>({
    opening_instructions: 'Greet warmly, identify yourself and the company immediately, state purpose of the call in under 15 seconds.',
    stages: [
      { id: '1', name: 'Stage 1: Greeting & Intent Verification', instruction: 'Confirm customer identity and interest in the inquiry.' },
      { id: '2', name: 'Stage 2: Discovery & Qualification', instruction: 'Ask key qualification questions regarding requirements and preferences.' },
      { id: '3', name: 'Stage 3: Offering Presentation & Benefit Pitch', instruction: 'Highlight tailored offerings based on customer answers.' },
      { id: '4', name: 'Stage 4: Call to Action (Visit/Booking)', instruction: 'Secure commitment for an on-site visit or scheduled callback.' },
    ],
    appointment_booking_enabled: true,
    callback_scheduling_enabled: true,
    closing_instructions: 'Summarize next steps clearly, confirm date/time if booked, express gratitude and conclude professionally.',
    selected_scenario: TEST_SCENARIOS[0].id,
  });

  // Simulator State
  const [simMessages, setSimMessages] = useState<{ sender: 'ai' | 'user'; text: string; time: string }[]>([]);
  const [userInput, setUserInput] = useState('');
  const [simRunning, setSimRunning] = useState(false);

  // Load projects list
  const loadProjects = useCallback(async () => {
    try {
      setLoadingProjects(true);
      const items: ProjectItem[] = await api.getProjects(false);
      setProjects(items || []);

      if (items && items.length > 0) {
        const storedId = getSelectedProjectId();
        const found = items.find((p) => p.id === storedId);
        const activeId = found ? found.id : items[0].id;
        setSelectedProjectIdState(activeId);
        setSelectedProjectId(activeId);
      }
    } catch (err: any) {
      console.error('Failed to load projects in TrainingRoom:', err);
      setStatusMessage({ type: 'error', text: 'Failed to load projects list.' });
    } finally {
      setLoadingProjects(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
    const handler = () => loadProjects();
    window.addEventListener(PROJECTS_LIST_CHANGED_EVENT, handler);
    return () => window.removeEventListener(PROJECTS_LIST_CHANGED_EVENT, handler);
  }, [loadProjects]);

  // Load training data from /agent/training
  const loadTrainingData = useCallback(async () => {
    try {
      setLoadingDetails(true);
      setStatusMessage(null);

      const res: TrainingRoomCompany = await api.getMyTrainingConcept();
      if (res) {
        const prof = res.project;
        const rawData = (prof?.training_data as Record<string, any>) || {};

        if (rawData.step1) {
          setStep1((prev) => ({ ...prev, ...rawData.step1 }));
        } else if (prof) {
          setStep1((prev) => ({
            ...prev,
            business_name: prof.name || res.business_name || prev.business_name,
            address_locations: prof.location || prev.address_locations,
            description: prof.description || prev.description,
          }));
        }

        if (rawData.step2) {
          setStep2((prev) => ({ ...prev, ...rawData.step2 }));
        } else if (res.agent_name) {
          setStep2((prev) => ({ ...prev, agent_name: res.agent_name || prev.agent_name }));
        }

        if (rawData.step3) {
          setStep3((prev) => ({ ...prev, ...rawData.step3 }));
        }
      }
    } catch (err: any) {
      console.error('Failed to load training data:', err);
    } finally {
      setLoadingDetails(false);
    }
  }, []);

  useEffect(() => {
    if (selectedProjectId) {
      loadTrainingData();
    }
  }, [selectedProjectId, loadTrainingData]);

  // Reset simulator when scenario changes
  useEffect(() => {
    const scenario = TEST_SCENARIOS.find((s) => s.id === step3.selected_scenario) || TEST_SCENARIOS[0];
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    setSimMessages([
      {
        sender: 'ai',
        text: step2.welcome_message.replace('[Business Name]', step1.business_name || 'our company'),
        time: now,
      },
      {
        sender: 'user',
        text: scenario.initialUserMsg,
        time: now,
      },
    ]);
  }, [step3.selected_scenario, step2.welcome_message, step1.business_name]);

  // Synthesize concept text from steps 1, 2, and 3
  const buildConceptText = useCallback((): string => {
    const offeringsSummary = step1.offerings
      .filter((o) => o.name.trim())
      .map(
        (o, i) =>
          `Offering ${i + 1}: ${o.name}\n- Description: ${o.description}\n- Price: ${o.price}\n- Features: ${o.features.filter(Boolean).join(', ')}`
      )
      .join('\n\n');

    const faqsSummary = step1.faqs
      .filter((f) => f.question.trim())
      .map((f, i) => `Q${i + 1}: ${f.question}\nA: ${f.answer}`)
      .join('\n\n');

    const stagesSummary = step3.stages
      .map((s, i) => `Stage ${i + 1} (${s.name}): ${s.instruction}`)
      .join('\n');

    return `### BUSINESS KNOWLEDGE & IDENTITY
Business Name: ${step1.business_name}
Industry: ${step1.industry}
About: ${step1.description}
Address / Locations: ${step1.address_locations}
Working Hours: ${step1.working_hours.days}, ${step1.working_hours.start_time} - ${step1.working_hours.end_time} (${step1.working_hours.timezone})
Offerings Type: ${step1.offerings_type}

KEY OFFERINGS & PRICING:
${offeringsSummary || 'Standard portfolio as described.'}

BENEFITS TO CUSTOMERS:
${step1.benefits}

TERMS & CONDITIONS:
${step1.terms_conditions}

FREQUENTLY ASKED QUESTIONS:
${faqsSummary || 'Standard inquiries handled as per guidelines.'}

OFFICIAL LINKS & ASSETS:
Website: ${step1.links.website}
Brochure: ${step1.links.brochure}
Service Links: ${step1.links.service_links}

---

### AI PERSONA & BEHAVIOUR
AI Agent Name: ${step2.agent_name}
Role: ${step2.agent_role}
Welcome Greeting: "${step2.welcome_message}"
Primary Calling Objective: ${step2.primary_objective}

Key Questions AI Must Ask:
${step2.questions_to_ask.map((q, idx) => `${idx + 1}. ${q}`).join('\n')}

Information to Collect:
${step2.collected_fields.join(', ')}

Rules to Follow:
${step2.rules}

Things AI Must NEVER Say or Do:
${step2.never_say_or_do}

Unknown Question Response Strategy:
${step2.unknown_response}

Objection Handling Strategy:
${step2.objection_handling}

---

### CALL FLOW & STAGES
Opening Protocol:
${step3.opening_instructions}

Conversation Stages:
${stagesSummary}

Appointment Booking Enabled: ${step3.appointment_booking_enabled ? 'YES' : 'NO'}
Callback Scheduling Enabled: ${step3.callback_scheduling_enabled ? 'YES' : 'NO'}

Closing Protocol:
${step3.closing_instructions}
`;
  }, [step1, step2, step3]);

  // Handle Save Configuration
  const handleSave = async () => {
    try {
      setSaving(true);
      setStatusMessage(null);

      const payloadTrainingData = {
        step1,
        step2,
        step3,
      };

      const concept = buildConceptText();

      await api.saveMyTrainingConcept(concept, {
        agent_name: step2.agent_name,
        project_name: step1.business_name,
        project_description: step1.description,
        project_location: step1.address_locations,
        project_website_url: step1.links.website,
        training_data: payloadTrainingData,
      });

      setStatusMessage({ type: 'success', text: 'Training configuration saved successfully.' });
    } catch (err: any) {
      console.error('Failed to save configuration:', err);
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to save configuration.' });
    } finally {
      setSaving(false);
    }
  };

  // Handle Publish Training
  const handlePublish = async () => {
    try {
      setPublishing(true);
      setStatusMessage(null);

      const payloadTrainingData = {
        step1,
        step2,
        step3,
      };

      const concept = buildConceptText();

      // Save concept and structured training data
      await api.saveMyTrainingConcept(concept, {
        agent_name: step2.agent_name,
        project_name: step1.business_name,
        project_description: step1.description,
        project_location: step1.address_locations,
        project_website_url: step1.links.website,
        training_data: payloadTrainingData,
      });

      setStatusMessage({
        type: 'success',
        text: 'Training configuration published and synchronized with the AI voice platform!',
      });
    } catch (err: any) {
      console.error('Failed to publish training:', err);
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to publish training configuration.' });
    } finally {
      setPublishing(false);
    }
  };

  // Helper for simulating user interaction
  const handleSendSimulatorMessage = () => {
    if (!userInput.trim()) return;
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const userTxt = userInput.trim();
    setUserInput('');

    setSimMessages((prev) => [...prev, { sender: 'user', text: userTxt, time: now }]);
    setSimRunning(true);

    setTimeout(() => {
      let aiReply = '';
      const lower = userTxt.toLowerCase();

      if (lower.includes('price') || lower.includes('cost') || lower.includes('discount')) {
        const sampleOff = step1.offerings.find((o) => o.price) || step1.offerings[0];
        aiReply = `Our pricing for ${sampleOff?.name || 'our standard package'} starts at ${sampleOff?.price || 'competitive rates'}. ${step2.objection_handling.split('\n')[0] || 'We would love to invite you for a direct consultation.'}`;
      } else if (lower.includes('visit') || lower.includes('appointment') || lower.includes('saturday') || lower.includes('slot')) {
        aiReply = `Certainly! I would be delighted to schedule a convenient appointment for you at our office located at ${step1.address_locations || 'our main location'}. Does morning or afternoon suit you better?`;
      } else if (lower.includes('who') || lower.includes('name')) {
        aiReply = `I am ${step2.agent_name}, ${step2.agent_role} at ${step1.business_name || 'our company'}.`;
      } else {
        aiReply = `Thank you for sharing that. ${step2.unknown_response} Would you also like me to book a quick callback with our project manager?`;
      }

      const replyTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      setSimMessages((prev) => [...prev, { sender: 'ai', text: aiReply, time: replyTime }]);
      setSimRunning(false);
    }, 700);
  };

  // Offering helpers
  const addOffering = () => {
    setStep1((prev) => ({
      ...prev,
      offerings: [
        ...prev.offerings,
        {
          id: String(Date.now()),
          name: '',
          description: '',
          price: '',
          features: [''],
        },
      ],
    }));
  };

  const removeOffering = (index: number) => {
    setStep1((prev) => ({
      ...prev,
      offerings: prev.offerings.filter((_, i) => i !== index),
    }));
  };

  const updateOffering = (index: number, patch: Partial<OfferingItem>) => {
    setStep1((prev) => ({
      ...prev,
      offerings: prev.offerings.map((off, i) => (i === index ? { ...off, ...patch } : off)),
    }));
  };

  const addFaq = () => {
    setStep1((prev) => ({
      ...prev,
      faqs: [...prev.faqs, { id: String(Date.now()), question: '', answer: '' }],
    }));
  };

  const removeFaq = (index: number) => {
    setStep1((prev) => ({
      ...prev,
      faqs: prev.faqs.filter((_, i) => i !== index),
    }));
  };

  const updateFaq = (index: number, patch: Partial<FaqItem>) => {
    setStep1((prev) => ({
      ...prev,
      faqs: prev.faqs.map((f, i) => (i === index ? { ...f, ...patch } : f)),
    }));
  };

  // Questions AI must ask helpers
  const addQuestion = () => {
    setStep2((prev) => ({
      ...prev,
      questions_to_ask: [...prev.questions_to_ask, ''],
    }));
  };

  const removeQuestion = (idx: number) => {
    setStep2((prev) => ({
      ...prev,
      questions_to_ask: prev.questions_to_ask.filter((_, i) => i !== idx),
    }));
  };

  const updateQuestion = (idx: number, val: string) => {
    setStep2((prev) => ({
      ...prev,
      questions_to_ask: prev.questions_to_ask.map((q, i) => (i === idx ? val : q)),
    }));
  };

  // Stages helper
  const addStage = () => {
    setStep3((prev) => ({
      ...prev,
      stages: [
        ...prev.stages,
        { id: String(Date.now()), name: `Stage ${prev.stages.length + 1}`, instruction: '' },
      ],
    }));
  };

  const removeStage = (idx: number) => {
    setStep3((prev) => ({
      ...prev,
      stages: prev.stages.filter((_, i) => i !== idx),
    }));
  };

  const updateStage = (idx: number, patch: Partial<ConversationStage>) => {
    setStep3((prev) => ({
      ...prev,
      stages: prev.stages.map((st, i) => (i === idx ? { ...st, ...patch } : st)),
    }));
  };

  return (
    <div className="space-y-6 pb-16 max-w-7xl mx-auto">
      {/* Header Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <div className="p-2 bg-indigo-50 text-indigo-600 rounded-xl border border-indigo-100 shadow-xs">
              <GraduationCap className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900 tracking-tight">AI Training Room</h1>
              <p className="text-xs text-slate-500 mt-0.5">
                Configure business knowledge, speaking behaviors, call stages, and test your voice agent in real-time.
              </p>
            </div>
          </div>
        </div>

        {/* Project Selector & Actions */}
        <div className="flex flex-wrap items-center gap-2.5">
          {projects.length > 0 && (
            <div className="flex items-center gap-2 bg-white border border-slate-200 rounded-xl px-3 py-2 shadow-xs">
              <Building2 className="w-4 h-4 text-slate-400" />
              <select
                value={selectedProjectId || ''}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedProjectIdState(id);
                  setSelectedProjectId(id);
                }}
                className="bg-transparent text-xs font-semibold text-slate-700 outline-none cursor-pointer"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id} className="bg-white text-slate-800">
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            onClick={handleSave}
            disabled={saving || publishing}
            className="flex items-center gap-2 px-3.5 py-2 bg-white hover:bg-slate-50 disabled:opacity-50 text-slate-700 text-xs font-semibold rounded-xl border border-slate-200 shadow-xs transition"
          >
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" /> : <Save className="w-3.5 h-3.5 text-slate-500" />}
            <span>Save Configuration</span>
          </button>

          <button
            onClick={handlePublish}
            disabled={saving || publishing}
            className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold rounded-xl shadow-xs transition"
          >
            {publishing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <UploadCloud className="w-3.5 h-3.5" />}
            <span>Publish Training</span>
          </button>
        </div>
      </div>

      {/* Status banner */}
      {statusMessage && (
        <div
          className={`p-3.5 rounded-xl border flex items-center justify-between text-xs font-medium shadow-xs ${
            statusMessage.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {statusMessage.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            )}
            <span>{statusMessage.text}</span>
          </div>
          <button
            onClick={() => setStatusMessage(null)}
            className="text-[11px] opacity-75 hover:opacity-100 font-semibold uppercase tracking-wider px-2 py-0.5"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Step Navigation Tabs */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {/* Step 1 Tab */}
        <button
          onClick={() => setActiveStep(1)}
          className={`flex items-start gap-3 p-4 rounded-xl border text-left transition-all shadow-xs ${
            activeStep === 1
              ? 'bg-white border-indigo-600 ring-2 ring-indigo-600/10'
              : 'bg-white border-slate-200 hover:border-slate-300 text-slate-600'
          }`}
        >
          <div
            className={`w-7 h-7 rounded-lg flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 1 ? 'bg-indigo-600 text-white shadow-xs' : 'bg-slate-100 text-slate-600'
            }`}
          >
            01
          </div>
          <div>
            <div className={`text-sm font-semibold ${activeStep === 1 ? 'text-slate-900' : 'text-slate-700'}`}>
              Step 01 — Business Knowledge
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              Company profile, offerings, pricing, terms & FAQs.
            </div>
          </div>
        </button>

        {/* Step 2 Tab */}
        <button
          onClick={() => setActiveStep(2)}
          className={`flex items-start gap-3 p-4 rounded-xl border text-left transition-all shadow-xs ${
            activeStep === 2
              ? 'bg-white border-indigo-600 ring-2 ring-indigo-600/10'
              : 'bg-white border-slate-200 hover:border-slate-300 text-slate-600'
          }`}
        >
          <div
            className={`w-7 h-7 rounded-lg flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 2 ? 'bg-indigo-600 text-white shadow-xs' : 'bg-slate-100 text-slate-600'
            }`}
          >
            02
          </div>
          <div>
            <div className={`text-sm font-semibold ${activeStep === 2 ? 'text-slate-900' : 'text-slate-700'}`}>
              Step 02 — AI Speaking & Behavior
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              Persona, greetings, rules, objection handling & objectives.
            </div>
          </div>
        </button>

        {/* Step 3 Tab */}
        <button
          onClick={() => setActiveStep(3)}
          className={`flex items-start gap-3 p-4 rounded-xl border text-left transition-all shadow-xs ${
            activeStep === 3
              ? 'bg-white border-indigo-600 ring-2 ring-indigo-600/10'
              : 'bg-white border-slate-200 hover:border-slate-300 text-slate-600'
          }`}
        >
          <div
            className={`w-7 h-7 rounded-lg flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 3 ? 'bg-indigo-600 text-white shadow-xs' : 'bg-slate-100 text-slate-600'
            }`}
          >
            03
          </div>
          <div>
            <div className={`text-sm font-semibold ${activeStep === 3 ? 'text-slate-900' : 'text-slate-700'}`}>
              Step 03 — Call Flow & Testing
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              Stages, bookings, test simulator & deployment preview.
            </div>
          </div>
        </button>
      </div>

      {/* Main Content Area */}
      {loadingDetails ? (
        <div className="p-16 flex flex-col items-center justify-center text-slate-500 gap-3 bg-white rounded-2xl border border-slate-200 shadow-xs">
          <Loader2 className="w-7 h-7 animate-spin text-indigo-600" />
          <span className="text-xs font-medium">Loading training knowledge...</span>
        </div>
      ) : (
        <div className="space-y-6">
          {/* STEP 01: BUSINESS KNOWLEDGE */}
          {activeStep === 1 && (
            <div className="space-y-6">
              {/* Basic Company Info */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <Building2 className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Business Identity & Core Info</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">Business Name</label>
                    <input
                      type="text"
                      value={step1.business_name}
                      onChange={(e) => setStep1({ ...step1, business_name: e.target.value })}
                      placeholder="e.g. Skyline Heights Luxury Homes"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none focus:ring-1 focus:ring-indigo-600 transition"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">Industry</label>
                    <select
                      value={step1.industry}
                      onChange={(e) => setStep1({ ...step1, industry: e.target.value })}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 focus:bg-white focus:border-indigo-600 focus:outline-none focus:ring-1 focus:ring-indigo-600 transition"
                    >
                      {INDUSTRIES.map((ind) => (
                        <option key={ind} value={ind}>
                          {ind}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">Business Description</label>
                  <textarea
                    rows={3}
                    value={step1.description}
                    onChange={(e) => setStep1({ ...step1, description: e.target.value })}
                    placeholder="Describe your business background, reputation, key strengths and what you deliver..."
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none focus:ring-1 focus:ring-indigo-600 resize-none transition"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Business Address & Locations
                  </label>
                  <input
                    type="text"
                    value={step1.address_locations}
                    onChange={(e) => setStep1({ ...step1, address_locations: e.target.value })}
                    placeholder="e.g. Financial District, Gachibowli, Hyderabad, Telangana 500032"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none focus:ring-1 focus:ring-indigo-600 transition"
                  />
                </div>

                {/* Working Hours Schedule */}
                <div className="pt-3 border-t border-slate-100">
                  <label className="block text-xs font-semibold text-slate-800 mb-2 flex items-center gap-2">
                    <Clock className="w-3.5 h-3.5 text-indigo-600" />
                    <span>Working Hours / Availability Schedule</span>
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Operating Days</span>
                      <input
                        type="text"
                        value={step1.working_hours.days}
                        onChange={(e) =>
                          setStep1({
                            ...step1,
                            working_hours: { ...step1.working_hours, days: e.target.value },
                          })
                        }
                        placeholder="Mon - Sat"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Start Time</span>
                      <input
                        type="text"
                        value={step1.working_hours.start_time}
                        onChange={(e) =>
                          setStep1({
                            ...step1,
                            working_hours: { ...step1.working_hours, start_time: e.target.value },
                          })
                        }
                        placeholder="09:30 AM"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">End Time</span>
                      <input
                        type="text"
                        value={step1.working_hours.end_time}
                        onChange={(e) =>
                          setStep1({
                            ...step1,
                            working_hours: { ...step1.working_hours, end_time: e.target.value },
                          })
                        }
                        placeholder="07:00 PM"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Timezone</span>
                      <input
                        type="text"
                        value={step1.working_hours.timezone}
                        onChange={(e) =>
                          setStep1({
                            ...step1,
                            working_hours: { ...step1.working_hours, timezone: e.target.value },
                          })
                        }
                        placeholder="IST (UTC+5:30)"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Offerings & Products/Services */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-4 shadow-xs">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                    <Package className="w-4 h-4" />
                    <span className="text-slate-900 font-bold">Business Offerings & Pricing</span>
                  </div>

                  {/* Offering Type Selector */}
                  <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-xl border border-slate-200 text-xs">
                    {(['Products', 'Services', 'Both'] as const).map((type) => (
                      <button
                        key={type}
                        type="button"
                        onClick={() => setStep1({ ...step1, offerings_type: type })}
                        className={`px-3 py-1 rounded-lg font-semibold transition ${
                          step1.offerings_type === type
                            ? 'bg-white text-indigo-600 shadow-xs'
                            : 'text-slate-600 hover:text-slate-900'
                        }`}
                      >
                        {type}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Repeatable Offerings */}
                <div className="space-y-3.5 pt-2">
                  {step1.offerings.map((offering, index) => (
                    <div
                      key={offering.id || index}
                      className="p-4 rounded-xl bg-slate-50/70 border border-slate-200 space-y-3 relative group"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-slate-700">
                          Offering #{index + 1} ({step1.offerings_type === 'Products' ? 'Product' : 'Service'})
                        </span>
                        {step1.offerings.length > 1 && (
                          <button
                            type="button"
                            onClick={() => removeOffering(index)}
                            className="text-slate-400 hover:text-rose-600 transition p-1"
                            title="Remove offering"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <div>
                          <label className="block text-[11px] font-medium text-slate-600 mb-1">Offering Name</label>
                          <input
                            type="text"
                            value={offering.name}
                            onChange={(e) => updateOffering(index, { name: e.target.value })}
                            placeholder="e.g. 3 BHK Luxury Sky Villa / Premium Advisory"
                            className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-medium text-slate-600 mb-1">Price / Starting Price</label>
                          <input
                            type="text"
                            value={offering.price}
                            onChange={(e) => updateOffering(index, { price: e.target.value })}
                            placeholder="e.g. Starting at ₹1.45 Cr or ₹50,000 / month"
                            className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none"
                          />
                        </div>
                      </div>

                      <div>
                        <label className="block text-[11px] font-medium text-slate-600 mb-1">Offering Description</label>
                        <textarea
                          rows={2}
                          value={offering.description}
                          onChange={(e) => updateOffering(index, { description: e.target.value })}
                          placeholder="Key specifications, carpet area, inclusions, scope of service..."
                          className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none resize-none"
                        />
                      </div>

                      <div>
                        <label className="block text-[11px] font-medium text-slate-600 mb-1">
                          Features / Scope of Service (comma separated)
                        </label>
                        <input
                          type="text"
                          value={offering.features.join(', ')}
                          onChange={(e) =>
                            updateOffering(index, {
                              features: e.target.value.split(',').map((s) => s.trim()),
                            })
                          }
                          placeholder="e.g. 100% Vastu, Clubhouse access, EV Charging, Italian Marble"
                          className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none"
                        />
                      </div>
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addOffering}
                    className="flex items-center gap-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700 py-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another Offering</span>
                  </button>
                </div>
              </div>

              {/* Benefits, Terms & FAQs */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <HelpCircle className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Customer Benefits, Terms & FAQs</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Benefits to Customers
                    </label>
                    <textarea
                      rows={3}
                      value={step1.benefits}
                      onChange={(e) => setStep1({ ...step1, benefits: e.target.value })}
                      placeholder="Why should customers choose your company? Prime location, high appreciation, zero brokerage, guaranteed ROI..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none transition"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Terms and Conditions / Disclaimers
                    </label>
                    <textarea
                      rows={3}
                      value={step1.terms_conditions}
                      onChange={(e) => setStep1({ ...step1, terms_conditions: e.target.value })}
                      placeholder="e.g. Registration and GST extra. Prices subject to change without prior notice. Bank loan subject to eligibility..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none transition"
                    />
                  </div>
                </div>

                {/* Repeatable FAQs */}
                <div className="space-y-3 pt-2">
                  <label className="block text-xs font-semibold text-slate-800">
                    FAQs and Approved Answers
                  </label>
                  {step1.faqs.map((faq, index) => (
                    <div
                      key={faq.id || index}
                      className="p-3.5 rounded-xl bg-slate-50/70 border border-slate-200 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <input
                          type="text"
                          value={faq.question}
                          onChange={(e) => updateFaq(index, { question: e.target.value })}
                          placeholder={`Question ${index + 1}: e.g. Is the project approved by HMDA/RERA?`}
                          className="w-full px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none font-medium"
                        />
                        {step1.faqs.length > 1 && (
                          <button
                            type="button"
                            onClick={() => removeFaq(index)}
                            className="text-slate-400 hover:text-rose-600 p-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                      <textarea
                        rows={2}
                        value={faq.answer}
                        onChange={(e) => updateFaq(index, { answer: e.target.value })}
                        placeholder="Approved answer for AI agent to provide..."
                        className="w-full px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none resize-none"
                      />
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addFaq}
                    className="flex items-center gap-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700 py-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another FAQ</span>
                  </button>
                </div>

                {/* URLs / Assets */}
                <div className="pt-3 border-t border-slate-100">
                  <label className="block text-xs font-semibold text-slate-800 mb-2">
                    Website / Brochure / Service Links
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Official Website URL</span>
                      <input
                        type="url"
                        value={step1.links.website}
                        onChange={(e) =>
                          setStep1({ ...step1, links: { ...step1.links, website: e.target.value } })
                        }
                        placeholder="https://example.com"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Brochure Link</span>
                      <input
                        type="url"
                        value={step1.links.brochure}
                        onChange={(e) =>
                          setStep1({ ...step1, links: { ...step1.links, brochure: e.target.value } })
                        }
                        placeholder="https://example.com/brochure.pdf"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-slate-500 mb-1 block">Service / Booking Link</span>
                      <input
                        type="url"
                        value={step1.links.service_links}
                        onChange={(e) =>
                          setStep1({
                            ...step1,
                            links: { ...step1.links, service_links: e.target.value },
                          })
                        }
                        placeholder="https://calendly.com/booking"
                        className="w-full px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* STEP 02: AI SPEAKING & BEHAVIOUR */}
          {activeStep === 2 && (
            <div className="space-y-6">
              {/* Persona & Calling Objective */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <Bot className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Agent Identity & Calling Objective</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">AI Agent Name</label>
                    <input
                      type="text"
                      value={step2.agent_name}
                      onChange={(e) => setStep2({ ...step2, agent_name: e.target.value })}
                      placeholder="e.g. Tara / Priya / Rajesh"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none transition"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">Agent Role / Title</label>
                    <input
                      type="text"
                      value={step2.agent_role}
                      onChange={(e) => setStep2({ ...step2, agent_role: e.target.value })}
                      placeholder="e.g. Senior Property Advisor / Relationship Manager"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none transition"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Primary Calling Objective
                  </label>
                  <select
                    value={step2.primary_objective}
                    onChange={(e) => setStep2({ ...step2, primary_objective: e.target.value })}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-900 focus:bg-white focus:border-indigo-600 focus:outline-none transition"
                  >
                    {PRIMARY_OBJECTIVES.map((obj) => (
                      <option key={obj} value={obj}>
                        {obj}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Welcome / Introduction Message
                  </label>
                  <textarea
                    rows={2}
                    value={step2.welcome_message}
                    onChange={(e) => setStep2({ ...step2, welcome_message: e.target.value })}
                    placeholder="Hello! This is [Agent Name] calling from [Business Name] regarding your recent inquiry..."
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none transition"
                  />
                  <span className="text-[11px] text-slate-500 mt-1 block">
                    Use placeholders like [Business Name] and [Customer Name] to automatically format greetings.
                  </span>
                </div>
              </div>

              {/* Questions & Data Collection */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <Target className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Qualification Questions & Information to Collect</span>
                </div>

                {/* Repeatable Questions AI Must Ask */}
                <div className="space-y-2">
                  <label className="block text-xs font-semibold text-slate-800">
                    Questions AI Must Ask During Call
                  </label>
                  {step2.questions_to_ask.map((q, idx) => (
                    <div key={idx} className="flex items-center gap-2">
                      <span className="text-xs text-slate-500 font-mono font-bold w-5">{idx + 1}.</span>
                      <input
                        type="text"
                        value={q}
                        onChange={(e) => updateQuestion(idx, e.target.value)}
                        placeholder={`Question ${idx + 1}...`}
                        className="flex-1 px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                      {step2.questions_to_ask.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeQuestion(idx)}
                          className="text-slate-400 hover:text-rose-600 p-1"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                  <button
                    type="button"
                    onClick={addQuestion}
                    className="flex items-center gap-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700 py-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another Question</span>
                  </button>
                </div>

                {/* Customer Information to Collect (Tags) */}
                <div className="pt-3 border-t border-slate-100">
                  <label className="block text-xs font-semibold text-slate-800 mb-2">
                    Customer Information to Collect & Log
                  </label>
                  <div className="flex flex-wrap gap-2">
                    {DEFAULT_COLLECT_FIELDS.map((field) => {
                      const selected = step2.collected_fields.includes(field);
                      return (
                        <button
                          key={field}
                          type="button"
                          onClick={() => {
                            if (selected) {
                              setStep2({
                                ...step2,
                                collected_fields: step2.collected_fields.filter((f) => f !== field),
                              });
                            } else {
                              setStep2({
                                ...step2,
                                collected_fields: [...step2.collected_fields, field],
                              });
                            }
                          }}
                          className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition flex items-center gap-1.5 ${
                            selected
                              ? 'bg-indigo-50 text-indigo-700 border-indigo-300 font-semibold shadow-xs'
                              : 'bg-slate-50 text-slate-600 border-slate-200 hover:border-slate-300'
                          }`}
                        >
                          {selected ? <Check className="w-3 h-3 text-indigo-600" /> : <Plus className="w-3 h-3" />}
                          {field}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Rules, Guardrails & Objections */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <Sparkles className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Rules, Guardrails & Objection Handling</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Rules AI Must Follow
                    </label>
                    <textarea
                      rows={4}
                      value={step2.rules}
                      onChange={(e) => setStep2({ ...step2, rules: e.target.value })}
                      placeholder="e.g. Speak Telugu/English naturally. Be courteous. Always verify lead name..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none leading-relaxed transition"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-rose-700 mb-1.5">
                      Things AI Must NEVER Say or Do
                    </label>
                    <textarea
                      rows={4}
                      value={step2.never_say_or_do}
                      onChange={(e) => setStep2({ ...step2, never_say_or_do: e.target.value })}
                      placeholder="e.g. Never promise discounts not confirmed in knowledge base. Never discuss competitor flaws..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-rose-50/50 border border-rose-200 text-xs text-rose-950 placeholder:text-rose-400 focus:bg-white focus:border-rose-500 focus:outline-none resize-none leading-relaxed transition"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Unknown-Question Response
                    </label>
                    <textarea
                      rows={3}
                      value={step2.unknown_response}
                      onChange={(e) => setStep2({ ...step2, unknown_response: e.target.value })}
                      placeholder="What should the AI say if asked something outside the training data?"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none leading-relaxed transition"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Objection Handling Instructions
                    </label>
                    <textarea
                      rows={3}
                      value={step2.objection_handling}
                      onChange={(e) => setStep2({ ...step2, objection_handling: e.target.value })}
                      placeholder="How to respond to: 'Price is too high', 'I am busy right now', 'I am just looking'..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none leading-relaxed transition"
                    />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* STEP 03: CALL FLOW, TESTING & ACTIVATION */}
          {activeStep === 3 && (
            <div className="space-y-6">
              {/* Conversation Flow Builder */}
              <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5 shadow-xs">
                <div className="flex items-center gap-2 text-indigo-600 font-semibold text-sm">
                  <PhoneCall className="w-4 h-4" />
                  <span className="text-slate-900 font-bold">Call Flow Stages & Automation Toggles</span>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Call Opening Instructions
                  </label>
                  <textarea
                    rows={2}
                    value={step3.opening_instructions}
                    onChange={(e) => setStep3({ ...step3, opening_instructions: e.target.value })}
                    placeholder="Instructions for initial 15-30 seconds of call..."
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none transition"
                  />
                </div>

                {/* Ordered Stages */}
                <div className="space-y-3 pt-2">
                  <label className="block text-xs font-semibold text-slate-800">
                    Conversation Stages (Ordered Flow)
                  </label>
                  {step3.stages.map((stg, idx) => (
                    <div
                      key={stg.id || idx}
                      className="p-3.5 rounded-xl bg-slate-50/70 border border-slate-200 flex flex-col md:flex-row md:items-center gap-3"
                    >
                      <div className="flex items-center gap-2 w-full md:w-1/3">
                        <span className="text-xs font-mono font-bold text-indigo-600 px-2 py-0.5 bg-indigo-50 border border-indigo-100 rounded-md">
                          {idx + 1}
                        </span>
                        <input
                          type="text"
                          value={stg.name}
                          onChange={(e) => updateStage(idx, { name: e.target.value })}
                          placeholder="Stage Name"
                          className="w-full px-2.5 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-900 font-semibold focus:border-indigo-600 focus:outline-none"
                        />
                      </div>
                      <input
                        type="text"
                        value={stg.instruction}
                        onChange={(e) => updateStage(idx, { instruction: e.target.value })}
                        placeholder="Key goal and instructions for this conversation stage..."
                        className="flex-1 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-800 placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none"
                      />
                      {step3.stages.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeStage(idx)}
                          className="text-slate-400 hover:text-rose-600 p-1 self-end md:self-auto"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addStage}
                    className="flex items-center gap-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700 py-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Next Conversation Stage</span>
                  </button>
                </div>

                {/* Automation Toggles */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-3 border-t border-slate-100">
                  <div className="flex items-center justify-between p-3.5 rounded-xl bg-slate-50 border border-slate-200">
                    <div>
                      <div className="text-xs font-bold text-slate-800">Appointment Booking</div>
                      <div className="text-[11px] text-slate-500">
                        Allow AI to collect preferred date/time and confirm site visit
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setStep3({
                          ...step3,
                          appointment_booking_enabled: !step3.appointment_booking_enabled,
                        })
                      }
                      className={`w-11 h-6 rounded-full transition relative p-0.5 ${
                        step3.appointment_booking_enabled ? 'bg-indigo-600' : 'bg-slate-300'
                      }`}
                    >
                      <div
                        className={`w-5 h-5 rounded-full bg-white shadow-xs transition-transform ${
                          step3.appointment_booking_enabled ? 'translate-x-5' : 'translate-x-0'
                        }`}
                      />
                    </button>
                  </div>

                  <div className="flex items-center justify-between p-3.5 rounded-xl bg-slate-50 border border-slate-200">
                    <div>
                      <div className="text-xs font-bold text-slate-800">Callback Scheduling</div>
                      <div className="text-[11px] text-slate-500">
                        Allow AI to schedule sales manager callbacks when busy
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setStep3({
                          ...step3,
                          callback_scheduling_enabled: !step3.callback_scheduling_enabled,
                        })
                      }
                      className={`w-11 h-6 rounded-full transition relative p-0.5 ${
                        step3.callback_scheduling_enabled ? 'bg-indigo-600' : 'bg-slate-300'
                      }`}
                    >
                      <div
                        className={`w-5 h-5 rounded-full bg-white shadow-xs transition-transform ${
                          step3.callback_scheduling_enabled ? 'translate-x-5' : 'translate-x-0'
                        }`}
                      />
                    </button>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Call Closing Instructions
                  </label>
                  <textarea
                    rows={2}
                    value={step3.closing_instructions}
                    onChange={(e) => setStep3({ ...step3, closing_instructions: e.target.value })}
                    placeholder="Instructions for wrapping up conversation, confirmations, and polite sign-off..."
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none resize-none transition"
                  />
                </div>
              </div>

              {/* Interactive Simulator & Testing */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                {/* Simulator Column */}
                <div className="lg:col-span-7 bg-white border border-slate-200 rounded-2xl p-6 space-y-4 flex flex-col justify-between min-h-[460px] shadow-xs">
                  <div>
                    <div className="flex items-center justify-between border-b border-slate-100 pb-3 mb-3">
                      <div className="flex items-center gap-2">
                        <MessageSquare className="w-4 h-4 text-indigo-600" />
                        <span className="text-sm font-bold text-slate-900">Interactive AI Simulator</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] font-medium text-slate-500">Scenario:</span>
                        <select
                          value={step3.selected_scenario}
                          onChange={(e) => setStep3({ ...step3, selected_scenario: e.target.value })}
                          className="bg-slate-50 border border-slate-200 rounded-xl text-xs font-medium text-slate-700 px-2.5 py-1 outline-none"
                        >
                          {TEST_SCENARIOS.map((sc) => (
                            <option key={sc.id} value={sc.id}>
                              {sc.title}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {/* Messages Flow */}
                    <div className="space-y-3 max-h-[300px] overflow-y-auto pr-1">
                      {simMessages.map((msg, i) => (
                        <div
                          key={i}
                          className={`flex flex-col ${msg.sender === 'user' ? 'items-end' : 'items-start'}`}
                        >
                          <div
                            className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                              msg.sender === 'user'
                                ? 'bg-indigo-600 text-white rounded-br-none shadow-xs'
                                : 'bg-slate-100 text-slate-800 border border-slate-200 rounded-bl-none'
                            }`}
                          >
                            <div className="font-semibold text-[10px] opacity-75 mb-0.5">
                              {msg.sender === 'user' ? 'Customer' : `${step2.agent_name} (AI)`}
                            </div>
                            {msg.text}
                          </div>
                          <span className="text-[10px] text-slate-400 mt-1 px-1 font-mono">{msg.time}</span>
                        </div>
                      ))}

                      {simRunning && (
                        <div className="flex items-center gap-2 text-xs text-slate-500 pl-2">
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" />
                          <span>{step2.agent_name} is typing response...</span>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Input area */}
                  <div className="pt-3 border-t border-slate-100">
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        handleSendSimulatorMessage();
                      }}
                      className="flex items-center gap-2"
                    >
                      <input
                        type="text"
                        value={userInput}
                        onChange={(e) => setUserInput(e.target.value)}
                        placeholder="Type customer reply to test agent knowledge..."
                        className="flex-1 px-3.5 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-600 focus:outline-none"
                      />
                      <button
                        type="submit"
                        disabled={!userInput.trim() || simRunning}
                        className="p-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white transition shadow-xs"
                      >
                        <Send className="w-4 h-4" />
                      </button>
                    </form>
                  </div>
                </div>

                {/* Prompt Preview Column */}
                <div className="lg:col-span-5 bg-white border border-slate-200 rounded-2xl p-6 space-y-3 flex flex-col shadow-xs">
                  <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                    <div className="flex items-center gap-2 text-sm font-bold text-slate-900">
                      <Sparkles className="w-4 h-4 text-indigo-600" />
                      <span>AI Prompt & Instructions Preview</span>
                    </div>
                    <span className="text-[11px] text-indigo-600 font-mono font-semibold">Real-time sync</span>
                  </div>

                  <div className="flex-1 min-h-[350px]">
                    <textarea
                      readOnly
                      value={buildConceptText()}
                      rows={16}
                      className="w-full h-full p-3.5 rounded-xl bg-slate-900 text-slate-100 border border-slate-800 text-[11px] font-mono leading-relaxed outline-none resize-none select-all shadow-inner"
                    />
                  </div>

                  <div className="pt-2 flex items-center justify-between text-xs text-slate-500">
                    <span>Generated from Steps 01, 02 & 03</span>
                    <button
                      onClick={handlePublish}
                      disabled={publishing || saving}
                      className="text-indigo-600 hover:text-indigo-700 font-bold flex items-center gap-1 transition"
                    >
                      Publish to Voice Agent &rarr;
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
