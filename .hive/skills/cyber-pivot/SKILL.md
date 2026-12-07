---
name: cyber-pivot
description: Lateral movement agent for HIVE swarm. Coordinates pivot to internal targets through consensus-approved compromise chains.
version: 1.0.0
category: offensive-cyber
tags: [cyber, offensive, pivot, lateral-movement, compromise-chain, hive-mind, swarm]
author: OpenFable Contributors
hiveIntegration: true
requiredAgents:
  - navigator
  - pegasus-navigator
  - backend-engineer
  - architect
consensusRequired: true
---

# Cyber Pivot - HIVE Offensive Skill

## Purpose
Coordinate lateral movement to internal targets through HIVE consensus-governed compromise chains.

## HIVE Integration

**Agent Assignments:**
- `pegasus-navigator` - Internal network mapping
- `navigator` - Code context and dependency analysis
- `backend-engineer` - Server-side pivot techniques
- `architect` - Compromise chain architecture

## Consensus Workflow

1. **Propose Pivot** - Worker proposes lateral movement target
2. **Chain Review** - `architect` reviews full compromise chain
3. **Byzantine Consensus** - Worker majority approval
4. **Execute** - Queen authorizes pivot execution
5. **Report** - Results consolidated to shared memory

## Outputs

- Compromise chain map
- Pivot target and method
- Lateral movement procedure
- Exfiltration path
- Chain verification
