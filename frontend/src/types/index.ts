export interface PaperListItem {
  id: number;
  title: string;
  authors: string | null;
  filename: string;
  status: string;
  summary: string | null;
  tags: string[];
  doi: string | null;
  sourceUrl: string | null;
  publishedAt: string | null;
  createdAt: string;
}

export interface PaperSummary extends PaperListItem {
  pageCount: number | null;
  notes: string | null;
}

export interface PaperUpdateRequest {
  title: string;
  authors: string | null;
  doi: string | null;
  sourceUrl: string | null;
  publishedAt: string | null;
  summary: string | null;
  notes: string | null;
  tags: string[];
}

export interface EvidenceChunk {
  citeIndex?: number;
  chunkId: number;
  rawChunkId?: string;
  paperId: number;
  paperTitle: string;
  chunkIndex: number;
  pageNum?: number;
  section?: string;
  sectionRole?: string;
  highlightProbe?: string;
  content: string;
  similarity: number;
}

export interface SemanticSearchRequest {
  query: string;
  paperId?: number | null;
  limit?: number;
  excludeIntro?: boolean;
}

export interface SemanticSearchResponse {
  query: string;
  paperId: number | null;
  evidence: EvidenceChunk[];
}

export interface AgentStep {
  stage?: string;
  title?: string;
  label?: string;
  detail: string;
}

export interface ChatTraceMeta {
  traceId: string;
  latencyMs: Record<string, number>;
  promptTokens: number;
  completionTokens: number;
  cacheHitTokens: number;
  estimatedCostCny: number;
  cacheHits: number;
  faithfulnessStatus: string;
  activeSkill?: string | null;
  toolArtifactsCount?: number;
  recalledMemoriesCount?: number;
}

export interface PaperAsset {
  asset_id: string;
  doc_id: string;
  asset_type: 'figure' | 'table';
  label: string;
  caption: string;
  page_num: number;
  file_path: string;
  fileUrl: string | null;
  markdown_content: string;
  vlm_summary: string;
}

export interface SystemCapabilities {
  status: string;
  schemaVersion: number;
  llmMode: string;
  llmCacheEnabled: boolean;
  cuda: { cuda_available?: boolean; available?: boolean; device?: string; device_name?: string; free_mb?: number; total_mb?: number };
  packages: Record<string, boolean>;
  storage: {
    papers: number;
    parents: number;
    searchableChunks: number;
    ftsRows: number;
    vectorBackend?: string;
    vectorCount?: number;
    qdrantVectors: number;
    qdrantMode: string;
    assets: number;
    profiles: number;
    citations: number;
  };
}

export interface SystemTracesResponse {
  summary: {
    count: number;
    p50_ms: number;
    p95_ms: number;
    cache_hit_rate: number;
    total_cost_cny: number;
  };
  traces: Array<{
    trace_id: string;
    query: string;
    intent: string;
    ranking_pressure: string;
    prompt_tokens: number;
    completion_tokens: number;
    cache_hit_tokens: number;
    estimated_cost_cny: number;
    faithfulness_status: string;
    latency_ms: Record<string, number>;
    created_at: string;
  }>;
}

export interface IngestJobEvent {
  job_id: string;
  filename: string;
  status: string;
  stage: string;
  progress: number;
  doc_id?: string;
  paper_id?: number;
  error?: string;
}

export interface TraceableChatRequest {
  message: string;
  paperId?: number | null;
  scope: 'paper' | 'library';
  sessionId?: number | null;
  excludeIntro?: boolean;
  category?: string;
  surveyMode?: boolean;
  workingPaperIds?: number[];
}

export interface TraceableChatResponse {
  answer: string;
  evidence: EvidenceChunk[];
  steps?: AgentStep[];
  trace?: ChatTraceMeta;
}

export interface TraceableChatStreamEvent {
  type: 'step' | 'answer' | 'evidence' | 'done';
  content: string;
  evidence: EvidenceChunk[];
  step?: AgentStep;
  trace?: ChatTraceMeta;
}

export interface ChatRequest {
  message: string;
  paperId?: number | null;
  sessionId?: number | null;
  excludeIntro?: boolean;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
  isStreaming?: boolean;
  evidence?: EvidenceChunk[];
  steps?: AgentStep[];
  trace?: ChatTraceMeta;
}

export interface ChatSession {
  id: number;
  title: string;
  scope: 'paper' | 'library';
  paperId: number | null;
  createdAt: string;
  updatedAt: string;
}

export interface ChatSessionCreateRequest {
  title?: string | null;
  scope: 'paper' | 'library';
  paperId?: number | null;
}

export interface ChatMessageResponse {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  evidenceJson: string | null;
  stepsJson?: string | null;
  messageOrder: number;
  createdAt: string;
}

export type CitationStyle = 'gbt7714' | 'apa' | 'ieee';

export type WritingLength = 'short' | 'standard' | 'detailed';

export type WritingType = 'literature-review' | 'research-background';

export interface WritingRequest {
  topic: string;
  paperIds?: number[];
  scope: 'library' | 'selected';
  writingType: WritingType;
  language: 'zh' | 'en';
  length: WritingLength;
  citationStyle: CitationStyle;
  outline?: string | null;
  draft?: string | null;
  excludeIntro?: boolean;
  references?: ReferenceItem[];
  evidence?: WritingEvidence[];
}

export interface WritingEvidence {
  index: number;
  chunkId: number;
  rawChunkId?: string;
  paperId: number;
  paperTitle: string;
  chunkIndex: number;
  pageNum?: number;
  section?: string;
  sectionRole?: string;
  highlightProbe?: string;
  content: string;
  similarity: number;
}

export interface ReferenceItem {
  index: number;
  paperId: number;
  title: string;
  authors: string;
  year: string;
  doi: string | null;
  sourceUrl: string | null;
  formatted: string;
}

export interface WritingResponse {
  topic: string;
  outline: string;
  draft: string;
  references: ReferenceItem[];
  evidence: WritingEvidence[];
  exportMarkdown: string;
  exportLatex: string;
}

export interface WritingVersionResponse {
  id: number;
  topic: string;
  versionNumber: number;
  createdAt: string;
}

export interface WritingVersionFull extends WritingVersionResponse {
  outline: string;
  draft: string;
  references: ReferenceItem[];
}

export interface MatrixColumn {
  key: string;
  label: string;
  query: string;
}

export interface MatrixCellCitation {
  paperId: number;
  pageNum: number;
  pageLabel: string;
  sectionRole: string;
  text: string;
  highlightProbe: string;
  rawChunkId?: string;
}

export interface MatrixCell {
  summary: string;
  citation: MatrixCellCitation | null;
}

export interface MatrixRow {
  paperId: number;
  docId: string;
  shortLabel: string;
  title: string;
  journal: string;
  categoryLabel: string;
  doi: string;
  cells: Record<string, MatrixCell>;
}

export interface MatrixResponse {
  columns: MatrixColumn[];
  rows: MatrixRow[];
  markdown: string;
  csvText: string;
}

export interface AuditCitation {
  paperId: number;
  shortLabel: string;
  title: string;
  pageNum: number;
  pageLabel: string;
  section: string;
  sectionRole: string;
  text: string;
  rawChunkId?: string;
  similarity: number;
}

export interface AuditSentence {
  index: number;
  sentence: string;
  status: 'supported_own' | 'secondary_cite_risk' | 'weak_evidence';
  verdict: string;
  citations: AuditCitation[];
}

export interface AuditExtraPaper {
  paperId: number;
  shortLabel: string;
  title: string;
  pageNum?: number;
  pageLabel: string;
  sectionRole: string;
  text?: string;
  score: number;
}

export interface AuditResponse {
  summary: {
    totalSentences: number;
    supportedOwn: number;
    secondaryCiteRisk: number;
    weakEvidence: number;
  };
  sentences: AuditSentence[];
  recommendedExtraPapers: AuditExtraPaper[];
}

export interface AuditDeepCheckItem {
  index: number;
  factStatus: 'entailed' | 'contradicted' | 'unverified';
  factDetail: string;
}

export interface AuditDeepCheckResponse {
  results: AuditDeepCheckItem[];
}

export interface FeedbackSummary {
  total: number;
  up: number;
  down: number;
  byReason: Record<string, number>;
}

export interface PaperStats {
  totalPapers: number;
  readyPapers: number;
  processingPapers: number;
  errorPapers: number;
  totalTags: number;
  uniqueTags: number;
  totalChunks: number;
  totalChatSessions: number;
  totalChatMessages: number;
  feedbackSummary?: FeedbackSummary;
}

// ── Session Memory ──

export interface MemoryEntry {
  id: number;
  scope: string;
  memoryType: string;
  content: string;
  importance: number;
  confidence: number;
  updatedAt: string;
}

export interface SessionMemoryResponse {
  sessionId: number;
  rollingSummary: string;
  stateJson: string;
  longTermMemories: MemoryEntry[];
  recentMessageCount: number;
}
