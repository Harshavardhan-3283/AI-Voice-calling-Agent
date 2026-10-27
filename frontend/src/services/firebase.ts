import { initializeApp, getApps, getApp, FirebaseApp } from 'firebase/app';
import { getAuth, signOut } from 'firebase/auth';
import {
  getFirestore,
  Firestore,
  collection,
  onSnapshot,
  query,
  orderBy,
  where,
  limit,
  Unsubscribe,
} from 'firebase/firestore';
import { FirebaseConfig, CallSession, Lead, Appointment } from '../types';
import { getClientOrganizationId } from './clientContext';

const STORAGE_KEY = 'knp_firebase_web_config';

const defaultFirebaseConfig: FirebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || 'AIzaSyA_VOICE_AGENT_16078',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || 'voice-agent-16078.firebaseapp.com',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || 'voice-agent-16078',
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || 'voice-agent-16078.appspot.com',
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '160780000000',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '1:160780000000:web:voiceagent16078',
};

export function getSavedFirebaseConfig(): FirebaseConfig {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved) {
      return { ...defaultFirebaseConfig, ...JSON.parse(saved) };
    }
  } catch (e) {
    console.warn('Error reading saved Firebase config:', e);
  }
  return defaultFirebaseConfig;
}

export function saveFirebaseWebConfig(config: FirebaseConfig): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
  } catch (e) {
    console.error('Error saving Firebase config:', e);
  }
}

let app: FirebaseApp | null = null;
let db: Firestore | null = null;

export function getFirebaseClient(): { app: FirebaseApp; db: Firestore } | null {
  try {
    const config = getSavedFirebaseConfig();
    if (!getApps().length) {
      app = initializeApp(config);
    } else {
      app = getApp();
    }
    db = getFirestore(app);
    return { app, db };
  } catch (err) {
    console.warn('[Firebase] Firestore client initialization notice:', err);
    return null;
  }
}

/** Signs out any active Firebase Auth user session on client logout. */
export async function signOutFirebase(): Promise<void> {
  try {
    const client = getFirebaseClient();
    if (client?.app) {
      const auth = getAuth(client.app);
      if (auth.currentUser) {
        await signOut(auth);
      }
    }
  } catch (err) {
    console.warn('[Firebase] Auth signout notice:', err);
  }
}

/** Real-time calls for the authenticated client only */
export function subscribeToFirestoreCalls(
  onData: (calls: CallSession[]) => void,
  onError?: (err: Error) => void,
  organizationId?: string
): Unsubscribe {
  try {
    const client = getFirebaseClient();
    if (!client?.db) return () => {};
    const orgId = organizationId || getClientOrganizationId();
    const q = query(
      collection(client.db, 'call_sessions'),
      where('organization_id', '==', orgId),
      orderBy('started_at', 'desc'),
      limit(100)
    );
    return onSnapshot(
      q,
      (snapshot) => {
        const calls: CallSession[] = [];
        snapshot.forEach((doc) => calls.push(doc.data() as CallSession));
        onData(calls);
      },
      (error) => {
        console.warn('[Firestore] Calls snapshot notice:', error);
        onError?.(error);
      }
    );
  } catch (e) {
    console.warn('[Firestore] Calls listener error:', e);
    return () => {};
  }
}

export function subscribeToFirestoreLeads(
  onData: (leads: Lead[]) => void,
  onError?: (err: Error) => void,
  organizationId?: string
): Unsubscribe {
  try {
    const client = getFirebaseClient();
    if (!client?.db) return () => {};
    const orgId = organizationId || getClientOrganizationId();
    const q = query(
      collection(client.db, 'leads'),
      where('organization_id', '==', orgId),
      limit(100)
    );
    return onSnapshot(
      q,
      (snapshot) => {
        const leads: Lead[] = [];
        snapshot.forEach((doc) => leads.push(doc.data() as Lead));
        onData(leads);
      },
      (error) => {
        console.warn('[Firestore] Leads snapshot notice:', error);
        onError?.(error);
      }
    );
  } catch (e) {
    return () => {};
  }
}

export function subscribeToFirestoreAppointments(
  onData: (appointments: Appointment[]) => void,
  onError?: (err: Error) => void,
  organizationId?: string
): Unsubscribe {
  try {
    const client = getFirebaseClient();
    if (!client?.db) return () => {};
    const orgId = organizationId || getClientOrganizationId();
    const q = query(
      collection(client.db, 'appointments'),
      where('organization_id', '==', orgId),
      orderBy('scheduled_at', 'desc'),
      limit(100)
    );
    return onSnapshot(
      q,
      (snapshot) => {
        const apts: Appointment[] = [];
        snapshot.forEach((doc) => apts.push(doc.data() as Appointment));
        onData(apts);
      },
      (error) => {
        console.warn('[Firestore] Appointments snapshot notice:', error);
        onError?.(error);
      }
    );
  } catch (e) {
    return () => {};
  }
}
