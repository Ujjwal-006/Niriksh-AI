# Database Schema — PostgreSQL + pgvector

All primary keys use UUIDs (`UUID` type in PostgreSQL, string-compatible fallback in local SQLite test mode). Timestamps are UTC timezone-aware (`TIMESTAMP WITH TIME ZONE`).

## 1. Entity Relationship Overview

- **users** (`1 -> N`) **conversations** (as assigned `agent_id`)
- **conversations** (`1 -> N`) **messages**
- **conversations** (`1 -> 1`) **qa_evaluations**
- **kb_documents** (`1 -> N`) **kb_chunks** (with `vector(384)` embedding column for `pgvector`)
- **compliance_rules** (evaluated dynamically in real-time and post-conversation inside `qa_evaluations.rule_results`)
- **knowledge_gaps** (linked optionally to triggering `conversation_id` and resolving `resolved_document_id`)
- **system_settings** (key-value JSONB configuration for AI providers, voice STT mode, and thresholds)
- **audit_logs** (immutable security & operational audit trail across auth, RBAC, KB uploads, QA overrides, settings, and DB backups)

## 2. Table Definitions

### `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | User identifier |
| `email` | `VARCHAR(255)` | `UNIQUE, NOT NULL, INDEX` | Login email |
| `full_name` | `VARCHAR(255)` | `NOT NULL` | Display name |
| `hashed_password` | `VARCHAR(255)` | `NOT NULL` | PBKDF2-SHA256 / bcrypt hash |
| `role` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'agent'` | `agent`, `manager`, `admin` |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT true` | Account activation flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Last update timestamp |

### `conversations`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Conversation ID |
| `customer_name` | `VARCHAR(255)` | `NOT NULL` | Simulated or live customer name |
| `customer_tier` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'standard'` | `standard`, `premium`, `enterprise` |
| `channel` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'chat'` | `chat`, `voice`, `simulator` |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'active'` | `active`, `closed`, `escalated` |
| `agent_id` | `UUID` | `FK -> users.id, NULLABLE` | Assigned support agent |
| `detected_intent` | `VARCHAR(128)` | `NULLABLE` | Latest classified intent |
| `overall_sentiment` | `VARCHAR(32)` | `NULLABLE` | `positive`, `neutral`, `frustrated`, `angry` |
| `escalation_risk` | `FLOAT` | `NOT NULL, DEFAULT 0.0` | `0.0` to `1.0` |
| `metadata_json` | `JSONB` | `NOT NULL, DEFAULT '{}'` | Scenario metadata / audio source |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL` | Start time |
| `closed_at` | `TIMESTAMPTZ` | `NULLABLE` | Close time (triggers QA job) |

### `messages`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Message ID |
| `conversation_id` | `UUID` | `FK -> conversations.id, NOT NULL, INDEX` | Parent conversation |
| `sender_role` | `VARCHAR(32)` | `NOT NULL` | `customer`, `agent`, `system` |
| `content` | `TEXT` | `NOT NULL` | Message body |
| `intent` | `VARCHAR(128)` | `NULLABLE` | Turn-level intent |
| `sentiment` | `VARCHAR(32)` | `NULLABLE` | Turn-level sentiment |
| `sentiment_score` | `FLOAT` | `NULLABLE` | `-1.0` to `1.0` |
| `copilot_payload` | `JSONB` | `NULLABLE` | Citations & suggested reply shown to agent |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Turn timestamp |

### `kb_documents`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Document ID |
| `title` | `VARCHAR(255)` | `NOT NULL` | Policy/KB title |
| `category` | `VARCHAR(128)` | `NOT NULL, DEFAULT 'general'` | Category (`refunds`, `billing`, etc.) |
| `source_filename` | `VARCHAR(255)` | `NULLABLE` | Original uploaded filename |
| `content_type` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'text/markdown'` | MIME type |
| `raw_content` | `TEXT` | `NOT NULL` | Extracted full text |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'pending'` | `pending`, `indexed`, `failed` |
| `uploaded_by` | `UUID` | `FK -> users.id, NULLABLE` | Uploader user ID |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Upload timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Update timestamp |

### `kb_chunks`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Chunk ID |
| `document_id` | `UUID` | `FK -> kb_documents.id (CASCADE), NOT NULL, INDEX` | Parent document |
| `chunk_index` | `INTEGER` | `NOT NULL` | Sequential order |
| `content` | `TEXT` | `NOT NULL` | Chunk text |
| `token_count` | `INTEGER` | `NOT NULL, DEFAULT 0` | Approximate token length |
| `embedding` | `vector(384)` | `NULLABLE` | `pgvector` embedding (JSON/Text fallback in SQLite dev mode) |
| `metadata_json` | `JSONB` | `NOT NULL, DEFAULT '{}'` | Section headers, page numbers |

### `compliance_rules`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Rule ID |
| `name` | `VARCHAR(255)` | `NOT NULL` | Rule title |
| `description` | `TEXT` | `NOT NULL` | Detailed requirement |
| `category` | `VARCHAR(64)` | `NOT NULL` | `mandatory`, `forbidden`, `tone`, `policy` |
| `applies_to_intent` | `VARCHAR(128)` | `NULLABLE` | Optional intent filter (`NULL` = all) |
| `severity` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'medium'` | `low`, `medium`, `high`, `critical` |
| `weight` | `FLOAT` | `NOT NULL, DEFAULT 1.0` | Rubric weight |
| `detection_keywords` | `JSONB` | `NOT NULL, DEFAULT '[]'` | Rule hints / patterns |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT true` | Active status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Creation timestamp |

### `qa_evaluations`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | QA evaluation ID |
| `conversation_id` | `UUID` | `FK -> conversations.id, UNIQUE, NOT NULL` | Evaluated conversation |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'queued'` | `queued`, `processing`, `completed`, `failed` |
| `overall_score` | `FLOAT` | `NULLABLE` | `0.0` to `100.0` |
| `empathy_score` | `FLOAT` | `NULLABLE` | Rubric sub-score |
| `accuracy_score` | `FLOAT` | `NULLABLE` | Policy accuracy sub-score |
| `compliance_score` | `FLOAT` | `NULLABLE` | Compliance adherence sub-score |
| `resolution_score` | `FLOAT` | `NULLABLE` | Resolution completeness sub-score |
| `risk_level` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'low'` | `low`, `medium`, `high`, `critical` |
| `summary` | `TEXT` | `NULLABLE` | AI-generated QA summary |
| `rule_results` | `JSONB` | `NOT NULL, DEFAULT '[]'` | Per-rule pass/fail + evidence |
| `coaching_notes` | `JSONB` | `NOT NULL, DEFAULT '[]'` | Actionable feedback items |
| `provider_mode` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'unprocessed'` | Live LLM vs explicit dev fallback |
| `evaluated_at` | `TIMESTAMPTZ` | `NULLABLE` | Completion timestamp |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Queue timestamp |

### `knowledge_gaps`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Knowledge gap ID |
| `topic` | `VARCHAR(255)` | `NOT NULL` | Missing/low-confidence policy topic |
| `sample_query` | `TEXT` | `NOT NULL` | Customer/agent query that triggered gap |
| `occurrence_count` | `INTEGER` | `NOT NULL, DEFAULT 1` | Frequency counter |
| `avg_retrieval_confidence` | `FLOAT` | `NOT NULL, DEFAULT 0.0` | Retrieval similarity average |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'open'` | `open`, `drafted`, `resolved`, `dismissed` |
| `conversation_id` | `UUID` | `FK -> conversations.id, NULLABLE` | Example conversation |
| `resolved_document_id` | `UUID` | `FK -> kb_documents.id, NULLABLE` | Resolving KB doc |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | First observed |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Last observed |

### `system_settings`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `key` | `VARCHAR(128)` | `PK` | Setting key (e.g. `ai_provider_config`) |
| `value_json` | `JSONB` | `NOT NULL, DEFAULT '{}'` | Non-secret settings & thresholds |
| `updated_by` | `UUID` | `FK -> users.id, NULLABLE` | Last admin modifier |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Last update time |
