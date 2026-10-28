/**
 * Optional Firebase / Firestore client.
 * CRM primary data is PostgreSQL via the FastAPI backend.
 * Set VITE_USE_FIREBASE=true only if you intentionally re-enable Firestore mirrors.
 */
import { initializeApp, getApps, getApp, FirebaseApp } from 'firebase/app';
import { getAuth, signOut } from 'firebase/auth';
import {
  getFirestore,
  Firestore,
  collection,
  onSnapshot,
  query,
  orderBy,
  limit,
  Unsubscribe,
} from 'firebase/firestore';

const STORAGE_KEY = 'knp_firebase_web_config';
const USE_FIREBASE =
  String(import.meta.env.VITE_USE_FIREBASE || 'false').toLowerCase() === 'true';

const defaultConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || '',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || 'voice-agent-16078.firebaseapp.com',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || 'voice-agent-16078',
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || 'voice-agent-16078.appspot.com',
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '',
};

function readSavedConfig(): Record<string, string> | null {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved ? (JSON.parse(saved) as Record<string, string>) : null;
  } catch {
    return null;
  }
}

let app: FirebaseApp | null = null;
let db: Firestore | null = null;

export function isFirebaseEnabled(): boolean {
  return USE_FIREBASE;
}

export function getFirebaseClient(): { app: FirebaseApp; db: Firestore } | null {
  if (!USE_FIREBASE) return null;
  try {
    if (!getApps().length) {
      const cfg = { ...defaultConfig, ...(readSavedConfig() || {}) };
      if (!cfg.apiKey) return null;
      app = initializeApp(cfg);
    } else {
      app = getApp();
    }
    db = getFirestore(app);
    return { app, db };
  } catch (err) {
    console.warn('[Firebase] disabled / unavailable:', err);
    return null;
  }
}

export async function signOutFirebase(): Promise<void> {
  if (!USE_FIREBASE) return;
  try {
    const client = getFirebaseClient();
    if (!client) return;
    await signOut(getAuth(client.app));
  } catch {
    /* ignore */
  }
}

export function subscribeToFirestoreCalls(
  _orgId: string,
  _onData: (rows: unknown[]) => void,
  _onError?: (e: unknown) => void
): Unsubscribe | null {
  if (!USE_FIREBASE) return null;
  const client = getFirebaseClient();
  if (!client) return null;
  try {
    const q = query(collection(client.db, 'call_sessions'), orderBy('created_at', 'desc'), limit(100));
    return onSnapshot(
      q,
      (snap) => _onData(snap.docs.map((d) => ({ id: d.id, ...d.data() }))),
      (error) => {
        console.warn('[Firestore] Calls snapshot notice:', error);
        _onError?.(error);
      }
    );
  } catch (e) {
    console.warn('[Firestore] Calls listener error:', e);
    return null;
  }
}

export function subscribeToFirestoreLeads(
  _orgId: string,
  _onData: (rows: unknown[]) => void,
  _onError?: (e: unknown) => void
): Unsubscribe | null {
  if (!USE_FIREBASE) return null;
  const client = getFirebaseClient();
  if (!client) return null;
  try {
    const q = query(collection(client.db, 'leads'), orderBy('created_at', 'desc'), limit(100));
    return onSnapshot(
      q,
      (snap) => _onData(snap.docs.map((d) => ({ id: d.id, ...d.data() }))),
      (error) => {
        console.warn('[Firestore] Leads snapshot notice:', error);
        _onError?.(error);
      }
    );
  } catch (e) {
    console.warn('[Firestore] Leads listener error:', e);
    return null;
  }
}

export function subscribeToFirestoreAppointments(
  _orgId: string,
  _onData: (rows: unknown[]) => void,
  _onError?: (e: unknown) => void
): Unsubscribe | null {
  if (!USE_FIREBASE) return null;
  const client = getFirebaseClient();
  if (!client) return null;
  try {
    const q = query(collection(client.db, 'appointments'), orderBy('created_at', 'desc'), limit(100));
    return onSnapshot(
      q,
      (snap) => _onData(snap.docs.map((d) => ({ id: d.id, ...d.data() }))),
      (error) => {
        console.warn('[Firestore] Appointments snapshot notice:', error);
        _onError?.(error);
      }
    );
  } catch (e) {
    console.warn('[Firestore] Appointments listener error:', e);
    return null;
  }
}
