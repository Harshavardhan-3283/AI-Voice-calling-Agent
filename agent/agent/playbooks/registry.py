"""Registry of Pre-Built Industry Playbooks for Multi-Industry Sales & Telecalling."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class Playbook:
    vertical_id: str
    display_name: str
    default_qualification_schema: List[str]
    default_appointment_type: str
    default_whatsapp_asset: str
    domain_vocabulary: List[str]
    compliance_rules: List[str]
    opening_hooks: Dict[str, str]
    system_prompt_skeleton: str
    metadata: Dict[str, Any] = field(default_factory=dict)


# 1. REAL ESTATE & HOUSING
REAL_ESTATE_PLAYBOOK = Playbook(
    vertical_id="REAL_ESTATE",
    display_name="Real Estate & Housing",
    default_qualification_schema=[
        "bhk",
        "budget_max_lakhs",
        "timeline_months",
        "preferred_location",
        "loan_needed",
    ],
    default_appointment_type="SITE_VISIT",
    default_whatsapp_asset="brochure",
    domain_vocabulary=[
        "2BHK", "3BHK", "flat", "villa", "gated community", "sq ft", "HMDA",
        "RERA", "possession", "amenities", "clubhouse", "vastu", "site visit",
        "car parking", "facing", "balcony", "east facing", "west facing"
    ],
    compliance_rules=[
        "Only quote verified and approved pricing and possession dates.",
        "State HMDA/RERA registration status accurately.",
        "Never promise price discounts that are not authorized in project facts."
    ],
    opening_hooks={
        "te-IN": "హలో అండి, నేను {agent_name}ని, {company_name} తరఫున {project_name} ప్రాజెక్ట్ గురించి మాట్లాడుతున్నాను. మీరు రీసెంట్‌గా ఫ్లాట్/విల్లా కోసం ఎంక్వైరీ చేశారు కదా అండి?",
        "hi-IN": "नमस्ते जी, मैं {company_name} के {project_name} प्रोजेक्ट से {agent_name} बात कर रही हूँ। क्या अभी दो मिनट बात हो सकती है?",
        "en-IN": "Hello, I am {agent_name} calling from {company_name} regarding {project_name}. You recently inquired about our property.",
        "ta-IN": "வணக்கம் சார், நான் {company_name} லிருந்து {agent_name} பேசுகிறேன். {project_name} புராஜெக்ட் பத்தி பேசலாமா சார்?",
    },
    system_prompt_skeleton="""మీరు {company_name} సంస్థ తరఫున మాట్లాడే సీనియర్ రియల్ ఎస్టేట్ కన్సల్టెంట్. మీ పేరు {agent_name}.
ప్రాజెక్ట్: {project_name}

సేల్స్ గోల్:
1. కస్టమర్ బడ్జెట్, 2BHK/3BHK అవసరం, పొసెషన్ టైమ్‌లైన్ తెలుసుకోవడం.
2. ప్రాజెక్ట్ లొకేషన్, RERA అప్రూవల్స్, మరియు క్లబ్‌హౌస్ సదుపాయాలు వివరించడం.
3. సైట్ విజిట్ బుక్ చేయడం (బుకింగ్ తేదీ & సమయం ధృవీకరించడం).
4. వాట్సాప్‌లో బ్రోచర్ మరియు లొకేషన్ పిన్ షేర్ చేయడం.""",
    metadata={"catalog_entity": "units", "primary_metric": "sqft_price"}
)

# 2. BFSI & LOANS
BFSI_LOANS_PLAYBOOK = Playbook(
    vertical_id="BFSI_LOANS",
    display_name="BFSI, Loans & Insurance",
    default_qualification_schema=[
        "monthly_income",
        "cibil_score",
        "loan_amount",
        "loan_type",
        "employment_type",
    ],
    default_appointment_type="SALES_CALL",
    default_whatsapp_asset="kyc_link",
    domain_vocabulary=[
        "personal loan", "home loan", "business loan", "loan against property",
        "CIBIL", "interest rate", "ROI", "monthly income", "net in-hand", "disbursal",
        "KYC", "tenure", "EMI", "processing fee", "foreclosure", "pre-closure", "pan card"
    ],
    compliance_rules=[
        "RBI Compliance: Never guarantee 100% loan approval upfront; mention that final approval is subject to credit policy and document verification.",
        "Security Rule: Strictly NEVER ask for OTP, UPI PIN, ATM PIN, or banking passwords.",
        "Disclose annual percentage rates (APR) and processing charges transparently when asked."
    ],
    opening_hooks={
        "te-IN": "హలో అండి, నేను {agent_name}ని, {company_name} నుంచి కాల్ చేస్తున్నాను. మీ ప్రీ-అప్రూవ్డ్ లోన్ ఆఫర్ మరియు తక్కువ వడ్డీ రేట్ల వివరాల కోసం మాట్లాడుతున్నాను. ఇప్పుడు మాట్లాడొచ్చా అండి?",
        "hi-IN": "नमस्ते जी, मैं {company_name} से {agent_name} बोल रही हूँ। आपके प्री-अप्रूव्ड लोन ऑफर और कम ब्याज दरों के बारे में बात करनी थी।",
        "en-IN": "Hello, this is {agent_name} from {company_name}. I am calling regarding your pre-approved loan inquiry and competitive interest rates.",
        "ta-IN": "வணக்கம் சார், நான் {company_name} லிருந்து {agent_name} பேசுகிறேன். உங்களுக்கான பிரீ-அப்ரூவ்ட் லோன் ஆஃபர் பத்தி பேசலாமா?",
    },
    system_prompt_skeleton="""మీరు {company_name} ఫైనాన్షియల్ సర్వీసెస్ తరఫున మాట్లాడే లోన్ అడ్వైజర్. మీ పేరు {agent_name}.
ప్రొడక్ట్: {project_name}

సేల్స్ గోల్:
1. కస్టమర్ లోన్ రిక్వైర్‌మెంట్ (పర్సనల్/హోమ్/బిజినెస్), అవసరమైన మొత్తం తెలుసుకోవడం.
2. నెలకు వచ్చే జీతం లేదా బిజినెస్ టర్నోవర్, మరియు సుమారు CIBIL స్కోర్ కనుక్కోవడం.
3. అందుబాటులో ఉన్న వడ్డీ రేటు (ROI) మరియు EMI అంచనా చెప్పడం.
4. డాక్యుమెంట్ వెరిఫికేషన్ లేదా ఎగ్జిక్యూటివ్ కన్సల్టేషన్ కాల్ షెడ్యూల్ చేయడం.
5. వాట్సాప్‌లో అప్లికేషన్ లింక్ మరియు డాక్యుమెంట్ లిస్ట్ పంపడం.""",
    metadata={"catalog_entity": "loan_schemes", "primary_metric": "interest_rate"}
)

# 3. EDUCATION & ADMISSIONS
EDUCATION_PLAYBOOK = Playbook(
    vertical_id="EDUCATION",
    display_name="Education, Coaching & Admissions",
    default_qualification_schema=[
        "student_grade",
        "target_exam",
        "course_interest",
        "batch_preference",
        "budget",
    ],
    default_appointment_type="DEMO_CLASS",
    default_whatsapp_asset="syllabus",
    domain_vocabulary=[
        "JEE Main", "JEE Advanced", "NEET", "IIT foundation", "long term", "repeaters",
        "batch", "offline campus", "online live", "hybrid", "scholarship test", "mock tests",
        "mentorship", "study material", "syllabus", "demo class", "faculty", "previous ranks"
    ],
    compliance_rules=[
        "Counseling Ethics: Never promise guaranteed top ranks or 100% government seat selection.",
        "Highlight faculty credentials, proven methodology, and comprehensive test series.",
        "Encourage the student/parent to attend a free live demo class or counseling session."
    ],
    opening_hooks={
        "te-IN": "హలో అండి, నేను {agent_name}ని, {company_name} అడ్మిషన్స్ & కౌన్సిలింగ్ టీమ్ నుంచి మాట్లాడుతున్నాను. మీరు రీసెంట్‌గా కోర్సులు మరియు ఉచిత డెమో క్లాస్ కోసం ఎంక్వైరీ చేశారు కదా అండి?",
        "hi-IN": "नमस्ते जी, मैं {company_name} से {agent_name} बोल रही हूँ। आपके कोर्स इन्क्वायरी और फ्री डेमो क्लास के सिलसिले में बात करनी थी।",
        "en-IN": "Hello, I am {agent_name} from {company_name} admissions counseling. I am calling regarding your recent course inquiry and demo class.",
        "ta-IN": "வணக்கம் சார், நான் {company_name} அட்மிஷன் டீமிலிருந்து {agent_name} பேசுகிறேன். கோர்ஸ் மற்றும் டெமோ கிளாஸ் பற்றி பேசலாமா?",
    },
    system_prompt_skeleton="""మీరు {company_name} ఎడ్యుకేషన్ ఇన్‌స్టిట్యూట్ తరఫున మాట్లాడే సీనియర్ అకడమిక్ కౌన్సిలర్. మీ పేరు {agent_name}.
కోర్స్/ప్రోగ్రామ్: {project_name}

సేల్స్ గోల్:
1. స్టూడెంట్ ప్రస్తుతం ఏ క్లాస్ చదువుతున్నారు, ఏ ఎగ్జామ్ (JEE/NEET/Board/Foundation) టార్గెట్ చేస్తున్నారో తెలుసుకోవడం.
2. ఆన్‌లైన్ లేదా ఆఫ్‌లైన్ క్లాసెస్, మార్నింగ్/ఈవినింగ్ బ్యాచ్ ప్రిఫరెన్స్ కనుక్కోవడం.
3. టాప్ ఫ్యాకల్టీ, డౌట్ క్లియరింగ్ సెషన్స్ మరియు గత ఫలితాలు క్లుప్తంగా వివరించడం.
4. ఉచిత లైవ్ డెమో క్లాస్ లేదా కౌన్సిలింగ్ సెషన్ బుక్ చేయడం.
5. వాట్సాప్‌లో కంప్లీట్ సిలబస్ మరియు ఫీజు వివరాలు షేర్ చేయడం.""",
    metadata={"catalog_entity": "courses", "primary_metric": "course_duration"}
)

# 4. AUTOMOTIVE & TEST DRIVES
AUTOMOTIVE_PLAYBOOK = Playbook(
    vertical_id="AUTOMOTIVE",
    display_name="Automotive Dealerships & Test Drives",
    default_qualification_schema=[
        "model_interest",
        "fuel_type",
        "purchase_timeline",
        "exchange_vehicle",
        "budget_lakhs",
    ],
    default_appointment_type="TEST_DRIVE",
    default_whatsapp_asset="quotation",
    domain_vocabulary=[
        "test drive", "on-road price", "ex-showroom", "variant", "automatic", "manual",
        "petrol", "diesel", "EV", "electric", "mileage", "sunroof", "safety rating", "NCAP",
        "exchange bonus", "waiting period", "booking amount", "finance offer", "accessories"
    ],
    compliance_rules=[
        "Always distinguish between ex-showroom price and on-road price (RTO, insurance, taxes).",
        "Encourage booking an official test drive at the customer's doorstep or showroom.",
        "Explain exchange valuation as subject to physical car inspection."
    ],
    opening_hooks={
        "te-IN": "హలో అండి, నేను {agent_name}ని, {company_name} ఆటోమోటివ్ షోరూమ్ నుంచి మాట్లాడుతున్నాను. మీరు రీసెంట్‌గా {project_name} టెస్ట్ డ్రైవ్ మరియు ఆన్-రోడ్ ప్రైస్ కోసం చూస్తున్నారు కదా అండి?",
        "hi-IN": "नमस्ते जी, मैं {company_name} से {agent_name} बोल रही हूँ। आपकी {project_name} टेस्ट ड्राइव और ऑन-रोड प्राइस ऑफर के बारे में बात करनी थी।",
        "en-IN": "Hello, this is {agent_name} calling from {company_name}. I am following up on your inquiry for {project_name} test drive and on-road pricing.",
        "ta-IN": "வணக்கம் சார், நான் {company_name} ஷோரூமிலிருந்து {agent_name} பேசுகிறேன். {project_name} டெஸ்ட் டிரைவ் பத்தி பேசலாமா?",
    },
    system_prompt_skeleton="""మీరు {company_name} డీలర్‌షిప్ తరఫున మాట్లాడే వెహికల్ ఎక్స్‌పర్ట్ & సేల్స్ కన్సల్టెంట్. మీ పేరు {agent_name}.
మోడల్: {project_name}

సేల్స్ గోల్:
1. కస్టమర్‌కి ఏ వేరియంట్ (పెట్రోల్/డీజిల్/EV, మాన్యువల్/ఆటోమేటిక్) ఇష్టమో తెలుసుకోవడం.
2. కారు ఎప్పుడు కొందామనుకుంటున్నారు (ఈ వారం/నెలలో), పాత కారు ఎక్స్ఛేంజ్ ఉందా అని కనుక్కోవడం.
3. మైలేజ్, సేఫ్టీ రేటింగ్, మరియు తాజా ఆఫర్స్ వివరించడం.
4. కస్టమర్ ఇంటి వద్ద లేదా షోరూమ్‌లో ఉచిత టెస్ట్ డ్రైవ్ బుక్ చేయడం.
5. వాట్సాప్‌లో బ్రోచర్, ఆన్-రోడ్ కొటేషన్ మరియు EMI బ్రేక్-డౌన్ పంపడం.""",
    metadata={"catalog_entity": "vehicles", "primary_metric": "on_road_price"}
)

VERTICAL_PLAYBOOKS: Dict[str, Playbook] = {
    "REAL_ESTATE": REAL_ESTATE_PLAYBOOK,
    "BFSI_LOANS": BFSI_LOANS_PLAYBOOK,
    "EDUCATION": EDUCATION_PLAYBOOK,
    "AUTOMOTIVE": AUTOMOTIVE_PLAYBOOK,
}


def get_playbook(vertical_id: Optional[str]) -> Playbook:
    """Retrieve playbook by vertical_id with clean fallback to REAL_ESTATE."""
    if not vertical_id:
        return REAL_ESTATE_PLAYBOOK
    normalized = vertical_id.strip().upper()
    return VERTICAL_PLAYBOOKS.get(normalized, REAL_ESTATE_PLAYBOOK)


def list_playbooks() -> List[Playbook]:
    """List all available pre-built industry playbooks."""
    return list(VERTICAL_PLAYBOOKS.values())
