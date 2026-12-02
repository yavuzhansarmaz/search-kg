// Types mirroring golden_dataset/schemas.json and the backend OpenAPI shapes.
export type VectorStatus = "PENDING" | "ACTIVE" | string;
export interface ClientCreate { first_name: string; last_name: string; email: string; description?: string; social_links?: string[]; }
export interface Client { id: string; first_name: string; last_name: string; email: string; description: string; social_links: string[]; }
export interface ClientRead extends Client { vector_status: VectorStatus; }
export interface DocumentCreate { title: string; content: string; }
export type DocumentType = "utility_bill" | "identity_doc" | "address_proof" | "income_proof" | "other";
export interface Document { id: string; client_id: string; title: string; content: string; type: DocumentType; extracted_fields: Record<string, string>; summary: string; created_at: string; duplicate: boolean; }
export interface DocumentRead { id: string; client_id: string; title: string; type: DocumentType; summary: string; extracted_fields: Record<string, string>; created_at: string; vector_status: VectorStatus; }
interface SearchBase { kind: "client" | "document"; id: string; score: number; }
export interface ClientSearchResult extends SearchBase { kind: "client"; first_name: string; last_name: string; email: string; description: string; social_links: string[]; }
export interface DocumentSearchResult extends SearchBase { kind: "document"; client_id: string; client_name: string; title: string; type: DocumentType; summary: string; created_at: string; }
export type SearchResult = ClientSearchResult | DocumentSearchResult;
export interface ChatRequest { question: string; }
export interface ChatResponse { answer: string; sources: SearchResult[]; }
export interface ApiErrorBody { detail: string; existing_id?: string; }
export interface HealthResponse { status: string; neo4j: string; }
