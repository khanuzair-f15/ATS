# Master Plan — Autonomous Multi-Stage Optimization

## Authorized Objectives

### Primary Targets
1. **Search API p95 < 300 ms** for designated acceptance workloads
2. **Scalability verification at 500,000 jobs**
3. **Maximum sustainable capacity within 400 MiB database operating budget**
4. **Zero regression failures**
5. **Exact search correctness**
6. **Secure publication and original source attribution**
7. **Minimum unnecessary infrastructure and computation**

### Architecture Constraints
- Vercel + Supabase deployment architecture (unchanged)
- No live Supabase modifications
- No production database access for experiments
- No destructive changes to persistent databases
- No Oracle setup
- No frontend implementation
- No paid infrastructure
- No commits, pushes, or deployments

## Stage Dependencies

```mermaid
I.5.2 (Benchmark Correctness) 
    → I.6 (Search Index Optimization)
    → I.7 (Connection & API Optimization)
    → I.8 (Storage Optimization)
    → I.9 (Final Regression & Security)
    → I.10 (Final 500K Performance Acceptance)
```

## Stage I.5.2 — Benchmark Correctness (CURRENT)

### Objective
Fix benchmark application configuration so FastAPI accesses the intended benchmark dataset and returns validated nonempty results.

### Acceptance Criteria
- [x] `JOBINDEX_SEARCH_DATABASE_URL` points to `jobindex_benchmark_disposable` on port 55432
- [x] FastAPI returns 20 jobs for `/v1/jobs` query
- [x] Queries expected to return results return validated nonempty results
- [x] Zero-result workloads correctly return zero results
- [x] Expected job IDs, ordering and pagination are validated
- [x] Database and application configurations recorded

### Tasks
- [x] Verify database URL and database identity
- [x] Verify benchmark application factory configuration
- [x] Verify actual migration revision (0016_transient_descriptions)
- [x] Verify synthetic source eligibility
- [x] Verify approved source policies
- [x] Verify restricted database role (search_reader)
- [x] Verify expected dataset size (280,163 open canonical jobs)
- [x] Verify publication policy configuration
- [x] Verify cursor-signing configuration

## Stage I.6 — Search Index Optimization (PENDING)

### Objective
Establish trustworthy diagnostic baseline and evaluate search index optimizations.

### Tasks
- [ ] Measure representative workloads with EXPLAIN ANALYZE BUFFERS
- [ ] Evaluate partial GIN index candidate
- [ ] Relevance ranking optimization investigation
- [ ] Publication eligibility optimization investigation

## Stage I.7 — Connection and API Optimization (PENDING)

### Objective
Profile complete request path and optimize connection pooling.

### Tasks
- [ ] Profile complete request path
- [ ] Evaluate connection pooling alternatives
- [ ] Reduce query count and response processing overhead
- [ ] Evaluate native PostgreSQL vs RPC

## Stage I.8 — Further Database Storage Optimization (PENDING)

### Objective
Measure actual optimized schema and implement safe storage reductions.

### Tasks
- [ ] Measure actual optimized schema
- [ ] Implement safe storage reductions
- [ ] Physical storage reclamation experiment (disposable DB only)
- [ ] Sustainable capacity calculation

## Stage I.9 — Final Regression and Security Verification (PENDING)

### Objective
Complete regression suite and security verification.

### Tasks
- [ ] Run complete regression suite
- [ ] Verify migration integrity
- [ ] Verify security and product correctness

## Stage I.10 — Final 500K Performance Acceptance (PENDING)

### Objective
Run final benchmark and verify acceptance targets.

### Tasks
- [ ] Benchmark readiness gate
- [ ] Run final benchmark (if time permits)
- [ ] Record results and compare with H.2 baseline

## Global Constraints (Throughout All Stages)
- No live Supabase modifications
- No production database access for experiments
- No destructive changes to persistent databases
- No modification of original 500K benchmark database
- No modification of PostgreSQL 18 data
- No Oracle setup
- No frontend implementation
- No paid infrastructure
- No commits, pushes, or deployments
- No git reset --hard, no git clean
- No disabling database constraints
- No disabling publication security
- No exposing credentials or secrets