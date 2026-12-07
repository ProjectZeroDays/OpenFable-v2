---
name: cyber-c2
description: Command and Control agent for HIVE swarm. Manages C2 infrastructure through consensus-approved channels with stealth synchronization.
version: 1.0.0
category: offensive-cyber
tags: [cyber, offensive, c2, command-control, beacon, hive-mind, swarm]
author: OpenFable Contributors
hiveIntegration: true
requiredAgents:
  - devops-engineer
  - backend-engineer
  - navigator
consensusRequired: true
---

# Cyber C2 - HIVE Offensive Skill

## Purpose
Consensus-governed Command and Control infrastructure management through HIVE swarm coordination.

## HIVE Integration

**Agent Assignments:**
- `devops-engineer` - C2 infrastructure deployment
- `backend-engineer` - C2 server implementation
- `navigator` - Network topology and stealth routing

## Consensus Workflow

1. **Propose C2** - Worker proposes C2 channel and infrastructure
2. **Stealth Review** - Network evasion profile assessment
3. **Byzantine Consensus** - 2/3 majority for C2 establishment
4. **Deploy** - Queen authorizes C2 channel activation
5. **Heartbeat** - Workers maintain C2 heartbeat monitoring

## Outputs

- C2 channel configuration
- Beacon interval and jitter
- Stealth routing configuration
- Heartbeat verification
- Channel rotation schedule
