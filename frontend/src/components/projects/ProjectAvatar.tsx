import React from 'react';
import {
  Award,
  BookOpen,
  Briefcase,
  Building2,
  Car,
  Compass,
  Globe,
  GraduationCap,
  HeartPulse,
  Home,
  Key,
  Landmark,
  Layers,
  MapPin,
  Rocket,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Stethoscope,
  Store,
  Sun,
  Trees,
  TrendingUp,
  Wallet,
  Zap,
} from 'lucide-react';

export type ProjectAvatarId =
  | 'briefcase'
  | 'monogram'
  | 'building2'
  | 'home'
  | 'landmark'
  | 'trees'
  | 'compass'
  | 'map-pin'
  | 'key'
  | 'sparkles'
  | 'rocket'
  | 'globe'
  | 'layers'
  | 'heart-pulse'
  | 'stethoscope'
  | 'graduation-cap'
  | 'book-open'
  | 'wallet'
  | 'trending-up'
  | 'zap'
  | 'sun'
  | 'car'
  | 'shopping-bag'
  | 'store'
  | 'award'
  | 'shield-check';

interface AvatarMeta {
  id: ProjectAvatarId;
  label: string;
  Icon?: React.ComponentType<{ className?: string }>;
}

export const PROJECT_AVATAR_OPTIONS: Record<ProjectAvatarId, AvatarMeta> = {
  briefcase: { id: 'briefcase', label: 'Business', Icon: Briefcase },
  monogram: { id: 'monogram', label: 'Initials' },
  building2: { id: 'building2', label: 'Towers', Icon: Building2 },
  home: { id: 'home', label: 'Homes', Icon: Home },
  landmark: { id: 'landmark', label: 'Landmark', Icon: Landmark },
  trees: { id: 'trees', label: 'Green Park', Icon: Trees },
  compass: { id: 'compass', label: 'Estates', Icon: Compass },
  'map-pin': { id: 'map-pin', label: 'Location', Icon: MapPin },
  key: { id: 'key', label: 'Realty Key', Icon: Key },
  sparkles: { id: 'sparkles', label: 'Signature', Icon: Sparkles },
  rocket: { id: 'rocket', label: 'Launch', Icon: Rocket },
  globe: { id: 'globe', label: 'Global', Icon: Globe },
  layers: { id: 'layers', label: 'Suite', Icon: Layers },
  'heart-pulse': { id: 'heart-pulse', label: 'Healthcare', Icon: HeartPulse },
  stethoscope: { id: 'stethoscope', label: 'Clinic', Icon: Stethoscope },
  'graduation-cap': { id: 'graduation-cap', label: 'Academy', Icon: GraduationCap },
  'book-open': { id: 'book-open', label: 'Learning', Icon: BookOpen },
  wallet: { id: 'wallet', label: 'Finance', Icon: Wallet },
  'trending-up': { id: 'trending-up', label: 'Growth', Icon: TrendingUp },
  zap: { id: 'zap', label: 'Energy', Icon: Zap },
  sun: { id: 'sun', label: 'Solar', Icon: Sun },
  car: { id: 'car', label: 'Automotive', Icon: Car },
  'shopping-bag': { id: 'shopping-bag', label: 'Retail', Icon: ShoppingBag },
  store: { id: 'store', label: 'Storefront', Icon: Store },
  award: { id: 'award', label: 'Premier', Icon: Award },
  'shield-check': { id: 'shield-check', label: 'Trusted', Icon: ShieldCheck },
};

const KEYWORD_GROUPS: Array<{ pattern: RegExp; avatars: ProjectAvatarId[] }> = [
  {
    pattern:
      /tower|apart|flat|height|residenc|enclave|skyline|plaza|realty|estate|properti|infra|builder|construct|condo|urban|metro|crest/,
    avatars: ['building2', 'home', 'landmark', 'key', 'compass'],
  },
  {
    pattern:
      /villa|green|valley|garden|park|meadow|wood|lake|nature|eco|farm|plot|land|grove|hill|river|palm|oak|pine/,
    avatars: ['trees', 'home', 'sun', 'map-pin', 'compass'],
  },
  {
    pattern: /clinic|dental|hospit|health|care|med|pharma|well|physio|ortho|eye|cardio|diagnost|lab/,
    avatars: ['heart-pulse', 'stethoscope', 'shield-check', 'sparkles', 'award'],
  },
  {
    pattern: /school|academ|colleg|edu|institut|campus|coach|study|learn|tutor|train|class|uni|skill/,
    avatars: ['graduation-cap', 'book-open', 'award', 'sparkles', 'compass'],
  },
  {
    pattern: /loan|fin|capit|bank|wealth|invest|credit|insur|fund|tax|advis|asset|money|pay/,
    avatars: ['wallet', 'trending-up', 'landmark', 'shield-check', 'briefcase'],
  },
  {
    pattern: /solar|power|energ|volt|watt|sun|electr|ev\b|batter|grid|renew/,
    avatars: ['zap', 'sun', 'trending-up', 'shield-check', 'globe'],
  },
  {
    pattern: /auto|car|motor|drive|wheel|bike|fleet|garage|ride|dealer/,
    avatars: ['car', 'zap', 'compass', 'award', 'briefcase'],
  },
  {
    pattern: /shop|store|mart|mall|retail|fashion|boutiqu|cafe|hotel|resort|food|dine|kitchen|jewel|decor/,
    avatars: ['shopping-bag', 'store', 'sparkles', 'award', 'map-pin'],
  },
  {
    pattern: /tech|ai\b|saas|cloud|digit|studio|agenc|media|soft|app|web|cyber|data|consult|corp|group|ventur/,
    avatars: ['rocket', 'globe', 'sparkles', 'layers', 'briefcase'],
  },
];

const DEFAULT_FALLBACK: ProjectAvatarId[] = ['briefcase', 'monogram', 'building2', 'rocket', 'sparkles'];

/**
 * Always returns 5 distinct avatar suggestions tailored to the project name.
 */
export function suggestProjectAvatars(projectName: string): AvatarMeta[] {
  const clean = (projectName || '').trim().toLowerCase();
  const picked: ProjectAvatarId[] = [];
  const add = (id: ProjectAvatarId) => {
    if (!picked.includes(id)) picked.push(id);
  };

  if (clean) {
    for (const group of KEYWORD_GROUPS) {
      if (group.pattern.test(clean)) {
        for (const id of group.avatars) {
          if (picked.length < 4) add(id);
        }
      }
    }
    if (picked.length > 0) {
      // Include initials monogram as one of the 5 tailored suggestions
      add('monogram');
    }
  }

  for (const id of DEFAULT_FALLBACK) {
    if (picked.length >= 5) break;
    add(id);
  }
  // Ensure 5 items even if monogram already present
  for (const id of ['home', 'compass', 'award', 'layers'] as ProjectAvatarId[]) {
    if (picked.length >= 5) break;
    add(id);
  }

  return picked.slice(0, 5).map((id) => PROJECT_AVATAR_OPTIONS[id]);
}

export function resolveProjectAvatarId(avatar?: string | null, projectName?: string): ProjectAvatarId {
  const key = (avatar || '').trim() as ProjectAvatarId;
  if (key && key in PROJECT_AVATAR_OPTIONS) return key;
  return suggestProjectAvatars(projectName || '')[0].id;
}

export function projectMonogram(name?: string): string {
  const words = (name || '')
    .trim()
    .split(/[\s\-_&]+/)
    .filter(Boolean);
  if (words.length >= 2) {
    return `${words[0][0]}${words[1][0]}`.toUpperCase();
  }
  if (words.length === 1) {
    return words[0].slice(0, 2).toUpperCase();
  }
  return 'PR';
}

interface ProjectAvatarProps {
  avatar?: string | null;
  name?: string;
  color?: string | null;
  size?: 'xs' | 'sm' | 'md' | 'lg';
  className?: string;
}

const SIZE_CLASSES: Record<'xs' | 'sm' | 'md' | 'lg', { box: string; icon: string; text: string }> = {
  xs: { box: 'w-5 h-5 rounded-md', icon: 'w-3 h-3', text: 'text-[9px]' },
  sm: { box: 'w-7 h-7 rounded-lg', icon: 'w-3.5 h-3.5', text: 'text-[10px]' },
  md: { box: 'w-9 h-9 rounded-xl', icon: 'w-4 h-4', text: 'text-xs' },
  lg: { box: 'w-11 h-11 rounded-xl', icon: 'w-5 h-5', text: 'text-sm' },
};

export const ProjectAvatar: React.FC<ProjectAvatarProps> = ({
  avatar,
  name,
  color,
  size = 'md',
  className = '',
}) => {
  const resolved = resolveProjectAvatarId(avatar, name);
  const meta = PROJECT_AVATAR_OPTIONS[resolved];
  const dims = SIZE_CLASSES[size];
  const bg = color || '#059669';

  return (
    <span
      className={`${dims.box} inline-flex items-center justify-center text-white shrink-0 shadow-2xs select-none ${className}`}
      style={{ backgroundColor: bg }}
      title={name ? `${name} (${meta.label})` : meta.label}
    >
      {resolved === 'monogram' || !meta.Icon ? (
        <span className={`font-bold tracking-tight leading-none ${dims.text}`}>
          {projectMonogram(name)}
        </span>
      ) : (
        <meta.Icon className={dims.icon} />
      )}
    </span>
  );
};

export default ProjectAvatar;
