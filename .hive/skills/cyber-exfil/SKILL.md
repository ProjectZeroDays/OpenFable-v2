---
name: cyber-exfil
description: Data exfiltration agent for HIVE swarm. Coordinates stealth data extraction through consensus-approved channels with integrity verification.
version: 1.0.0
category: offensive-cyber
tags: [cyber, offensive, exfiltration, data-theft, stealth, hive-mind, swarm]
author: OpenFable Contributors
hiveIntegration: true
requiredAgents:
  - devops-engineer
  - backend-engineer
  - security-auditor
consensusRequired: true
---

# Cyber Exfil - HIVE Offensive Skill

## Purpose
Stealth data exfiltration through HIVE consensus-coordinated extraction channels.

## HIVE Integration

**Agent Assignments:**
- `devops-engineer` - Exfiltration channel deployment
- `backend-engineer` - Data packaging and transfer
- `security-auditor` - Detection risk assessment

## Consensus Workflow

1. **Propose Exfil** - Worker proposes exfiltration target and method
2. **Risk Review** - `security-auditor` assesses detection risk
3. **Byzantine Consensus** - 2/3 majority for exfiltration approval
4. **Execute** - Queen authorizes data extraction
5. **Verify** - Integrity verification of exfiltrated data

## Outputs

- Exfiltration channel configuration
- Data packaging format
- Transfer verification
- Stealth assessment
- Chain of custody
