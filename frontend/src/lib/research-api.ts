export interface ResearchInput {
  name: string;
  location: string;
  category: string;
  source_url: string;
  observed_on: string;
  observation: string;
  proposed_service: string;
  benefit_hypothesis: string;
  contact_page_url: string | null;
  reviewed_public_business_record: boolean;
}

export interface ResearchCandidate extends ResearchInput {
  id: string;
  created_at: string;
  revision: number;
  status: 'needs_review';
}

interface ResearchPage {
  candidates: ResearchCandidate[];
  total: number;
  nextCursor: string | null;
}

export const researchLabels: Record<keyof ResearchInput, string> = {
  name: 'Business name',
  location: 'Location / branch',
  category: 'Category',
  source_url: 'Public evidence page',
  observed_on: 'Observation date',
  observation: 'Observed problem or gap',
  proposed_service: 'Proposed service',
  benefit_hypothesis: 'Potential business benefit',
  contact_page_url: 'Public business contact page',
  reviewed_public_business_record: 'Public business review',
};

function isLoopback(host: string): boolean {
  return ['localhost', '127.0.0.1', '[::1]'].includes(host);
}

export function localResearchBase(configured: string, pageOrigin: string): string {
  const base = new URL(configured);
  const page = new URL(pageOrigin);
  if (![base, page].every(url => ['http:', 'https:'].includes(url.protocol) && isLoopback(url.hostname)
      && !url.username && !url.password) || base.search || base.hash || !/^\/api\/v1\/?$/.test(base.pathname)) {
    throw new Error('Research is local-only. Open the dashboard and API on loopback addresses.');
  }
  return base.origin + '/api/v1';
}

function endpoint(): string {
  if (typeof window === 'undefined') throw new Error('Open the local dashboard to access research.');
  return localResearchBase(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1', window.location.origin)
    + '/research-candidates';
}

function errorMessage(status: number, data: unknown, correction: boolean): string {
  if (status === 409 && correction) return 'Correction conflict. Nothing was overwritten. Refresh research, discard this draft and open the current revision before making another correction.';
  if (status === 404 && correction) return 'This research candidate no longer exists. Nothing was overwritten.';
  if (status === 409) return 'A record already exists for this business and location with different research. Nothing was overwritten. Check the existing candidate before changing your input.';
  if (status === 403) return 'Research is local-only. Check your dashboard and API addresses.';
  if (status === 422 && data && typeof data === 'object' && 'detail' in data && Array.isArray(data.detail)) {
    const problems = data.detail.map(item => {
      const field = Array.isArray(item?.loc) ? item.loc[item.loc.length - 1] : '';
      const label = Object.prototype.hasOwnProperty.call(researchLabels, field)
        ? researchLabels[field as keyof ResearchInput] : 'Input';
      return typeof item?.msg === 'string' ? label + ': ' + item.msg : label + ': invalid value';
    });
    return problems.join('; ') || 'Check the required research fields.';
  }
  return 'Local research request failed (HTTP ' + status + '). No successful save was confirmed.';
}

function candidate(value: unknown): ResearchCandidate {
  if (!value || typeof value !== 'object') throw new Error('Invalid research response. No successful save was confirmed.');
  const record = value as Partial<ResearchCandidate>;
  const texts = ['id', 'created_at', 'name', 'location', 'category', 'source_url', 'observed_on',
    'observation', 'proposed_service', 'benefit_hypothesis'] as const;
  if (!texts.every(field => typeof record[field] === 'string' && record[field]!.length > 0)
    || (record.contact_page_url !== null && typeof record.contact_page_url !== 'string')
    || typeof record.revision !== 'number' || !Number.isSafeInteger(record.revision) || record.revision < 1
    || record.reviewed_public_business_record !== true || record.status !== 'needs_review') {
    throw new Error('Invalid research response. No successful save was confirmed.');
  }
  return record as ResearchCandidate;
}

async function request(options: RequestInit = {}, candidateId?: string, cursor?: string): Promise<{ status: number; data: unknown }> {
  const url = endpoint() + (candidateId ? "/" + encodeURIComponent(candidateId) : "")
    + (cursor ? "?" + new URLSearchParams({ cursor }).toString() : "");
  let response: Response;
  try {
    response = await fetch(url, {
      ...options, credentials: 'omit', redirect: 'error', cache: 'no-store', referrerPolicy: 'no-referrer',
    });
  } catch {
    throw new Error('Local research API unavailable. Check the connection; no successful save was confirmed.');
  }
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (cursor && response.status === 404) {
      throw new Error('This place in the queue is no longer available. Refresh research to start with the newest records.');
    }
    throw new Error(errorMessage(response.status, data, Boolean(candidateId)));
  }
  return { status: response.status, data };
}

export const researchApi = {
  async list(cursor?: string): Promise<ResearchPage> {
    const { data } = await request({}, undefined, cursor);
    if (!data || typeof data !== 'object' || !('candidates' in data) || !Array.isArray(data.candidates)
      || !('total' in data) || typeof data.total !== 'number' || !Number.isSafeInteger(data.total)
      || data.total < data.candidates.length || !('next_cursor' in data)) {
      throw new Error('Invalid research list response.');
    }
    const candidates = data.candidates.map(candidate);
    const nextCursor = data.next_cursor;
    if (new Set(candidates.map(record => record.id)).size !== candidates.length
      || (nextCursor !== null && (typeof nextCursor !== 'string'
        || nextCursor !== candidates[candidates.length - 1]?.id || nextCursor === cursor))) {
      throw new Error('Invalid research continuation. Your loaded records were kept.');
    }
    return { candidates, total: data.total, nextCursor };
  },
  async save(input: ResearchInput): Promise<{ candidate: ResearchCandidate; created: boolean }> {
    const { data, status } = await request({
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input),
    });
    if (status !== 200 && status !== 201) throw new Error('Unexpected local research response. No successful save was confirmed.');
    return { candidate: candidate(data), created: status === 201 };
  },
  async correct(id: string, expectedRevision: number, input: ResearchInput): Promise<ResearchCandidate> {
    const { data, status } = await request({
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...input, expected_revision: expectedRevision }),
    }, id);
    const result = candidate(data);
    if (status !== 200 || result.id !== id || result.revision !== expectedRevision + 1) {
      throw new Error('Unexpected correction response. No successful save was confirmed.');
    }
    return result;
  },
};
