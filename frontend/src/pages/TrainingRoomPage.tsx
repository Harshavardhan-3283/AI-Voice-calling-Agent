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
  Link2,
  Loader2,
  Package,
  PhoneCall,
  Plus,
  Save,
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
  KnowledgeDocument,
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
  'Answer product / service queries and share product details',
  'Follow up with existing lead on proposal or pricing',
  'Event / webinar invitation and confirmation',
  'General customer inquiry screening & routing',
];

function isPlatformBrand(name: string): boolean {
  const folded = name.toLowerCase().replace(/[\s_\-—–]+/g, '');
  if (!folded) return true;
  if (folded.endsWith('mainproject') || folded.endsWith('workspace')) return true;
  if (['healthcare', 'healthcareclinics', 'healthcareandclinics', 'realestate', 'realestatebuilders'].includes(folded)) {
    return true;
  }
  return folded === 'devdoes' || folded === 'enquiry' || folded === 'default' || folded.includes('devdoes');
}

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

const createDefaultStep1 = (): Step1State => ({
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
  offerings: [{ id: '1', name: '', description: '', price: '', features: [''] }],
  benefits: '',
  terms_conditions: '',
  faqs: [{ id: '1', question: '', answer: '' }],
  links: { website: '', brochure: '', service_links: '' },
});

const createDefaultStep2 = (): Step2State => ({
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
  rules: 'Always sound like a friendly human, speak concisely in 1-2 short sentences, and never talk over the caller.\nIf the customer sounds busy, offer to call back at a convenient time.',
  never_say_or_do: 'Never make up unconfirmed prices, discounts, or false promises.\nNever argue or be pushy with the caller.',
  unknown_response: 'I do not have that exact detail right now, so I can have our team share it with you shortly.',
  objection_handling: 'Acknowledge the customer concerns politely. Reiterate key benefits and value proposition, then smoothly propose a zero-obligation consultation or site visit.',
});

const createDefaultStep3 = (): Step3State => ({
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

const AGENT_LANGUAGES = ['Telugu', 'English', 'Hindi', 'Tamil', 'Kannada'];

export const TrainingRoomPage: React.FC = () => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selectedProjectId, setSelectedProjectIdState] = useState<string | null>(null);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [agentLanguage, setAgentLanguage] = useState<string>('Telugu');
  const [knowledgeDocs, setKnowledgeDocs] = useState<KnowledgeDocument[]>([]);
  const [newDocTitle, setNewDocTitle] = useState('');
  const [newDocContent, setNewDocContent] = useState('');
  const [addingDoc, setAddingDoc] = useState(false);

  const authUser = getAuthUser();
  const allowedSteps = useMemo(() => allowedTrainingSteps(authUser), [authUser]);
  const defaultTab = useMemo(() => firstAllowedTrainingTab(authUser), [authUser]);
  const [activeStep, setActiveStep] = useState<1 | 2 | 3>(() => {
    if (defaultTab === 'leads') return 2;
    if (defaultTab === 'concept') return 3;
    return 1;
  });

  // Step 1 State
  const [step1, setStep1] = useState<Step1State>(createDefaultStep1);

  // Step 2 State
  const [step2, setStep2] = useState<Step2State>(createDefaultStep2);

  // Step 3 State
  const [step3, setStep3] = useState<Step3State>(createDefaultStep3);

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
        if (storedId !== activeId) {
          setSelectedProjectId(activeId);
        }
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

  // Load training data from /agent/training (clean reset per project so state never leaks)
  const loadTrainingData = useCallback(async (targetProjectId: string) => {
    try {
      setLoadingDetails(true);
      setStatusMessage(null);

      const [res, docs] = await Promise.all([
        api.getMyTrainingConcept(targetProjectId),
        api.getKnowledgeDocs(targetProjectId).catch(() => [] as KnowledgeDocument[]),
      ]);
      setKnowledgeDocs(Array.isArray(docs) ? docs : []);

      const next1 = createDefaultStep1();
      const next2 = createDefaultStep2();
      const next3 = createDefaultStep3();

      if (res) {
        setAgentLanguage(res.language || 'Telugu');
        const prof = res.project;
        const rawData = (prof?.training_data as Record<string, any>) || {};

        if (rawData.step1) {
          Object.assign(next1, rawData.step1, {
            working_hours: { ...next1.working_hours, ...(rawData.step1.working_hours || {}) },
            links: { ...next1.links, ...(rawData.step1.links || {}) },
          });
        } else if (prof) {
          next1.business_name = prof.name || res.business_name || '';
          next1.address_locations = prof.location || '';
          next1.description = prof.description || '';
          next1.links.website = prof.website_url || '';
        }

        if (rawData.step2) {
          Object.assign(next2, rawData.step2);
        } else if (res.agent_name) {
          next2.agent_name = res.agent_name;
        }

        if (rawData.step3) {
          Object.assign(next3, rawData.step3);
        }
      }
      setStep1(next1);
      setStep2(next2);
      setStep3(next3);
    } catch (err: any) {
      console.error('Failed to load training data:', err);
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to load training configuration.' });
    } finally {
      setLoadingDetails(false);
    }
  }, []);

  useEffect(() => {
    if (selectedProjectId) {
      loadTrainingData(selectedProjectId);
    }
  }, [selectedProjectId, loadTrainingData]);

  // Reset simulator when scenario changes
  useEffect(() => {
    const scenario = TEST_SCENARIOS.find((s) => s.id === step3.selected_scenario) || TEST_SCENARIOS[0];
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const formattedWelcome = (step2.welcome_message || '')
      .replaceAll('[Business Name]', step1.business_name || 'our company')
      .replaceAll('[Agent Name]', step2.agent_name || 'Tara')
      .replaceAll('[Customer Name]', 'Ravi');
    setSimMessages([
      {
        sender: 'ai',
        text: formattedWelcome,
        time: now,
      },
      {
        sender: 'user',
        text: scenario.initialUserMsg,
        time: now,
      },
    ]);
  }, [step3.selected_scenario, step2.welcome_message, step2.agent_name, step1.business_name]);

  // Synthesize concept text from steps 1, 2, and 3
  const buildConceptText = useCallback((): string => {
    const offeringsSummary = step1.offerings
      .filter((o) => o.name.trim())
      .map(
        (o, i) =>
          `Offering ${i + 1}: ${o.name}\n- Description: ${o.description}\n- Price: ${o.price}\n- Features: ${o.features.filter(Boolean).join(', ')}`
      )
      .join('\n\n');

    const linksLines = [
      step1.links.website.trim() ? `Website: ${step1.links.website.trim()}` : '',
      step1.links.brochure.trim() ? `Brochure: ${step1.links.brochure.trim()}` : '',
      step1.links.service_links.trim() ? `Additional Links: ${step1.links.service_links.trim()}` : '',
    ]
      .filter(Boolean)
      .join('\n');

    const docsSummary = knowledgeDocs
      .filter((d) => d.content?.trim())
      .map((d) => `${d.title}: ${d.content.trim()}`)
      .join('\n');

    const faqsSummary = step1.faqs
      .filter((f) => f.question.trim())
      .map((f, i) => `Q${i + 1}: ${f.question}\nA: ${f.answer}`)
      .join('\n\n');

    const stagesSummary = step3.stages
      .map((s, i) => `Stage ${i + 1} (${s.name}): ${s.instruction}`)
      .join('\n');

    const selectedProject = projects.find((item) => item.id === selectedProjectId);
    const selectedName = (selectedProject?.name || '').trim();
    const offeringName = step1.offerings.find((item) => item.name.trim())?.name.trim() || '';
    const projectLabel =
      selectedName && !isPlatformBrand(selectedName) && selectedName !== step1.business_name.trim()
        ? selectedName
        : offeringName || (selectedName && !isPlatformBrand(selectedName) ? selectedName : step1.business_name);

    return `### BUSINESS KNOWLEDGE & IDENTITY
Company Name: ${step1.business_name}
Project Name: ${projectLabel}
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


Closing Protocol:
${step3.closing_instructions}
Call Actions: Appointment Booking ${step3.appointment_booking_enabled ? 'Enabled' : 'Disabled'} | Callback Scheduling ${step3.callback_scheduling_enabled ? 'Enabled' : 'Disabled'}${linksLines ? `\n\nReference Links:\n${linksLines}` : ''}${docsSummary ? `\n\nKnowledge Notes:\n${docsSummary}` : ''}
`;
  }, [projects, selectedProjectId, step1, step2, step3, knowledgeDocs]);

  const validateTraining = (): string | null => {
    if (!step1.business_name.trim()) {
      return 'Business / Brand Name in Step 01 is required before saving.';
    }
    if (!step2.agent_name.trim()) {
      return 'AI Agent Name in Step 02 is required before saving.';
    }
    return null;
  };

  const buildCollectFieldsPayload = () =>
    step2.collected_fields.map((label) => ({
      key: label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'field',
      label,
      enabled: true,
      required: false,
      hint: '',
    }));

  const saveTraining = async (mode: 'save' | 'publish') => {
    const validationError = validateTraining();
    if (validationError) {
      setStatusMessage({ type: 'error', text: validationError });
      return;
    }
    try {
      if (mode === 'save') setSaving(true);
      else setPublishing(true);
      setStatusMessage(null);

      const payloadTrainingData = {
        step1,
        step2,
        step3,
      };
      const concept = buildConceptText();
      const firstOff = step1.offerings.find((o) => o.name.trim());

      const res = await api.saveMyTrainingConcept(
        allowedSteps.includes('step3') ? concept : undefined,
        {
          agent_name: step2.agent_name.trim(),
          language: agentLanguage,
          project_description: step1.description,
          project_location: step1.address_locations,
          project_website_url: step1.links.website,
          details: {
            category: step1.industry,
            price_range: firstOff?.price || '',
            highlights: step1.benefits,
            site_address: step1.address_locations,
            brochure_url: step1.links.brochure,
          },
          collect_fields: buildCollectFieldsPayload(),
          training_data: payloadTrainingData,
        },
        selectedProjectId || undefined
      );

      if (mode === 'publish') {
        if (res.voice_sync_error) {
          setStatusMessage({
            type: 'error',
            text: `Saved in CRM, but voice sync reported: ${res.voice_sync_error}`,
          });
        } else if (res.synced_with_voice_platform) {
          setStatusMessage({
            type: 'success',
            text: 'Training configuration published and synchronized with the AI voice platform!',
          });
        } else {
          setStatusMessage({
            type: 'success',
            text: 'Training configuration saved for this project (voice platform sync skipped or disabled).',
          });
        }
      } else {
        setStatusMessage({ type: 'success', text: 'Training configuration saved as draft.' });
      }
    } catch (err: any) {
      console.error(`Failed to ${mode} configuration:`, err);
      setStatusMessage({
        type: 'error',
        text: err?.message || `Failed to ${mode} configuration.`,
      });
    } finally {
      setSaving(false);
      setPublishing(false);
    }
  };

  // Handle Save Configuration
  const handleSave = () => saveTraining('save');

  // Handle Publish Training
  const handlePublish = () => saveTraining('publish');

  const handleAddKnowledgeDoc = async () => {
    if (!newDocTitle.trim() || !newDocContent.trim() || !selectedProjectId) return;
    setAddingDoc(true);
    setStatusMessage(null);
    try {
      const created = await api.addKnowledgeDoc({
        title: newDocTitle.trim(),
        doc_type: 'NOTE',
        content: newDocContent.trim(),
        project_id: selectedProjectId,
      });
      setKnowledgeDocs((prev) => [created, ...prev]);
      setNewDocTitle('');
      setNewDocContent('');
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to add knowledge note.' });
    } finally {
      setAddingDoc(false);
    }
  };

  const handleDeleteKnowledgeDoc = async (docId: string) => {
    setStatusMessage(null);
    try {
      await api.deleteKnowledgeDoc(docId);
      setKnowledgeDocs((prev) => prev.filter((d) => d.id !== docId));
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err?.message || 'Failed to delete knowledge note.' });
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
      {/* Header Bar — Soft Cream Canvas with Black Pill Actions */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-[#eadfd8]">
        <div>
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-[#f7d6e0] text-[#111113] rounded-2xl flex items-center justify-center font-bold shadow-xs">
              <GraduationCap className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-[#111113] tracking-tight">AI Training Room</h1>
              <p className="text-xs text-[#716a65] mt-0.5">
                Configure business knowledge, speaking behaviors, call stages, and test your voice agent in real-time.
              </p>
            </div>
          </div>
        </div>

        {/* Project Selector & Actions */}
        <div className="flex flex-wrap items-center gap-2.5">
          {projects.length > 0 && (
            <div className="flex items-center gap-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-full px-4 py-2 shadow-xs">
              <Building2 className="w-4 h-4 text-[#8b827b]" />
              <select
                value={selectedProjectId || ''}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedProjectIdState(id);
                  setSelectedProjectId(id);
                }}
                className="bg-transparent text-xs font-bold text-[#111113] outline-none cursor-pointer"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id} className="bg-[#fdfaf7] text-[#111113]">
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            onClick={handleSave}
            disabled={saving || publishing}
            className="flex items-center gap-2 px-5 py-2.5 bg-[#fdfaf7] hover:bg-[#f5ece4] disabled:opacity-50 text-[#111113] text-xs font-bold rounded-full border border-[#e6d8ce] shadow-xs transition"
          >
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin text-[#111113]" /> : <Save className="w-3.5 h-3.5" />}
            <span>Save Configuration</span>
          </button>

          <button
            onClick={handlePublish}
            disabled={saving || publishing}
            className="flex items-center gap-2 px-5 py-2.5 bg-[#111113] hover:bg-neutral-800 disabled:opacity-50 text-white text-xs font-bold rounded-full shadow-xs transition"
          >
            {publishing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <UploadCloud className="w-3.5 h-3.5 text-[#f7d6e0]" />}
            <span>Publish Training</span>
          </button>
        </div>
      </div>

      {/* Status banner */}
      {statusMessage && (
        <div
          className={`p-4 rounded-2xl border flex items-center justify-between text-xs font-semibold shadow-xs ${
            statusMessage.type === 'success'
              ? 'bg-[#dcfce7] border-[#bbf7d0] text-emerald-900'
              : 'bg-[#ffe4e6] border-[#fecdd3] text-rose-900'
          }`}
        >
          <div className="flex items-center gap-2.5">
            {statusMessage.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 text-rose-700 shrink-0" />
            )}
            <span>{statusMessage.text}</span>
          </div>
          <button
            onClick={() => setStatusMessage(null)}
            className="text-[11px] opacity-75 hover:opacity-100 uppercase tracking-wider px-2 py-0.5"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Step Navigation Tabs — Capsule/Card Look matching Image */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
        {/* Step 1 Tab — Warm Gold / Butter Yellow highlight when active */}
        <button
          onClick={() => setActiveStep(1)}
          className={`flex items-start gap-3.5 p-4 rounded-3xl border text-left transition-all ${
            activeStep === 1
              ? 'bg-[#f7d070] border-[#ecd084] text-[#111113] shadow-sm'
              : 'bg-[#fdfaf7] border-[#e6d8ce] hover:border-[#dbcac0] text-[#716a65]'
          }`}
        >
          <div
            className={`w-8 h-8 rounded-2xl flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 1 ? 'bg-[#111113] text-[#f7d070]' : 'bg-[#f2e7de] text-[#716a65]'
            }`}
          >
            01
          </div>
          <div>
            <div className={`text-sm font-bold ${activeStep === 1 ? 'text-[#111113]' : 'text-[#38332f]'}`}>
              Step 01 — Business Knowledge
            </div>
            <div className={`text-xs mt-0.5 ${activeStep === 1 ? 'text-[#3d3625]' : 'text-[#716a65]'}`}>
              Company profile, offerings, pricing, terms & FAQs.
            </div>
          </div>
        </button>

        {/* Step 2 Tab — Soft Pastel Pink highlight when active */}
        <button
          onClick={() => setActiveStep(2)}
          className={`flex items-start gap-3.5 p-4 rounded-3xl border text-left transition-all ${
            activeStep === 2
              ? 'bg-[#f7c2d2] border-[#f4b3c7] text-[#111113] shadow-sm'
              : 'bg-[#fdfaf7] border-[#e6d8ce] hover:border-[#dbcac0] text-[#716a65]'
          }`}
        >
          <div
            className={`w-8 h-8 rounded-2xl flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 2 ? 'bg-[#111113] text-[#f7c2d2]' : 'bg-[#f2e7de] text-[#716a65]'
            }`}
          >
            02
          </div>
          <div>
            <div className={`text-sm font-bold ${activeStep === 2 ? 'text-[#111113]' : 'text-[#38332f]'}`}>
              Step 02 — AI Speaking & Behavior
            </div>
            <div className={`text-xs mt-0.5 ${activeStep === 2 ? 'text-[#442832]' : 'text-[#716a65]'}`}>
              Persona, greetings, rules, objection handling & objectives.
            </div>
          </div>
        </button>

        {/* Step 3 Tab — Sky Blue highlight when active */}
        <button
          onClick={() => setActiveStep(3)}
          className={`flex items-start gap-3.5 p-4 rounded-3xl border text-left transition-all ${
            activeStep === 3
              ? 'bg-[#cbe6f7] border-[#b2d9f2] text-[#111113] shadow-sm'
              : 'bg-[#fdfaf7] border-[#e6d8ce] hover:border-[#dbcac0] text-[#716a65]'
          }`}
        >
          <div
            className={`w-8 h-8 rounded-2xl flex items-center justify-center font-bold text-xs shrink-0 ${
              activeStep === 3 ? 'bg-[#111113] text-[#cbe6f7]' : 'bg-[#f2e7de] text-[#716a65]'
            }`}
          >
            03
          </div>
          <div>
            <div className={`text-sm font-bold ${activeStep === 3 ? 'text-[#111113]' : 'text-[#38332f]'}`}>
              Step 03 — Call Flow & Testing
            </div>
            <div className={`text-xs mt-0.5 ${activeStep === 3 ? 'text-[#1d3d52]' : 'text-[#716a65]'}`}>
              Stages, bookings, test simulator & deployment preview.
            </div>
          </div>
        </button>
      </div>

      {/* Main Content Area */}
      {loadingDetails ? (
        <div className="p-16 flex flex-col items-center justify-center text-[#716a65] gap-3 bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs">
          <Loader2 className="w-8 h-8 animate-spin text-[#111113]" />
          <span className="text-xs font-bold">Loading training knowledge...</span>
        </div>
      ) : (
        <div className="space-y-6">
          {/* STEP 01: BUSINESS KNOWLEDGE */}
          {activeStep === 1 && (
            <div className="space-y-6">
              {/* Basic Company Info */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#f7d070] text-[#111113] flex items-center justify-center">
                    <Building2 className="w-4 h-4" />
                  </div>
                  <span>Business Identity & Core Info</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">Business Name</label>
                    <input
                      type="text"
                      value={step1.business_name}
                      onChange={(e) => setStep1({ ...step1, business_name: e.target.value })}
                      placeholder="e.g. Skyline Heights Luxury Homes"
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">Industry</label>
                    <select
                      value={step1.industry}
                      onChange={(e) => setStep1({ ...step1, industry: e.target.value })}
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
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
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">Business Description</label>
                  <textarea
                    rows={3}
                    value={step1.description}
                    onChange={(e) => setStep1({ ...step1, description: e.target.value })}
                    placeholder="Describe your business background, reputation, key strengths and what you deliver..."
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                    Business Address & Locations
                  </label>
                  <input
                    type="text"
                    value={step1.address_locations}
                    onChange={(e) => setStep1({ ...step1, address_locations: e.target.value })}
                    placeholder="e.g. Financial District, Gachibowli, Hyderabad, Telangana 500032"
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                  />
                </div>

                {/* Working Hours Schedule */}
                <div className="pt-3 border-t border-[#eadfd8]">
                  <label className="block text-xs font-bold text-[#111113] mb-2.5 flex items-center gap-2">
                    <Clock className="w-4 h-4 text-[#716a65]" />
                    <span>Working Hours / Availability Schedule</span>
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                    <div>
                      <span className="text-[11px] font-semibold text-[#716a65] mb-1 block">Operating Days</span>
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
                        className="w-full px-3.5 py-2.5 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-semibold text-[#716a65] mb-1 block">Start Time</span>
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
                        className="w-full px-3.5 py-2.5 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-semibold text-[#716a65] mb-1 block">End Time</span>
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
                        className="w-full px-3.5 py-2.5 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                      />
                    </div>
                    <div>
                      <span className="text-[11px] font-semibold text-[#716a65] mb-1 block">Timezone</span>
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
                        className="w-full px-3.5 py-2.5 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Offerings & Products/Services */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                    <div className="w-7 h-7 rounded-xl bg-[#cbe6f7] text-[#111113] flex items-center justify-center">
                      <Package className="w-4 h-4" />
                    </div>
                    <span>Business Offerings & Pricing</span>
                  </div>

                  {/* Offering Type Selector — Black capsule look from image */}
                  <div className="flex items-center gap-1 bg-[#ece1d8] p-1 rounded-full text-xs">
                    {(['Products', 'Services', 'Both'] as const).map((type) => (
                      <button
                        key={type}
                        type="button"
                        onClick={() => setStep1({ ...step1, offerings_type: type })}
                        className={`px-4 py-1.5 rounded-full font-bold transition ${
                          step1.offerings_type === type
                            ? 'bg-[#111113] text-white shadow-xs'
                            : 'text-[#716a65] hover:text-[#111113]'
                        }`}
                      >
                        {type}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Repeatable Offerings */}
                <div className="space-y-4 pt-2">
                  {step1.offerings.map((offering, index) => (
                    <div
                      key={offering.id || index}
                      className="p-5 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] space-y-3.5 relative group"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-[#111113] px-3 py-1 rounded-full bg-[#fdfaf7] border border-[#e6d8ce]">
                          Offering #{index + 1} ({step1.offerings_type === 'Products' ? 'Product' : 'Service'})
                        </span>
                        {step1.offerings.length > 1 && (
                          <button
                            type="button"
                            onClick={() => removeOffering(index)}
                            className="text-[#8b827b] hover:text-rose-600 transition p-1"
                            title="Remove offering"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                        <div>
                          <label className="block text-[11px] font-bold text-[#554f4b] mb-1">Offering Name</label>
                          <input
                            type="text"
                            value={offering.name}
                            onChange={(e) => updateOffering(index, { name: e.target.value })}
                            placeholder="e.g. 3 BHK Luxury Sky Villa / Premium Advisory"
                            className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none font-medium"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-bold text-[#554f4b] mb-1">Price / Starting Price</label>
                          <input
                            type="text"
                            value={offering.price}
                            onChange={(e) => updateOffering(index, { price: e.target.value })}
                            placeholder="e.g. Starting at ₹1.45 Cr or ₹50,000 / month"
                            className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none font-medium"
                          />
                        </div>
                      </div>

                      <div>
                        <label className="block text-[11px] font-bold text-[#554f4b] mb-1">Offering Description</label>
                        <textarea
                          rows={2}
                          value={offering.description}
                          onChange={(e) => updateOffering(index, { description: e.target.value })}
                          placeholder="Key specifications, carpet area, inclusions, scope of service..."
                          className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none resize-none font-medium"
                        />
                      </div>

                      <div>
                        <label className="block text-[11px] font-bold text-[#554f4b] mb-1">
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
                          className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none font-medium"
                        />
                      </div>
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addOffering}
                    className="flex items-center gap-2 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-4 py-2 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another Offering</span>
                  </button>
                </div>
              </div>

              {/* Benefits, Terms & FAQs */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#f7c2d2] text-[#111113] flex items-center justify-center">
                    <HelpCircle className="w-4 h-4" />
                  </div>
                  <span>Customer Benefits, Terms & FAQs</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                      Benefits to Customers
                    </label>
                    <textarea
                      rows={3}
                      value={step1.benefits}
                      onChange={(e) => setStep1({ ...step1, benefits: e.target.value })}
                      placeholder="Why should customers choose your company? Prime location, high appreciation, zero brokerage, guaranteed ROI..."
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                      Terms and Conditions / Disclaimers
                    </label>
                    <textarea
                      rows={3}
                      value={step1.terms_conditions}
                      onChange={(e) => setStep1({ ...step1, terms_conditions: e.target.value })}
                      placeholder="e.g. Registration and GST extra. Prices subject to change without prior notice. Bank loan subject to eligibility..."
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                    />
                  </div>
                </div>

                {/* Repeatable FAQs */}
                <div className="space-y-3 pt-2">
                  <label className="block text-xs font-bold text-[#111113]">
                    FAQs and Approved Answers
                  </label>
                  {step1.faqs.map((faq, index) => (
                    <div
                      key={faq.id || index}
                      className="p-4 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] space-y-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <input
                          type="text"
                          value={faq.question}
                          onChange={(e) => updateFaq(index, { question: e.target.value })}
                          placeholder={`Question ${index + 1}: e.g. Is the project approved by HMDA/RERA?`}
                          className="w-full px-3.5 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none font-bold"
                        />
                        {step1.faqs.length > 1 && (
                          <button
                            type="button"
                            onClick={() => removeFaq(index)}
                            className="text-[#8b827b] hover:text-rose-600 p-1"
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
                        className="w-full px-3.5 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none resize-none font-medium"
                      />
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addFaq}
                    className="flex items-center gap-2 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-4 py-2 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another FAQ</span>
                  </button>
                </div>

                {/* Links & Knowledge Notes */}
                <div className="space-y-4 pt-4 border-t border-[#eadfd8]">
                  <div className="flex items-center gap-2 text-[#111113] font-bold text-xs">
                    <Link2 className="w-4 h-4" />
                    <span>Reference Links & Extra Knowledge Notes</span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <input
                      type="url"
                      value={step1.links.website}
                      onChange={(e) => setStep1({ ...step1, links: { ...step1.links, website: e.target.value } })}
                      placeholder="Website URL (https://...)"
                      className="px-3.5 py-2.5 rounded-xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                    />
                    <input
                      type="url"
                      value={step1.links.brochure}
                      onChange={(e) => setStep1({ ...step1, links: { ...step1.links, brochure: e.target.value } })}
                      placeholder="Brochure PDF URL"
                      className="px-3.5 py-2.5 rounded-xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                    />
                    <input
                      type="text"
                      value={step1.links.service_links}
                      onChange={(e) => setStep1({ ...step1, links: { ...step1.links, service_links: e.target.value } })}
                      placeholder="Additional service links"
                      className="px-3.5 py-2.5 rounded-xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                    />
                  </div>

                  <div className="p-4 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] space-y-2.5">
                    <div className="text-xs font-bold text-[#38332f]">Project Knowledge Notes ({knowledgeDocs.length})</div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                      <input
                        type="text"
                        value={newDocTitle}
                        onChange={(e) => setNewDocTitle(e.target.value)}
                        placeholder="Note title (e.g. Price Sheet Q4)"
                        className="px-3 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113]"
                      />
                      <input
                        type="text"
                        value={newDocContent}
                        onChange={(e) => setNewDocContent(e.target.value)}
                        placeholder="Key facts for the voice agent..."
                        className="md:col-span-2 px-3 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113]"
                      />
                    </div>
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={handleAddKnowledgeDoc}
                        disabled={addingDoc || !newDocTitle.trim() || !newDocContent.trim()}
                        className="text-xs font-bold px-3.5 py-1.5 rounded-full bg-[#111113] text-white disabled:opacity-50 cursor-pointer"
                      >
                        {addingDoc ? 'Adding...' : 'Add Knowledge Note'}
                      </button>
                    </div>
                    {knowledgeDocs.length > 0 && (
                      <div className="space-y-1.5 pt-1">
                        {knowledgeDocs.map((doc) => (
                          <div key={doc.id} className="flex items-start justify-between gap-2 bg-white rounded-xl px-3 py-2 border border-[#e6d8ce]">
                            <div className="min-w-0">
                              <div className="text-xs font-bold text-[#111113] truncate">{doc.title}</div>
                              <div className="text-[11px] text-[#716a65] line-clamp-2">{doc.content}</div>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleDeleteKnowledgeDoc(doc.id)}
                              className="text-[#8b827b] hover:text-rose-600 p-1 shrink-0 cursor-pointer"
                              title="Remove note"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

              </div>
            </div>
          )}

          {/* STEP 02: AI SPEAKING & BEHAVIOUR */}
          {activeStep === 2 && (
            <div className="space-y-6">
              {/* Persona & Calling Objective */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#f7c2d2] text-[#111113] flex items-center justify-center">
                    <Bot className="w-4 h-4" />
                  </div>
                  <span>Agent Identity & Calling Objective</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">AI Agent Name</label>
                    <input
                      type="text"
                      value={step2.agent_name}
                      onChange={(e) => setStep2({ ...step2, agent_name: e.target.value })}
                      placeholder="e.g. Tara / Priya / Rajesh"
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">Agent Role / Title</label>
                    <input
                      type="text"
                      value={step2.agent_role}
                      onChange={(e) => setStep2({ ...step2, agent_role: e.target.value })}
                      placeholder="e.g. Senior Property Advisor / Relationship Manager"
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">Primary Voice Language</label>
                    <select
                      value={agentLanguage}
                      onChange={(e) => setAgentLanguage(e.target.value)}
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                    >
                      {AGENT_LANGUAGES.map((lang) => (
                        <option key={lang} value={lang}>
                          {lang}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                    Primary Calling Objective
                  </label>
                  <select
                    value={step2.primary_objective}
                    onChange={(e) => setStep2({ ...step2, primary_objective: e.target.value })}
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-sm text-[#111113] focus:bg-white focus:border-[#111113] focus:outline-none transition font-medium"
                  >
                    {PRIMARY_OBJECTIVES.map((obj) => (
                      <option key={obj} value={obj}>
                        {obj}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                    Welcome / Introduction Message
                  </label>
                  <textarea
                    rows={2}
                    value={step2.welcome_message}
                    onChange={(e) => setStep2({ ...step2, welcome_message: e.target.value })}
                    placeholder="Hello! This is [Agent Name] calling from [Business Name] regarding your recent inquiry..."
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                  />
                  <span className="text-[11px] text-[#716a65] mt-1 block">
                    Use placeholders like [Business Name] and [Customer Name] to automatically format greetings.
                  </span>
                </div>
              </div>

              {/* Questions & Data Collection */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#cbe6f7] text-[#111113] flex items-center justify-center">
                    <Target className="w-4 h-4" />
                  </div>
                  <span>Qualification Questions & Information to Collect</span>
                </div>

                {/* Repeatable Questions AI Must Ask */}
                <div className="space-y-2.5">
                  <label className="block text-xs font-bold text-[#111113]">
                    Questions AI Must Ask During Call
                  </label>
                  {step2.questions_to_ask.map((q, idx) => (
                    <div key={idx} className="flex items-center gap-2">
                      <span className="text-xs text-[#716a65] font-mono font-bold w-5">{idx + 1}.</span>
                      <input
                        type="text"
                        value={q}
                        onChange={(e) => updateQuestion(idx, e.target.value)}
                        placeholder={`Question ${idx + 1}...`}
                        className="flex-1 px-4 py-2.5 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
                      />
                      {step2.questions_to_ask.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeQuestion(idx)}
                          className="text-[#8b827b] hover:text-rose-600 p-1"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                  <button
                    type="button"
                    onClick={addQuestion}
                    className="flex items-center gap-2 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-4 py-2 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Another Question</span>
                  </button>
                </div>

                {/* Customer Information to Collect (Tags) — Pills */}
                <div className="pt-3 border-t border-[#eadfd8]">
                  <label className="block text-xs font-bold text-[#111113] mb-2.5">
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
                          className={`px-4 py-2 rounded-full text-xs font-bold transition flex items-center gap-1.5 ${
                            selected
                              ? 'bg-[#111113] text-white shadow-xs'
                              : 'bg-[#f4ebe3] text-[#554f4b] hover:bg-[#ebdcd3]'
                          }`}
                        >
                          {selected ? <Check className="w-3 h-3 text-[#f7c2d2]" /> : <Plus className="w-3 h-3" />}
                          {field}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Rules, Guardrails & Objections */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#f7d070] text-[#111113] flex items-center justify-center">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <span>Rules, Guardrails & Objection Handling</span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                      Rules AI Must Follow
                    </label>
                    <textarea
                      rows={4}
                      value={step2.rules}
                      onChange={(e) => setStep2({ ...step2, rules: e.target.value })}
                      placeholder="e.g. Speak Telugu/English naturally. Be courteous. Always verify lead name..."
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none leading-relaxed transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-rose-800 mb-1.5">
                      Things AI Must NEVER Say or Do
                    </label>
                    <textarea
                      rows={4}
                      value={step2.never_say_or_do}
                      onChange={(e) => setStep2({ ...step2, never_say_or_do: e.target.value })}
                      placeholder="e.g. Never promise discounts not confirmed in knowledge base. Never discuss competitor flaws..."
                      className="w-full px-4 py-3 rounded-2xl bg-[#ffe4e6] border border-[#fecdd3] text-xs text-rose-950 placeholder:text-rose-400 focus:bg-white focus:border-rose-600 focus:outline-none resize-none leading-relaxed transition font-medium"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                      Unknown-Question Response
                    </label>
                    <textarea
                      rows={3}
                      value={step2.unknown_response}
                      onChange={(e) => setStep2({ ...step2, unknown_response: e.target.value })}
                      placeholder="What should the AI say if asked something outside the training data?"
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none leading-relaxed transition font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                      Objection Handling Instructions
                    </label>
                    <textarea
                      rows={3}
                      value={step2.objection_handling}
                      onChange={(e) => setStep2({ ...step2, objection_handling: e.target.value })}
                      placeholder="How to respond to: 'Price is too high', 'I am busy right now', 'I am just looking'..."
                      className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none leading-relaxed transition font-medium"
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
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 md:p-8 space-y-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-[#111113] font-bold text-sm">
                  <div className="w-7 h-7 rounded-xl bg-[#cbe6f7] text-[#111113] flex items-center justify-center">
                    <PhoneCall className="w-4 h-4" />
                  </div>
                  <span>Call Flow Stages & Automation Toggles</span>
                </div>

                <div>
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                    Call Opening Instructions
                  </label>
                  <textarea
                    rows={2}
                    value={step3.opening_instructions}
                    onChange={(e) => setStep3({ ...step3, opening_instructions: e.target.value })}
                    placeholder="Instructions for initial 15-30 seconds of call..."
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                  />
                </div>

                {/* Ordered Stages */}
                <div className="space-y-3 pt-2">
                  <label className="block text-xs font-bold text-[#111113]">
                    Conversation Stages (Ordered Flow)
                  </label>
                  {step3.stages.map((stg, idx) => (
                    <div
                      key={stg.id || idx}
                      className="p-4 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] flex flex-col md:flex-row md:items-center gap-3"
                    >
                      <div className="flex items-center gap-2 w-full md:w-1/3">
                        <span className="text-xs font-mono font-bold text-[#111113] px-2.5 py-1 bg-[#fdfaf7] border border-[#e6d8ce] rounded-full">
                          {idx + 1}
                        </span>
                        <input
                          type="text"
                          value={stg.name}
                          onChange={(e) => updateStage(idx, { name: e.target.value })}
                          placeholder="Stage Name"
                          className="w-full px-3 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] font-bold focus:border-[#111113] focus:outline-none"
                        />
                      </div>
                      <input
                        type="text"
                        value={stg.instruction}
                        onChange={(e) => updateStage(idx, { instruction: e.target.value })}
                        placeholder="Key goal and instructions for this conversation stage..."
                        className="flex-1 px-3.5 py-2 rounded-xl bg-white border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:border-[#111113] focus:outline-none font-medium"
                      />
                      {step3.stages.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeStage(idx)}
                          className="text-[#8b827b] hover:text-rose-600 p-1 self-end md:self-auto"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}

                  <button
                    type="button"
                    onClick={addStage}
                    className="flex items-center gap-2 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-4 py-2 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Next Conversation Stage</span>
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2">
                  <label className="flex items-center justify-between p-3.5 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] cursor-pointer">
                    <div>
                      <div className="text-xs font-bold text-[#111113]">Allow Booking Confirmations</div>
                      <div className="text-[11px] text-[#716a65]">Let AI confirm site visit or consultation time slots on calls</div>
                    </div>
                    <input
                      type="checkbox"
                      checked={step3.appointment_booking_enabled}
                      onChange={(e) => setStep3({ ...step3, appointment_booking_enabled: e.target.checked })}
                      className="w-4 h-4 accent-[#111113]"
                    />
                  </label>
                  <label className="flex items-center justify-between p-3.5 rounded-2xl bg-[#f6eee7] border border-[#e6d8ce] cursor-pointer">
                    <div>
                      <div className="text-xs font-bold text-[#111113]">Allow Callback Scheduling</div>
                      <div className="text-[11px] text-[#716a65]">Let AI book follow-up callbacks when caller requests another time</div>
                    </div>
                    <input
                      type="checkbox"
                      checked={step3.callback_scheduling_enabled}
                      onChange={(e) => setStep3({ ...step3, callback_scheduling_enabled: e.target.checked })}
                      className="w-4 h-4 accent-[#111113]"
                    />
                  </label>
                </div>

                <div>
                  <label className="block text-xs font-bold text-[#38332f] mb-1.5">
                    Call Closing Instructions
                  </label>
                  <textarea
                    rows={2}
                    value={step3.closing_instructions}
                    onChange={(e) => setStep3({ ...step3, closing_instructions: e.target.value })}
                    placeholder="Instructions for wrapping up conversation, confirmations, and polite sign-off..."
                    className="w-full px-4 py-3 rounded-2xl bg-[#f4ebe3] border border-transparent text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none resize-none transition font-medium"
                  />
                </div>
              </div>

              {/* AI Prompt Preview */}
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 space-y-4 shadow-xs">
                <div className="flex items-center justify-between border-b border-[#eadfd8] pb-3">
                  <div className="flex items-center gap-2 text-sm font-bold text-[#111113]">
                    <Sparkles className="w-4 h-4 text-[#111113]" />
                    <span>AI Prompt Preview</span>
                  </div>
                  <span className="text-[11px] text-[#111113] font-bold px-2.5 py-0.5 rounded-full bg-[#f7d070]">Live sync</span>
                </div>

                <div className="min-h-[350px]">
                  <textarea
                    readOnly
                    value={buildConceptText()}
                    rows={16}
                    className="w-full h-full p-4 rounded-2xl bg-[#111113] text-neutral-100 border border-neutral-800 text-[11px] font-mono leading-relaxed outline-none resize-none select-all shadow-inner"
                  />
                </div>

                <div className="pt-2 flex items-center justify-between text-xs text-[#716a65]">
                  <span className="font-medium">Synthesized from 3 steps</span>
                  <button
                    onClick={handlePublish}
                    disabled={publishing || saving}
                    className="text-[#111113] hover:underline font-bold flex items-center gap-1 transition cursor-pointer"
                  >
                    Publish to Voice Agent &rarr;
                  </button>
                </div>
              </div></div>
          )}
        </div>
      )}
    </div>
  );
};
