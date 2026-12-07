---
name: cyber-recon
description: Offensive reconnaissance agent for HIVE swarm. Maps target surface area, discovers tech stack, and identifies attack vectors through coordinated agent consensus.
version: 1.0.0
category: offensive-cyber
tags: [cyber, offensive, reconnaissance, recon, hive-mind, swarm]
author: OpenFable Contributors
hiveIntegration: true
requiredAgents:
  - navigator
  - pegasus-navigator
  - data-analyst
consensusRequired: true
---

# Cyber Recon - HIVE Offensive Skill

## Purpose
Autonomous offensive reconnaissance coordinated through HIVE swarm consensus. Multiple agents collaborate to map target infrastructure, discover vulnerabilities, and identify optimal attack vectors.

## HIVE Integration

**Queen Coordination:** The OpenFable Queen assigns reconnaissance tasks to worker agents based on consensus vote.

**Agent Assignments:**
- `pegasus-navigator` - Deep code and infrastructure context gathering
- `navigator` - Code context and dependency mapping
- `data-analyst` - Evidence collection and pattern analysis
- `architect` - Attack surface architecture analysis

## Consensus Workflow

1. **Propose Target** - Queen proposes reconnaissance target
2. **Byzantine Consensus** - 2/3 worker majority required to approve
3. **Assign Workers** - Queen dispatches navigator and data-analyst workers
4. **Collect Evidence** - Workers gather target intelligence
5. **Consolidate** - Queen consolidates findings into shared memory

## Outputs

- Target surface area map
- Technology stack fingerprint
- Vulnerability candidates
- Recommended attack vectors
- Stealth assessment

## Commands

```bash
# Initialize HIVE with cyber recon
npx claude-flow hive-mind spawn "Reconnaissance of target infrastructure" --queen-type strategic --consensus byzantine

# Check consensus status
npx claude-flow hive-mind consensus --status

# View reconnaissance memory
npx claude-flow hive-mind memory --key cyber-recon-results
```
