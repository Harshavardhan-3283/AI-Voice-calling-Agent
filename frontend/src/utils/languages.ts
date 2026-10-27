export interface SupportedLanguage {
  code: string;
  name: string;
  nativeName: string;
  label: string;
  defaultVoice: string;
  availableVoices: { id: string; name: string; gender: 'Female' | 'Male' }[];
  defaultGreeting: string;
}

export const SUPPORTED_LANGUAGES: SupportedLanguage[] = [
  {
    code: 'te-IN',
    name: 'Telugu',
    nativeName: 'తెలుగు',
    label: 'Telugu (తెలుగు)',
    defaultVoice: 'te-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'te-IN-Standard-A (Natural Female)', name: 'te-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'te-IN-Standard-B (Natural Male)', name: 'te-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'te-IN-Wavenet-A (Conversational)', name: 'te-IN-Wavenet-A (Conversational Female)', gender: 'Female' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'roopa', name: 'Roopa (Warm Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'నమస్కారం! నేను Agent నుండి కాల్ చేస్తున్నాను. మీరు మా సేవల గురించి వివరాలు కోరారు, నేను మీకు ఎలా సహాయపడగలను?',
  },
  {
    code: 'hi-IN',
    name: 'Hindi',
    nativeName: 'हिन्दी',
    label: 'Hindi (हिन्दी)',
    defaultVoice: 'hi-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'hi-IN-Standard-A (Natural Female)', name: 'hi-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'hi-IN-Standard-B (Natural Male)', name: 'hi-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'priya', name: 'Priya (Warm Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'नमस्ते! मैं Agent से बात कर रही हूँ। आपने हमारी सेवाओं के बारे में जानकारी मांगी थी, मैं आपकी क्या सहायता कर सकती हूँ?',
  },
  {
    code: 'kn-IN',
    name: 'Kannada',
    nativeName: 'ಕನ್ನಡ',
    label: 'Kannada (ಕನ್ನಡ)',
    defaultVoice: 'kn-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'kn-IN-Standard-A (Natural Female)', name: 'kn-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'kn-IN-Standard-B (Natural Male)', name: 'kn-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'roopa', name: 'Roopa (Warm Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'ನಮಸ್ಕಾರ! ನಾನು Agent ನಿಂದ ಕರೆ ಮಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು ನಮ್ಮ ಸೇವೆಗಳ ಕುರಿತು ಮಾಹಿತಿ ಕೇಳಿದ್ದೀರಿ, ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?',
  },
  {
    code: 'ta-IN',
    name: 'Tamil',
    nativeName: 'தமிழ்',
    label: 'Tamil (தமிழ்)',
    defaultVoice: 'ta-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'ta-IN-Standard-A (Natural Female)', name: 'ta-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'ta-IN-Standard-B (Natural Male)', name: 'ta-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'வணக்கம்! நான் Agent இலிருந்து அழைக்கிறேன். எங்கள் சேவைகள் பற்றிய தகவல்களைக் கேட்டிருந்தீர்கள், நான் உங்களுக்கு எப்படி உதவ முடியும்?',
  },
  {
    code: 'ml-IN',
    name: 'Malayalam',
    nativeName: 'മലയാളം',
    label: 'Malayalam (മലയാളം)',
    defaultVoice: 'ml-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'ml-IN-Standard-A (Natural Female)', name: 'ml-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'ml-IN-Standard-B (Natural Male)', name: 'ml-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'നമസ്കാരം! ഞാൻ Agent-ൽ നിന്നാണ് വിളിക്കുന്നത്. ഞങ്ങളുടെ സേവനങ്ങളെക്കുറിച്ച് നിങ്ങൾ വിവരങ്ങൾ ആവശ്യപ്പെട്ടിരുന്നു, ഞാൻ എങ്ങനെ സഹായിക്കണം?',
  },
  {
    code: 'mr-IN',
    name: 'Marathi',
    nativeName: 'मराठी',
    label: 'Marathi (मराठी)',
    defaultVoice: 'mr-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'mr-IN-Standard-A (Natural Female)', name: 'mr-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'mr-IN-Standard-B (Natural Male)', name: 'mr-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'नमस्कार! मी Agent मधून कॉल करत आहे. आपण आमच्या सेवांबद्दल माहिती मागितली होती, मी आपणास कशी मदत करू शकते?',
  },
  {
    code: 'bn-IN',
    name: 'Bengali',
    nativeName: 'বাংলা',
    label: 'Bengali (বাংলা)',
    defaultVoice: 'bn-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'bn-IN-Standard-A (Natural Female)', name: 'bn-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'bn-IN-Standard-B (Natural Male)', name: 'bn-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'নমস্কার! আমি Agent থেকে কল করছি। আপনি আমাদের পরিষেবা সম্পর্কে তথ্য চেয়েছিলেন, আমি আপনাকে কীভাবে সাহায্য করতে পারি?',
  },
  {
    code: 'gu-IN',
    name: 'Gujarati',
    nativeName: 'ગુજરાતી',
    label: 'Gujarati (ગુજરાતી)',
    defaultVoice: 'gu-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'gu-IN-Standard-A (Natural Female)', name: 'gu-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'gu-IN-Standard-B (Natural Male)', name: 'gu-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'નમસ્તે! હું Agent માંથી વાત કરી રહ્યો છું. તમે અમારી સેવાઓ વિશે વિગત માંગી હતી, હું તમને કેવી રીતે મદદ કરી શકું?',
  },
  {
    code: 'pa-IN',
    name: 'Punjabi',
    nativeName: 'ਪੰਜਾਬੀ',
    label: 'Punjabi (ਪੰਜਾਬੀ)',
    defaultVoice: 'pa-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'pa-IN-Standard-A (Natural Female)', name: 'pa-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'pa-IN-Standard-B (Natural Male)', name: 'pa-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ! ਮੈਂ Agent ਤੋਂ ਕਾਲ ਕਰ ਰਿਹਾ ਹਾਂ। ਤੁਸੀਂ ਸਾਡੀਆਂ ਸੇਵਾਵਾਂ ਬਾਰੇ ਪੁੱਛਿਆ ਸੀ, ਮੈਂ ਤੁਹਾਡੀ ਕੀ ਮਦਦ ਕਰ ਸਕਦਾ ਹਾਂ?',
  },
  {
    code: 'od-IN',
    name: 'Odia',
    nativeName: 'ଓଡ଼ିଆ',
    label: 'Odia (ଓଡ଼ିଆ)',
    defaultVoice: 'od-IN-Standard-A (Natural Female)',
    availableVoices: [
      { id: 'od-IN-Standard-A (Natural Female)', name: 'od-IN-Standard-A (Natural Female)', gender: 'Female' },
      { id: 'od-IN-Standard-B (Natural Male)', name: 'od-IN-Standard-B (Natural Male)', gender: 'Male' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'ନମସ୍କାର! ମୁଁ Agent ରୁ କଲ୍ କରୁଛି। ଆପଣ ଆମ ସେବା ବିଷୟରେ ଜାଣିବାକୁ ଚାହିଁଥିଲେ, ମୁଁ ଆପଣଙ୍କୁ କିପରି ସାହାଯ୍ୟ କରିପାରିବି?',
  },
  {
    code: 'en-IN',
    name: 'English',
    nativeName: 'English (India)',
    label: 'English (Indian)',
    defaultVoice: 'en-IN-Standard-A (Female)',
    availableVoices: [
      { id: 'en-IN-Standard-A (Female)', name: 'en-IN-Standard-A (Female)', gender: 'Female' },
      { id: 'en-IN-Standard-B (Male)', name: 'en-IN-Standard-B (Male)', gender: 'Male' },
      { id: 'kavitha', name: 'Kavitha (Conversational Female)', gender: 'Female' },
      { id: 'shreya', name: 'Shreya (Expressive Female)', gender: 'Female' },
      { id: 'aditya', name: 'Aditya (Professional Male)', gender: 'Male' },
    ],
    defaultGreeting: 'Hello! I am calling from Agent. You requested details about our services, how can I help you today?',
  },
];

export function findLanguage(val?: string): SupportedLanguage {
  if (!val) return SUPPORTED_LANGUAGES[0];
  const normalized = val.trim().toLowerCase();
  const match = SUPPORTED_LANGUAGES.find(
    (l) =>
      l.code.toLowerCase() === normalized ||
      l.name.toLowerCase() === normalized ||
      l.label.toLowerCase() === normalized ||
      l.nativeName.toLowerCase() === normalized ||
      normalized.includes(l.name.toLowerCase()) ||
      normalized.includes(l.code.toLowerCase())
  );
  return match || SUPPORTED_LANGUAGES[0];
}

export function getLanguageCode(val?: string): string {
  return findLanguage(val).code;
}

export function getLanguageLabel(codeOrName?: string): string {
  return findLanguage(codeOrName).label;
}
