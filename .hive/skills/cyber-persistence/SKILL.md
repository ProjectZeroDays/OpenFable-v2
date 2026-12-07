---
name: cyber-persistence
description: Post-exploitation persistence agent for HIVE swarm. Establishes and maintains access through consensus-approved persistence mechanisms.
version: 1.0.0
category: offensive-cyber
tags: [cyber, offensive, persistence, post-exploitation, hive-mind, swarm]
author: OpenFable Contributors
hiveIntegration: true
requiredAgents:
  - pegasus-editor
  - devops-engineer
  - backend-engineer
consensusRequired: true
---

# Cyber Persistence - HIVE Offensive Skill

## Purpose
Establish and maintain persistent access to compromised systems through HIVE-coordinated persistence agent consensus.

## HIVE Integration

**Agent Assignments:**
- `pegasus-editor` - Persistence mechanism implementation
- `devops-engineer` - CI/CD and deployment persistence
- `backend-engineer` - Server-side persistence mechanisms

## Consensus Workflow

1. **Propose Persistence** - Worker proposes persistence mechanism
2. **Architect Review** - `architect` reviews system impact
3. **Byzantine Consensus** - Worker majority approval required
4. **Deploy** - Queen authorizes persistence deployment
5. **Monitor** - Workers monitor persistence health

## Outputs

- Persistence mechanism (registry key, cron job, service, etc.)
- Health check procedure
- Rollback/removal procedure
- Stealth assessment
